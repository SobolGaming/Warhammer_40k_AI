"""December mounted Lord in staged movement and Fight phases with native decisions."""

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256

from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle
from tests.support.faction_batch01 import (
    Scene,
    anchor,
    casualty_checkpoint,
    locate,
    request,
    scene,
    selection,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section10_geometry import blocking_wall
from tools.generate_december_berzerkers_prince import ROSTER

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind, FightTypeKind, MovementMode
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.fight_order import fight_activation_option_id
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.melee_distance_effects import melee_distance_applies
from warhammer40k_core.engine.movement_budget_modifiers import (
    MovementBudgetModifierContext,
    model_movement_characteristic,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.unit_rule_effects import (
    movement_transit_through_terrain_features_allowed,
)
from warhammer40k_core.engine.while_leading_rule_effects import leading_movement_permissions
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.data_package import CatalogVersion, DataPackageId
from warhammer40k_core.rules.source_catalog import SourceArtifactHash
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)

LORD = "000002625"


@cache
def _definitions() -> Section02Definitions:
    named = current_tournament_muster("berzerkers", army_id="own", player_id="owner")
    # The component scene uses Take and Hold for the active player only.
    catalog = replace(
        named.catalog,
        detachments=tuple(
            replace(d, force_disposition_ids=(*d.force_disposition_ids, "take-and-hold"))
            if d.detachment_id == "berzerker-warband"
            else d
            for d in named.catalog.detachments
        ),
    )
    package = CanonicalCatalogPackage(
        package_id=DataPackageId("fixture", "december-mounted-lord", "v1008"),
        catalog_version=CatalogVersion("v1008", "2026-12-09"),
        source_edition="warhammer-40000-11th",
        source_artifacts=(
            SourceArtifactHash(ROSTER.name, sha256(ROSTER.read_bytes()).hexdigest()),
        ),
        army_catalog=catalog,
        model_geometries=named.model_geometries,
    )
    return Section02Definitions(package, 0.0)


def _start() -> tuple[Scene, str]:
    d = _definitions()
    named = current_tournament_muster("berzerkers", army_id="own", player_id="owner")
    body = next(
        s for s in named.request.unit_selections if s.unit_selection_id == "khorne-berzerkers-1"
    )
    s = scene(
        d,
        (selection(d, LORD, "lord"), body, selection(d, LORD, "solo")),
        (selection(d, LORD, "enemy"),),
        seed="aggressive-advance",
        attachments=(AttachmentDeclaration("lord", body.unit_selection_id),),
        terrain_features=(blocking_wall(),),
        detachment_id_by_faction={"world-eaters": "berzerker-warband"},
    )
    locate(s, "own:lord", (Pose.at(15, 9),))
    locate(
        s,
        "own:khorne-berzerkers-1",
        tuple(Pose.at(x, 11.5 + i * 1.8) for i in range(5) for x in (14, 16)),
    )
    locate(s, "own:solo", (Pose.at(15, 26),))
    locate(s, "foe:enemy", (Pose.at(42, 26),))
    anchor(s)
    return s, rules_unit_view_by_id(state=s.state, unit_instance_id="own:lord").unit_instance_id


def _attempt(s: Scene, uid: str, dx: float) -> LifecycleStatus:
    game = s.session
    step = request(game.advance_until_decision_or_terminal(), "select_movement_unit")
    assert uid in [o.option_id for o in step.options]
    step = request(
        game.submit_option(request_id=step.request_id, option_id=uid, result_id="unit"),
        "select_movement_action",
    )
    mode = MovementMode.NORMAL.value
    option = next(
        o
        for o in step.options
        if isinstance(o.payload, dict)
        and o.payload.get("movement_phase_action") == "normal_move"
        and o.payload.get("movement_mode") == mode
    )
    step = request(
        game.submit_option(
            request_id=step.request_id, option_id=option.option_id, result_id="normal"
        ),
        "submit_movement_proposal",
    )
    proposal = MovementProposalRequest.from_decision_request_payload(step.payload)
    assert proposal.movement_phase_action is not None
    view = rules_unit_view_by_id(state=s.state, unit_instance_id=uid)
    board = s.state.battlefield_state
    assert board is not None
    paths: list[tuple[str, tuple[Pose, ...]]] = []
    for cid in view.component_unit_instance_ids:
        for model in board.unit_placement_by_id(cid).model_placements:
            start = model.pose
            paths.append(
                (model.model_instance_id, (start, Pose.at(start.position.x + dx, start.position.y)))
            )
    payload = MovementProposalPayload(
        step.request_id,
        proposal.proposal_kind,
        uid,
        proposal.movement_phase_action,
        PathWitness.for_paths(tuple(paths)),
        movement_mode=mode,
    )
    return game.submit_parameterized_payload(
        request_id=step.request_id,
        payload=validate_json_value(payload.to_payload()),
        result_id="move",
    )


def test_formation_crosses_at_ten_inches_and_replays() -> None:
    s, uid = _start()
    initial = s.session.lifecycle.to_payload()
    registry = _runtime_content_bundle(s.session.lifecycle).runtime_modifier_registry
    view = rules_unit_view_by_id(state=s.state, unit_instance_id=uid)
    assert len(view.alive_models()) == 11
    for model in view.alive_models():
        move = model_movement_characteristic(model)
        budget, trace = registry.movement_budget_modifier_trace(
            MovementBudgetModifierContext(s.state, uid, model.model_instance_id, move)
        )
        assert budget == 10
        if view.component_unit_id_for_model(model.model_instance_id) != "own:lord":
            assert [(step.before_inches, step.after_inches, step.source_id) for step in trace] == [
                (8, 10, december.AGGRESSIVE_ADVANCE.source_id)
            ]
    status = _attempt(s, uid, 10)
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    assert s.state.battlefield_state is not None
    for cid in view.component_unit_instance_ids:
        assert all(
            m.pose.position.x in ({25} if cid == "own:lord" else {24, 26})
            for m in s.state.battlefield_state.unit_placement_by_id(cid).model_placements
        )
    saved = s.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    for viewer in ("owner", "opponent"):
        assert restored.view(viewer_player_id=viewer) == s.session.view(viewer_player_id=viewer)
    artifact = ReplayArtifact.capture(
        artifact_id="mounted:replay",
        initial_lifecycle_payload=initial,
        final_lifecycle=s.session.lifecycle,
    )
    replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
    assert replay.reproduced_exactly, replay.to_payload()


def test_invalid_moves_and_living_leader_scope() -> None:
    s, uid = _start()
    view = rules_unit_view_by_id(state=s.state, unit_instance_id=uid)
    for mode in ("normal", "advance", "fall_back", "charge", "pile_in", "consolidate"):
        phase = BattlePhaseKind.CHARGE if mode == "charge" else BattlePhaseKind.MOVEMENT
        effects = leading_movement_permissions(view, phase=phase)
        assert movement_transit_through_terrain_features_allowed(
            effects, owner_player_id="owner", movement_mode=mode, unit_keywords=view.keywords
        ) == (mode in {"normal", "advance", "fall_back", "charge"})
        assert not movement_transit_through_terrain_features_allowed(
            effects,
            owner_player_id="owner",
            movement_mode=mode,
            unit_keywords=view.keywords,
            nonlevel=True,
        )
    for unit, dx in ((uid, 10.1), ("own:solo", 10)):
        clone = LocalGameSession.from_persistence_payload(s.session.to_persistence_payload())
        assert clone.lifecycle.state is not None
        result = _attempt(Scene(clone, clone.lifecycle.state, s.units), unit, dx)
        assert result.status_kind is LifecycleStatusKind.INVALID, result.to_payload()
    casualty_checkpoint(s, s.units["own:lord"].own_model_ids())
    survivors = rules_unit_view_by_id(state=s.state, unit_instance_id="own:khorne-berzerkers-1")
    assert not leading_movement_permissions(survivors, phase=BattlePhaseKind.MOVEMENT)
    registry = _runtime_content_bundle(s.session.lifecycle).runtime_modifier_registry
    for model in survivors.alive_models():
        move = model_movement_characteristic(model)
        budget, trace = registry.movement_budget_modifier_trace(
            MovementBudgetModifierContext(
                s.state, survivors.unit_instance_id, model.model_instance_id, move
            )
        )
        assert budget == 8
        assert not any(term.source_id == december.AGGRESSIVE_ADVANCE.source_id for term in trace)


def test_crush_selection_extends_only_engaged_targets_for_one_activation() -> None:
    d = _definitions()
    named = current_tournament_muster("berzerkers", army_id="own", player_id="owner")
    body = next(x for x in named.request.unit_selections if x.unit_selection_id == "eightbound-1")
    wings = december.WORLD_EATERS_WINGED_PRINCE_ID
    s = scene(
        d,
        (selection(d, LORD, "lord"), body),
        (selection(d, wings, "engaged"), selection(d, wings, "other")),
        seed="mounted-fight",
        phase=BattlePhase.FIGHT,
        active="owner",
        attachments=(AttachmentDeclaration("lord", body.unit_selection_id),),
        detachment_id_by_faction={"world-eaters": "berzerker-warband"},
    )
    # Circular 40 mm and 60 mm bases. The second Eightbound is at the three-inch
    # edge and the third one is just beyond. The other foe is near the second
    # model but not in Engagement Range of anyone in the formation.
    radii = 50 / 25.4
    edge = 25 - radii - 3 + 1e-10
    beyond = 25 - ((radii + 3.01) ** 2 - 2.4**2) ** 0.5
    locate(s, "own:lord", (Pose.at(23.3, 12.7),))
    locate(s, "own:eightbound-1", (Pose.at(22.4, 16), Pose.at(edge, 16), Pose.at(beyond, 18.4)))
    locate(s, "foe:engaged", (Pose.at(25, 16),))
    locate(s, "foe:other", (Pose.at(16, 16),))
    anchor(s)
    initial = s.session.lifecycle.to_payload()
    uid = rules_unit_view_by_id(state=s.state, unit_instance_id="own:lord").unit_instance_id
    status = s.session.advance_until_decision_or_terminal()
    for i in range(5):
        step = request(status)
        if step.decision_type != "submit_movement_proposal":
            break
        move = MovementProposalRequest.from_decision_request_payload(step.payload)
        assert isinstance(move.context, dict)
        status = s.session.submit_parameterized_payload(
            request_id=step.request_id,
            result_id=f"hold-{i}",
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
    choice = request(status, "select_fight_activation")
    assert choice.actor_id == "owner"
    pending = request(
        s.session.submit_option(
            request_id=choice.request_id,
            option_id=fight_activation_option_id(
                unit_instance_id=uid, fight_type=FightTypeKind.NORMAL
            ),
            result_id="activate-lord",
        ),
        "select_fight_activation_ability",
    )
    use = "use:" + december.CRUSH_ALL.ability_id
    assert use in {o.option_id for o in pending.options}
    saved = s.session.to_persistence_payload()
    front, near, far = s.units["own:eightbound-1"].own_model_ids()
    for option in ("decline_fight_activation_ability", use):
        game = LocalGameSession.from_persistence_payload(saved)
        assert game.lifecycle.pending_decision_request() == pending
        decision = request(
            game.submit_option(request_id=pending.request_id, option_id=option, result_id="reach"),
            "submit_melee_declaration",
        )
        game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
        assert game.lifecycle.pending_decision_request() == decision
        proposal = MeleeDeclarationProposalRequest.from_decision_request(decision)
        targets: dict[str, set[str]] = {}
        for weapon in proposal.available_weapons:
            assert isinstance(weapon, dict)
            mid = weapon["model_instance_id"]
            legal = weapon["engaged_target_unit_instance_ids"]
            assert isinstance(mid, str)
            assert isinstance(legal, list)
            for target in legal:
                assert isinstance(target, str)
                targets.setdefault(mid, set()).add(target)
        assert targets[front] == {"foe:engaged"}
        assert far not in targets
        assert targets.get(near, set()) == ({"foe:engaged"} if option == use else set())
        assert all("foe:other" not in ids for ids in targets.values())
        state = game.lifecycle.state
        assert state is not None
        effects = [
            e for e in state.persisting_effects if e.source_rule_id == december.CRUSH_ALL.source_id
        ]
        if option == use:
            (effect,) = effects
            assert melee_distance_applies(state, effect, "activate-lord")
            assert not melee_distance_applies(state, effect, "later-activation")
        else:
            assert not effects
        artifact = ReplayArtifact.capture(
            artifact_id="mounted:fight-replay",
            initial_lifecycle_payload=initial,
            final_lifecycle=game.lifecycle,
        )
        replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
        assert replay.reproduced_exactly, replay.to_payload()
