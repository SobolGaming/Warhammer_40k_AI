"""Unleash Wrath at a real Movement boundary in a staged second round.

The December World Eaters pack (SHA-256
1903ee25e8011316fd569d4d30b7f031db1325d555ae6f91ddebbe4e8e95b8ed)
p. 8 adds "this phase" to p. 5 but retains the Charge bonus exclusion.
The reviewed v1008 card governs here. It omits that exclusion.
Core v1.7 07.02.01 excludes phase-locked rules. FAQ 11.02 confirms steps
2 and 3 outside the Charge phase. The 11.04 after-move effect grants
Fights First until turn end, with eligibility and order in 24.13 and 12.04.
"""

import json
import math
from dataclasses import replace
from hashlib import sha256

import pytest
from tests.fire_overwatch_helpers import finish_overwatch
from tests.phase13b_shooting_declaration_helpers import _proposal_from_request
from tests.support.faction_batch01 import (
    Scene,
    anchor,
    events,
    locate,
    request,
    scene,
    selection,
    unit_placement,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import finish_attacks
from tests.support.section11_fixtures import propose, witness
from tools.generate_december_berzerkers_prince import ROSTER

from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.redaction import viewer_identity_map
from warhammer40k_core.adapters.viewer_identity import ViewerIdentityError
from warhammer40k_core.core.ruleset_descriptor import (
    FightEligibilityKind,
    FightOrderingBandKind,
    FightTypeKind,
    MovementMode,
)
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldTransitionBatch,
    ModelPlacementRecord,
)
from warhammer40k_core.engine.catalog_fight_start_battle_shock import TARGETS_EVENT
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.fight_order import (
    eligible_fight_contexts_for_player,
    fight_activation_option_id,
)
from warhammer40k_core.engine.fight_resolution import (
    MeleeDeclarationProposal,
    MeleeDeclarationProposalRequest,
    MeleeTargetAllocation,
    MeleeWeaponDeclaration,
)
from warhammer40k_core.engine.fights_first import FightsFirstRegistry
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalRequest,
    PlacementProposalPayload,
    ProposalKind,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.reserve_arrival_requirements import reposition_destruction_policy
from warhammer40k_core.engine.reserves import ReserveKind, ReserveState
from warhammer40k_core.engine.sequencing import SEQUENCING_DECISION_TYPE
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.data_package import CatalogVersion, DataPackageId
from warhammer40k_core.rules.source_catalog import SourceArtifactHash
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)

OFFER = "select_catalog_setup_reactive_shoot_charge"
UID = december.WORLD_EATERS_DEFILER_ID


def _definitions() -> Section02Definitions:
    named = current_tournament_muster("berzerkers", army_id="own", player_id="owner")
    catalog = replace(
        named.catalog,
        detachments=tuple(
            replace(d, force_disposition_ids=(*d.force_disposition_ids, "take-and-hold"))
            if d.detachment_id == "berzerker-warband"
            else d
            for d in named.catalog.detachments
        ),
    )
    return Section02Definitions(
        CanonicalCatalogPackage(
            package_id=DataPackageId("fixture", "december-defiler", "v1008"),
            catalog_version=CatalogVersion("v1008", "2026-12-09"),
            source_edition="warhammer-40000-11th",
            source_artifacts=(
                SourceArtifactHash(ROSTER.name, sha256(ROSTER.read_bytes()).hexdigest()),
            ),
            army_catalog=catalog,
            model_geometries=named.model_geometries,
        ),
        0.0,
    )


def _battle(seed_label: str | None = None, *, engaged_control: bool = False) -> Scene:
    d = _definitions()
    wings = december.WORLD_EATERS_WINGED_PRINCE_ID
    own = (selection(d, UID, "walker"),)
    control = selection(d, december.WORLD_EATERS_FOOT_PRINCE_ID, "ordinary")
    s = scene(
        d,
        (*own, control) if engaged_control else own,
        (selection(d, wings, "incoming"), selection(d, wings, "prior")),
        seed="december-wrath",
        rng_seed_label=seed_label,
        active="opponent",
        detachment_id_by_faction={"world-eaters": "berzerker-warband"},
    )
    # A previously deployed unit is closer, but was not set up this phase.
    locate(s, "own:walker", (Pose.at(15, 15),))
    locate(s, "foe:prior", (Pose.at(15, 24),))
    if engaged_control:
        locate(s, "own:ordinary", (Pose.at(15, 26.6),))
        assert current_physically_engaged_enemy_rules_unit_ids(
            state=s.state, unit_instance_id="own:ordinary"
        ) == ("foe:prior",)
    unit = s.units["foe:incoming"]
    s.state.battle_round = 2
    reserve = ReserveState.declared_before_battle(
        player_id="opponent",
        unit_instance_id=unit.unit_instance_id,
        reserve_kind=ReserveKind.DEEP_STRIKE,
        destruction_deadline_policy=reposition_destruction_policy(
            mission_setup=s.state.mission_setup, destruction_deadline_policy=None
        ),
    )
    s.state.record_reserve_state(reserve)
    s.session.lifecycle.decision_controller.event_log.append(
        "reserve_unit_declared",
        {
            "game_id": s.state.game_id,
            "player_id": reserve.player_id,
            "unit_instance_id": reserve.unit_instance_id,
            "reserve_state": reserve.to_payload(),
        },
    )
    assert s.state.battlefield_state is not None
    s.state.replace_battlefield_state(
        s.state.battlefield_state.without_unit_placement(unit.unit_instance_id)
    )
    # Only deployed models have a setup placement. The reserve receives its
    # first placement via the live ingress proposal, never via this boundary.
    field = s.state.battlefield_state
    placements = tuple(
        ModelPlacementRecord(
            model_instance_id=model.model_instance_id,
            placement_kind=BattlefieldPlacementKind.DEPLOYMENT,
            pose=model.pose,
            source_phase="setup",
            source_step="deploy_armies",
        )
        for army in field.placed_armies
        for deployed in army.unit_placements
        for model in deployed.model_placements
    )
    assert len(placements) == (3 if engaged_control else 2)
    batch = BattlefieldTransitionBatch(
        placements=tuple(sorted(placements, key=lambda p: p.model_instance_id))
    )
    s.session.lifecycle.decision_controller.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": s.state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": field.battlefield_id,
            "placement_kind": BattlefieldPlacementKind.DEPLOYMENT.value,
            "placed_model_count": len(placements),
            "transition_batch": batch.to_payload(),
        },
    )
    anchor(s, physical=False)
    return s


def _pick_reserve(game: LocalGameSession) -> DecisionRequest:
    step = request(game.advance_until_decision_or_terminal(), "select_movement_unit")
    step = request(
        game.submit_option(request_id=step.request_id, option_id="foe:incoming", result_id="pick"),
        "select_movement_action",
    )
    return request(
        game.submit_option(request_id=step.request_id, option_id="ingress", result_id="reserve"),
        "submit_placement_proposal",
    )


def _arrive(
    s: Scene, game: LocalGameSession, step: DecisionRequest, extra: float
) -> DecisionRequest:
    unit = s.units["foe:incoming"]
    context = MovementProposalRequest.from_decision_request_payload(step.payload)
    # Edge distance uses both official base radii, with a sub-nanoinch rounding guard.
    edge = 15 + 12 + (80 + 30) / 25.4 - 1e-10
    proposal = PlacementProposalPayload(
        step.request_id,
        context.proposal_kind,
        unit.unit_instance_id,
        BattlefieldPlacementKind.DEEP_STRIKE,
        attempted_placement=unit_placement("foe", "opponent", unit, (Pose.at(edge + extra, 15),)),
    )
    turn = request(
        game.submit_parameterized_payload(
            request_id=step.request_id,
            result_id="place",
            payload=validate_json_value(proposal.to_payload()),
        ),
        "select_movement_unit",
    )
    assert len(events(game, "reinforcement_unit_arrived")) == 1
    turn = request(
        game.submit_option(
            request_id=turn.request_id, option_id="foe:prior", result_id="pick-prior"
        ),
        "select_movement_action",
    )
    return request(
        game.submit_option(
            request_id=turn.request_id, option_id="remain_stationary", result_id="hold"
        )
    )


def _finish_reactive_attack(game: LocalGameSession, declaration: DecisionRequest) -> None:
    state = game.lifecycle.state
    assert state is not None
    opening = state.out_of_phase_shooting_state
    assert opening is not None
    assert opening.target_unit_ids == ("foe:incoming",)
    proposal = _proposal_from_request(
        request=declaration,
        target_unit_id="foe:incoming",
        weapon_profile_id=UID + ":heavy-missile-launcher:krak",
    )
    status = game.submit_parameterized_payload(
        request_id=declaration.request_id,
        result_id="fire",
        payload=validate_json_value(proposal.to_payload()),
    )
    finish_overwatch(game, status)
    assert state.out_of_phase_shooting_state is None
    assert len(events(game, "attack_sequence_completed")) == 1
    (shot,) = events(game, "out_of_phase_shooting_completed")
    assert shot["source_rule_id"] == december.DEFILER_SOURCE
    assert shot["selected_unit_instance_id"] == "own:walker"
    assert shot["parent_phase"] == "movement"
    assert shot["player_id"] == "owner"
    assert not events(game, "catalog_setup_reactive_charge_roll_resolved")


def test_unleash_wrath_only_after_this_phases_ingress() -> None:
    s = _battle()
    initial = s.session.lifecycle.to_payload()
    game = s.session
    step = _pick_reserve(game)
    before = game.to_persistence_payload()
    for extra in (0.01, 0.0):
        game = LocalGameSession.from_persistence_payload(before)
        end = _arrive(s, game, step, extra)
        if extra:
            assert end.decision_type != OFFER
            continue
        assert end.decision_type == OFFER, end.decision_type
        assert end.actor_id == "owner"
        assert {o.option_id for o in end.options} == {"decline", "shoot", "charge"}
        p = end.payload
        assert isinstance(p, dict)
        assert p["ability_id"] == UID + ":unleash-wrath"
        assert p["source_rule_id"] == december.DEFILER_SOURCE
        assert p["source_unit_instance_id"] == "own:walker"
        assert p["target_unit_instance_id"] == "foe:incoming"
        assert p["range_limit_inches"] == 12
        assert isinstance(p["distance_inches"], float)
        assert math.isclose(p["distance_inches"], 12)
        saved = game.to_persistence_payload()
        for action in ("decline", "shoot", "charge"):
            fork = LocalGameSession.from_persistence_payload(saved)
            assert fork.lifecycle.pending_decision_request() == end
            following = request(
                fork.submit_option(request_id=end.request_id, option_id=action, result_id="react")
            )
            if action == "decline":
                assert len(events(fork, "catalog_setup_reactive_shoot_charge_declined")) == 1
                assert not events(fork, "catalog_setup_reactive_shoot_requested")
                assert not events(fork, "catalog_setup_reactive_charge_roll_resolved")
            elif action == "shoot":
                assert following.decision_type == "submit_shooting_declaration", (
                    following.decision_type
                )
                (selected,) = events(fork, "catalog_setup_reactive_shoot_requested")
                assert selected["target_unit_instance_id"] == "foe:incoming"
            else:
                (rolled,) = events(fork, "catalog_setup_reactive_charge_roll_resolved")
                assert rolled["target_unit_instance_id"] == "foe:incoming"
            restored = LocalGameSession.from_persistence_payload(fork.to_persistence_payload())
            assert restored.lifecycle.pending_decision_request() == following
            if action == "shoot":
                _finish_reactive_attack(restored, following)
                restored = LocalGameSession.from_persistence_payload(
                    restored.to_persistence_payload()
                )
            artifact = ReplayArtifact.capture(
                artifact_id="defiler:" + action,
                initial_lifecycle_payload=initial,
                final_lifecycle=restored.lifecycle,
            )
            replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
            assert replay.reproduced_exactly, replay.to_payload()


def _fight_choice(game: LocalGameSession, status: LifecycleStatus) -> DecisionRequest:
    for k in range(12):
        step = request(status)
        if step.decision_type == SEQUENCING_DECISION_TYPE:
            # Each of the two enemy Princes now tests its own engaged target.
            assert step.actor_id == "opponent"
            assert len(step.options) == 2
            status = game.submit_option(
                request_id=step.request_id,
                option_id=step.options[0].option_id,
                result_id=f"fight-{k}",
            )
            continue
        if step.decision_type == "select_fight_activation":
            state = game.lifecycle.state
            assert state is not None
            army = state.army_definition_for_player("opponent")
            assert army is not None
            batches = events(game, TARGETS_EVENT)
            assert len(batches) == 2
            assert {
                str(batch["source_model_instance_id"]): batch["targets"] for batch in batches
            } == {
                army.source_unit_by_id(source).own_models[0].model_instance_id: [target]
                for source, target in (
                    ("foe:prior", "own:ordinary"),
                    ("foe:incoming", "own:walker"),
                )
            }
            return step
        if step.decision_type == "submit_movement_proposal":
            move = MovementProposalRequest.from_decision_request_payload(step.payload)
            assert isinstance(move.context, dict)
            assert move.proposal_kind.value == "pile_in"
            status = game.submit_parameterized_payload(
                request_id=step.request_id,
                result_id=f"fight-{k}",
                payload=validate_json_value(
                    {
                        "proposal_request_id": step.request_id,
                        "proposal_kind": move.proposal_kind.value,
                        "unit_instance_id": move.unit_instance_id,
                        "movement_phase_action": move.movement_phase_action,
                        "movement_mode": move.context["movement_mode"],
                    }
                ),
            )
        else:
            option = next(
                o
                for o in step.options
                if o.option_id in ("complete_shooting_phase", "complete_charge_phase")
            )
            status = game.submit_option(
                request_id=step.request_id, option_id=option.option_id, result_id=f"fight-{k}"
            )
    raise AssertionError("Did not reach the first Fight activation.")


def _window_id(payload: JsonValue) -> str:
    assert isinstance(payload, dict)
    reaction = payload["reaction_window"]
    assert isinstance(reaction, dict)
    timing = reaction["timing_window"]
    assert isinstance(timing, dict)
    window = timing["window_id"]
    assert isinstance(window, str)
    return window


def _reaction_views(game: LocalGameSession, step: DecisionRequest) -> dict[str, str]:
    before = game.to_persistence_payload()
    (opened,) = events(game, "reaction_window_opened")
    raw = _window_id(opened)
    assert opened["resume_token"] == raw + "-resume"
    log = game.lifecycle.decision_controller.event_log
    requests: dict[str, str] = {}
    windows: dict[str, str] = {}
    for player in ("owner", "opponent"):
        viewer = ViewerContext.for_player(player)
        view = game.view(viewer_player_id=player)
        pending = view["pending_decision"]
        assert pending is not None
        assert pending["decision_type"] == step.decision_type
        assert pending["actor_id"] == "owner"
        assert [o["option_id"] for o in pending["options"]] == [o.option_id for o in step.options]
        requests[player] = pending["request_id"]
        delta = game.events_since_for_context(EventStreamCursor(), viewer=viewer)
        public = json.dumps([view, delta])
        assert "resume_token" not in public
        assert raw not in public
        assert step.request_id not in public
        (window,) = (
            _window_id(e["payload"])
            for e in delta["events"]
            if e["event_type"] == "reaction_window_opened"
        )
        assert window.startswith("view-window-")
        if step.decision_type == OFFER:
            assert _window_id(pending["payload"]) == window
            assert isinstance(step.payload, dict)
            trigger = step.payload["trigger_event_id"]
            assert isinstance(trigger, str)
            assert raw.endswith(trigger)
            assert trigger not in public
        identities = viewer_identity_map(event_log=log, viewer=viewer)
        assert identities.resolve(window, key="window_id") == raw
        assert identities.resolve(requests[player], key="request_id") == step.request_id
        for unissued in (raw, "view-window-" + "0" * 64, *windows.values()):
            with pytest.raises(ViewerIdentityError, match="unissued viewer identity"):
                identities.resolve(unissued, key="window_id")
        windows[player] = window
    assert windows["owner"] != windows["opponent"]
    assert requests["owner"] != requests["opponent"]
    assert game.to_persistence_payload() == before
    return requests


def _viewer_charge(game: LocalGameSession, offer: DecisionRequest) -> DecisionRequest:
    ids = _reaction_views(game, offer)
    owner = ViewerContext.for_player("owner")
    before = game.to_persistence_payload()
    for wrong in (offer.request_id, ids["opponent"], "view-request-" + "0" * 64):
        with pytest.raises(GameLifecycleError, match="stale or unissued"):
            game.submit_viewer_option(
                viewer=owner, request_id=wrong, option_id="charge", result_id="reject"
            )
    with pytest.raises(GameLifecycleError, match="does not own"):
        game.submit_viewer_option(
            viewer=ViewerContext.for_player("opponent"),
            request_id=ids["opponent"],
            option_id="charge",
            result_id="reject",
        )
    with pytest.raises(GameLifecycleError, match="requires a parameterized request"):
        game.submit_viewer_parameterized_payload(
            viewer=owner,
            request_id=ids["owner"],
            result_id="reject",
            payload={"resume_token": "forged"},
        )
    assert game.to_persistence_payload() == before
    pending = request(
        game.submit_viewer_option(
            viewer=owner, request_id=ids["owner"], option_id="charge", result_id="react"
        ),
        "submit_movement_proposal",
    )
    after = game.to_persistence_payload()
    with pytest.raises(GameLifecycleError, match="stale or unissued"):
        game.submit_viewer_option(
            viewer=owner, request_id=ids["owner"], option_id="charge", result_id="reused"
        )
    assert game.to_persistence_payload() == after
    return pending


def test_unleash_wrath_completed_charge_grants_fights_first() -> None:
    # First native 2D6 roll is 6+6, with no movement or dice override.
    s = _battle("december-wrath-12", engaged_control=True)
    game = s.session
    initial = game.lifecycle.to_payload()
    step = _pick_reserve(game)
    offer = _arrive(s, game, step, 0.0)
    assert offer.decision_type == OFFER
    pending = _viewer_charge(game, offer)
    (rolled,) = events(game, "dice_rolled")
    assert rolled["values"] == [6, 6]
    assert rolled["source"] == "rng"
    walker = "own:walker"
    target = ("foe:incoming",)
    move = MovementProposalRequest.from_decision_request_payload(pending.payload)
    assert move.unit_instance_id == walker
    assert isinstance(move.context, dict)
    assert move.context["maximum_distance_inches"] == 12
    assert move.context["charge_bonus_suppressed"] is False
    assert move.context["reachable_target_unit_instance_ids"] == list(target)
    saved = game.to_persistence_payload()
    # A short endpoint cannot be accepted just because the declared unit was
    # reachable. Reject it off the same saved roll, leaving the replay branch clean.
    short = LocalGameSession.from_persistence_payload(saved)
    assert short.lifecycle.pending_decision_request() == pending
    state = short.lifecycle.state
    assert state is not None
    before = state.battlefield_state
    invalid = propose(short, walker, target, witness(state, walker, 10.5), result_id="too-short")
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert state.battlefield_state == before
    assert not FightsFirstRegistry.from_state(state).has_unit(walker)
    assert not events(short, "catalog_setup_reactive_charge_move_completed")
    assert len(events(short, "catalog_setup_reactive_charge_roll_resolved")) == 1

    game = LocalGameSession.from_persistence_payload(saved)
    state = game.lifecycle.state
    assert state is not None
    # Move into base contact with the actual arrival. The earlier, nearer
    # enemy is not a valid substitute for the selected target.
    issued = _reaction_views(game, pending)["owner"]
    proposal = ChargeMoveProposal(
        issued,
        ProposalKind.CHARGE_MOVE,
        walker,
        "charge_move",
        MovementMode.CHARGE,
        target,
        witness(state, walker, 12 - 1e-10),
    )
    viewer = ViewerContext.for_player("owner")
    body = validate_json_value(proposal.to_payload())
    assert isinstance(body, dict)
    path = body["witness"]
    assert isinstance(path, dict)
    before_move = game.to_persistence_payload()
    for invalid_body in (
        {**body, "resume_token": "not-client-data"},
        {**body, "window_id": "not-client-data"},
        {**body, "witness": {**path, "resume_token": "not-client-data"}},
    ):
        rejected = game.submit_viewer_parameterized_payload(
            viewer=viewer,
            request_id=issued,
            result_id="contact",
            payload=validate_json_value(invalid_body),
        )
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        assert rejected.payload == {"viewer_submission_validation": "unexpected_charge_move_field"}
        assert game.lifecycle.pending_decision_request() == pending
        assert game.to_persistence_payload() == before_move
    result = game.submit_viewer_parameterized_payload(
        viewer=viewer,
        request_id=issued,
        result_id="contact",
        payload=body,
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.message
    (completed,) = events(game, "catalog_setup_reactive_charge_move_completed")
    assert completed["source_rule_id"] == december.DEFILER_SOURCE
    assert completed["target_unit_instance_id"] == target[0]
    assert completed["charge_bonus_suppressed"] is False
    assert len(events(game, "catalog_setup_reactive_charge_roll_resolved")) == 1
    restored = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
    for current in (game, restored):
        state = current.lifecycle.state
        assert state is not None
        assert (
            current_physically_engaged_enemy_rules_unit_ids(state=state, unit_instance_id=walker)
            == target
        )
        assert FightsFirstRegistry.from_state(state).has_unit(walker)
        (bonus,) = (
            e
            for e in state.persisting_effects
            if e.source_rule_id == "core-rules:charge:fights-first"
        )
        assert bonus.owner_player_id == "owner"
        assert bonus.target_unit_instance_ids == (walker,)
        assert bonus.expiration.player_id == "opponent"
    choice = _fight_choice(restored, restored.advance_until_decision_or_terminal())
    assert choice.actor_id == "owner"
    (first,) = choice.options
    assert first.option_id == fight_activation_option_id(
        unit_instance_id=walker, fight_type=FightTypeKind.NORMAL
    )
    snapshot = LocalGameSession.from_persistence_payload(restored.to_persistence_payload())
    assert snapshot.lifecycle.pending_decision_request() == choice
    current_state = snapshot.lifecycle.state
    assert current_state is not None
    fight = current_state.fight_phase_state
    assert fight is not None
    assert fight.current_ordering_band is FightOrderingBandKind.FIGHTS_FIRST
    assert fight.active_player_id == "opponent"
    registry = FightsFirstRegistry.from_state(current_state)
    assert registry.charged_unit_ids() == (walker,)
    assert registry.has_unit(walker)
    assert not registry.has_unit("own:ordinary")
    # Strip only the priority filter when querying otherwise legal units.
    # The normal-priority Prince is engaged and eligible, but cannot go first.
    eligible = eligible_fight_contexts_for_player(
        state=current_state,
        fight_state=fight,
        player_id="owner",
        policy=current_state.runtime_ruleset_descriptor().fight_policy,
        respect_ordering_band=False,
    )
    reasons = {c.unit_instance_id: c.eligibility_reasons for c in eligible}
    assert set(reasons) == {walker, "own:ordinary"}
    assert FightEligibilityKind.CHARGED_THIS_TURN in reasons[walker]
    assert FightEligibilityKind.CHARGED_THIS_TURN not in reasons["own:ordinary"]
    assert all(FightEligibilityKind.CURRENTLY_ENGAGED in row for row in reasons.values())
    fight_ids = _reaction_views(snapshot, choice)
    melee = request(
        snapshot.submit_viewer_option(
            viewer=ViewerContext.for_player("owner"),
            request_id=fight_ids["owner"],
            option_id=first.option_id,
            result_id="walker-first",
        ),
        "submit_melee_declaration",
    )
    attack = MeleeDeclarationProposalRequest.from_decision_request(melee)
    assert attack.unit_instance_id == walker
    assert attack.target_unit_instance_ids == target
    _resolve_claws(snapshot, attack)
    artifact = ReplayArtifact.capture(
        artifact_id="defiler:contact",
        initial_lifecycle_payload=initial,
        final_lifecycle=snapshot.lifecycle,
    )
    replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
    assert replay.reproduced_exactly, replay.to_payload()


def _resolve_claws(game: LocalGameSession, attack: MeleeDeclarationProposalRequest) -> None:
    target = "foe:incoming"
    gear = UID + ":shearing-claws"
    strike = gear + ":strike"
    (row,) = (
        r
        for r in attack.available_weapons
        if isinstance(r, dict) and r["weapon_profile_id"] == strike
    )
    assert row["engaged_target_unit_instance_ids"] == [target]
    assert row["wargear_id"] == gear
    model = row["model_instance_id"]
    instance = row["weapon_instance_id"]
    assert isinstance(model, str)
    assert isinstance(instance, str)
    declaration = MeleeWeaponDeclaration(
        attacker_model_instance_id=model,
        wargear_id=gear,
        weapon_profile_id=strike,
        weapon_instance_id=instance,
        target_allocations=(MeleeTargetAllocation(target),),
    )
    proposal = MeleeDeclarationProposal(
        attack.request_id,
        attack.proposal_kind,
        attack.actor_id,
        attack.battle_round,
        attack.unit_instance_id,
        attack.source_decision_request_id,
        attack.source_decision_result_id,
        (declaration,),
    )

    def wounds() -> tuple[int, int]:
        state = game.lifecycle.state
        assert state is not None
        army = state.army_definition_for_player("opponent")
        assert army is not None
        return (
            army.source_unit_by_id(target).own_models[0].current_wounds,
            army.source_unit_by_id("foe:prior").own_models[0].current_wounds,
        )

    assert wounds() == (10, 10)
    status = game.submit_parameterized_payload(
        request_id=attack.request_id,
        result_id="claws",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    finish_attacks(game)
    (completion,) = events(game, "attack_sequence_completion_state_recorded")
    sequence_id = completion["sequence_id"]
    assert isinstance(sequence_id, str)
    sequence = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records,
        sequence_id=sequence_id,
    )
    assert sequence.source_phase == BattlePhase.FIGHT
    assert sequence.attacking_unit_instance_id == "own:walker"
    (pool,) = sequence.attack_pools
    assert pool.weapon_profile_id == strike
    assert pool.target_unit_instance_id == target
    # Six attacks on the v1008 strike profile plus one from Relentless Rage.
    assert pool.attacks == 7
    steps = events(game, "attack_sequence_step")
    assert all(step["sequence_id"] == sequence_id for step in steps)
    assert [step["step"] for step in steps if step["step"] in ("save", "damage")] == [
        "save",
        "damage",
    ]
    # The two mandatory Fight-start tests precede this attack in the RNG history.
    # This seed now yields one unsaved D6+1 strike. Check the die against the
    # native allocation and both Princes rather than assuming the target died.
    (step,) = (row for row in steps if row["step"] == "damage")
    data = step["payload"]
    assert isinstance(data, dict)
    assert data["weapon_profile_id"] == strike
    damage = data["damage_application"]
    assert isinstance(damage, dict)
    assert damage["target_unit_instance_id"] == target
    records = game.lifecycle.decision_controller.event_log.records
    index = next(
        i
        for i, row in enumerate(records)
        if row.event_type == "attack_sequence_step" and row.payload == step
    )
    die = next(row.payload for row in reversed(records[:index]) if row.event_type == "dice_rolled")
    assert isinstance(die, dict)
    assert die["source"] == "rng"
    values = die["values"]
    assert isinstance(values, list)
    (face,) = values
    assert type(face) is int
    assert 1 <= face <= 6
    assert damage["requested_damage"] == damage["wounds_lost"] == face + 1
    assert damage["final_wounds_remaining"] == 10 - (face + 1)
    assert wounds() == (10 - (face + 1), 10)
