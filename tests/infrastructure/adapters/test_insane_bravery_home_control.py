"""A separate Command checkpoint on July Purge the Foe layout 3 with recorded casualties."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import cast

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.formation_setup_helpers import through_formations
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.phase15c_fight_order_helpers import fight_config
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.screen_rod_allocation import CAVALCADE_RULESET
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.decisions import result_for_option, result_for_parameterized_payload
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.projection import DecisionRequestViewPayload, GameViewPayload
from warhammer40k_core.engine.command_battle_shock_candidates import (
    command_battle_shock_candidate_inventory,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import validate_game_config_mission_setup
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
from warhammer40k_core.engine.setup_flow import SetupFlow
from warhammer40k_core.engine.stratagems import (
    StratagemTargetBinding,
    StratagemTargetKind,
    StratagemTargetProposal,
    stratagem_decline_payload,
)
from warhammer40k_core.engine.stratagems_model import StratagemTargetProposalPayload
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_cavalcade_2026_11,
)

_ATTACKER = "player-a"
_DEFENDER = "player-b"
_TARGET = "army-beta:defender"
_LORD = "000001120"
_CRUSHERS = "000001115"


def _command_start() -> tuple[LocalGameSession, tuple[str, ...]]:
    """Use source deployments, then start Command with four prior mortal-wound casualties."""
    pack = warhammer_event_companion_2026_07_mission_pack()
    mission = MissionSetup.from_mission_pack(
        mission_pack=pack,
        mission_pool_entry_id="mission-purge-the-foe-vs-purge-the-foe-layout-3",
        terrain_layout_id="purge-the-foe-vs-purge-the-foe-layout-3",
        attacker_player_id="player-a",
        defender_player_id="player-b",
        attacker_force_disposition_id="purge-the-foe",
        defender_force_disposition_id="purge-the-foe",
    )
    validate_game_config_mission_setup(mission, ruleset_descriptor=CAVALCADE_RULESET)
    assert {zone.player_id for zone in mission.deployment_zones} == {"player-a", "player-b"}
    package = chaos_daemons_cavalcade_2026_11.catalog_package()
    model_geometries = package.model_geometries
    config = fight_config(
        game_id="source-layout-bravery",
        alpha_unit_ids=("attacker",),
        enemy_unit_ids=("defender",),
        datasheet_id=_LORD,
        model_profile_id=f"{_LORD}:lord-of-change",
        model_count=1,
        alpha_faction_id="chaos-daemons",
        enemy_faction_id="chaos-daemons",
        alpha_detachment_ids=("cavalcade-of-chaos", "shadow-legion"),
        enemy_detachment_ids=("cavalcade-of-chaos", "shadow-legion"),
        catalog=package.army_catalog,
    )
    attack, defend = config.army_muster_requests
    (shooter,) = attack.unit_selections
    (target,) = defend.unit_selections
    shooter = replace(
        shooter,
        wargear_selections=(
            WargearSelection(
                option_id=f"{_LORD}:equipment-choice:option-1",
                model_profile_id=f"{_LORD}:lord-of-change",
                wargear_ids=(f"{_LORD}:rod-of-sorcery",),
                selection_count=1,
            ),
        ),
    )
    target = replace(
        target,
        datasheet_id=_CRUSHERS,
        model_profile_selections=(
            ModelProfileSelection(f"{_CRUSHERS}:bloodcrushers", 5),
            ModelProfileSelection(f"{_CRUSHERS}:bloodhunter", 1),
        ),
    )
    config = replace(
        config,
        private_rng_seed=fixture_private_rng_seed(5),
        army_muster_requests=(
            replace(attack, unit_selections=(shooter,)),
            replace(defend, unit_selections=(target,)),
        ),
        model_geometries=model_geometries,
        ruleset_descriptor=CAVALCADE_RULESET,
    )
    config = replace(
        config,
        mission_setup=mission,
        turn_order=(_DEFENDER, _ATTACKER),
        fixed_secondary_mission_ids=("assassination", "bring-it-down"),
    )
    prefix = through_formations(config)
    bundle = runtime_content_bundle(prefix)
    flow = SetupFlow(
        runtime_modifier_registry=bundle.runtime_modifier_registry,
        battle_formation_hooks=bundle.battle_formation_hook_registry,
        start_battle_hooks=bundle.start_battle_hook_registry,
    )
    state = prefix.state
    assert state is not None
    decisions = prefix.decision_controller

    def poses(index: int, player: str, _model: str) -> Pose:
        return (
            Pose.at(3, 21)
            if player == _ATTACKER
            else Pose.at(39.1 + 2.4 * (index // 3), 12.6 + 3.9 * (index % 3), 0, 90)
        )

    # As in through_formations, stop the one-step flow before it advances past deployment.
    for idx in range(4):
        if not decisions.queue.pending_requests:
            flow.advance(state=state, decisions=decisions, config=config)
        (req,) = decisions.queue.pending_requests
        assert (
            flow.invalid_pending_request_status(
                state=state,
                decisions=decisions,
                config=config,
                pending_request=req,
                reaction_frame_count=0,
            )
            is None
        )
        if req.decision_type == "select_deployment_unit":
            (option,) = req.options
            result = result_for_option(
                request=req, option_id=option.option_id, result_id=f"deploy-{idx}"
            )
        else:
            assert req.decision_type == "submit_deployment_placement"
            payload = deployment_placement_payload_for_request(
                prefix, request=req, pose_factory=poses
            )
            result = result_for_parameterized_payload(
                request=req, payload=payload, result_id=f"deploy-{idx}"
            )
        decisions.submit_result(result)
        flow.apply_decision(state=state, decisions=decisions, config=config, result=result)
    status = flow.advance(state=state, decisions=decisions, config=config)
    assert status.status_kind == LifecycleStatusKind.ADVANCED, status
    assert not decisions.queue.pending_requests, status
    # Component boundary, no claim that the prior wounds arose during a played round.
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.COMMAND)
    state.battle_round = 1
    state.active_player_id = _DEFENDER
    army = state.army_definition_for_player(_DEFENDER)
    assert army is not None
    ids = army.units[0].own_model_ids()
    destroy_models_with_recorded_mortal_wounds(
        state=state,
        decisions=decisions,
        unit_instance_id=_TARGET,
        model_instance_ids=ids[2:],
        application_id="fixture:source-casualties",
        destroying_player_id=_ATTACKER,
    )
    session = session_from_casualty_checkpoint(GameLifecycle.from_payload(prefix.to_payload()))
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION, status
    return session, ids[:2]


def _ledger(view: GameViewPayload) -> dict[str, JsonValue]:
    (entry,) = (
        p
        for p in view["public_command_point_ledgers"]
        if isinstance(p, dict) and p["player_id"] == _DEFENDER
    )
    return entry


def _check_projection(
    game: LocalGameSession, restored: LocalGameSession, living: tuple[str, ...], spent: bool
) -> None:
    aliases: set[str] = set()
    for player in (_ATTACKER, _DEFENDER):
        view = game.view(viewer_player_id=player)
        assert restored.view(viewer_player_id=player) == view
        assert _ledger(view)["command_points"] == 1 - int(spent)
        assert view["public_victory_point_ledgers"] == [
            {"player_id": p, "victory_points": 0, "transactions": []}
            for p in (_ATTACKER, _DEFENDER)
        ]
        # Destroyed models still have display characteristics. Bind them to actual placement.
        battlefield = view["battlefield_view"]
        assert battlefield is not None
        models = battlefield["authoritative"]["models_by_id"]
        defender_models = {
            ident: entry["state"]
            for ident, entry in models.items()
            if entry["unit_instance_id"] == _TARGET
        }
        assert len(defender_models) == 6
        assert {ident for ident, status in defender_models.items() if status == "placed"} == set(
            living
        )
        assert sum(status == "destroyed" for status in defender_models.values()) == 4
        for model_id in living:
            oc = view["model_display_by_id"][model_id]["current_characteristics"]["OC"]
            assert oc["final"] == (2 if spent else 0)
            assert oc["applied_modifier_ids"] == ([] if spent else ["battle_shock"])
        delta = game.events_since(EventStreamCursor(), viewer_player_id=player)
        assert restored.events_since(EventStreamCursor(), viewer_player_id=player) == delta
        (shock,) = (
            e["payload"] for e in delta["events"] if e["event_type"] == "battle_shock_test_resolved"
        )
        assert isinstance(shock, dict)
        resolved = shock["battle_shock_result"]
        assert isinstance(resolved, dict)
        assert resolved["passed"] is spent
        (boundary,) = (
            e["payload"]
            for e in delta["events"]
            if e["event_type"] == "end_boundary_objective_control_determined"
        )
        assert isinstance(boundary, dict)
        assert boundary["phase"] == "command"
        ids = boundary["record_ids"]
        assert isinstance(ids, list)
        (alias,) = ids
        assert isinstance(alias, str)
        assert alias.startswith("view-record-")
        aliases.add(alias)
    assert len(aliases) == 2


def _check_outcome(
    game: LocalGameSession, living: tuple[str, ...], spent: bool
) -> DecisionRequestViewPayload:
    state = game.lifecycle.state
    assert state is not None
    assert (_TARGET in state.battle_shocked_unit_ids) is (not spent)
    assert state.command_point_total(_DEFENDER) == 1 - int(spent)
    uses = [u for u in state.stratagem_use_records if u.stratagem_id == "insane-bravery"]
    assert len(uses) == int(spent)
    if spent:
        assert uses[0].targeted_unit_instance_ids == (_TARGET,)
    rows = game.lifecycle.decision_controller.event_log.records
    for kind in ("insane_bravery_auto_pass_registered", "battle_shock_test_auto_passed"):
        assert sum(row.event_type == kind for row in rows) == int(spent)
    (result,) = (r.payload for r in rows if r.event_type == "battle_shock_test_resolved")
    assert isinstance(result, dict)
    assert result["auto_passed"] is spent
    shock = result["battle_shock_result"]
    assert isinstance(shock, dict)
    assert shock["passed"] is spent
    assert isinstance(shock["request"], dict)
    assert shock["request"]["unit_instance_id"] == _TARGET
    assert shock["leadership_target"] == 7
    assert shock["total"] == (13 if spent else 4)
    roll = shock["roll_state"]
    assert isinstance(roll, dict)
    dice = roll["original_result"]
    assert isinstance(dice, dict)
    assert dice["source"] == ("fixed" if spent else "rng")
    assert dice["values"] == ([6, 6] if spent else [2, 1])
    (record,) = state.objective_control_records
    assert record.phase == "command"
    assert len(record.results) == 6
    (home,) = (
        r
        for r in record.results
        if r.objective_id == "purge-the-foe-vs-purge-the-foe-layout-3-defender-home"
    )
    assert home.status.value == ("controlled" if spent else "uncontrolled")
    assert home.controlled_by_player_id == (_DEFENDER if spent else None)
    assert [(s.player_id, s.score) for s in home.scores] == ([(_DEFENDER, 4)] if spent else [])
    assert sorted(c.model_instance_id for c in home.contributors) == sorted(living)
    assert all(
        c.unit_instance_id == _TARGET
        and c.battle_shocked is (not spent)
        and c.effective_objective_control == (2 if spent else 0)
        for c in home.contributors
    )
    restored = LocalGameSession.from_persistence_payload(
        json.loads(json.dumps(game.to_persistence_payload()))
    )
    assert restored.to_persistence_payload() == game.to_persistence_payload()
    _check_projection(game, restored, living, spent)
    artifact = restored.replay_artifact(artifact_id="bravery-branch")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) == 1
    assert artifact["initial_lifecycle"]["decisions"]["records"] + artifact["decision_records"] == [
        r.to_payload() for r in game.lifecycle.decision_controller.records
    ]
    assert replay.final_event_log_hash == replay_event_log_hash(game.lifecycle)
    view = restored.view(viewer_player_id=_DEFENDER)
    history = _ledger(view)["transactions"]
    assert isinstance(history, list)
    assert [
        t["amount"]
        for t in history
        if isinstance(t, dict) and t["source_kind"] == "stratagem_spend"
    ] == ([-1] if spent else [])
    pending = view["pending_decision"]
    assert pending is not None
    assert pending["decision_type"] == "select_movement_unit"
    assert pending["actor_id"] == _DEFENDER
    assert [o["option_id"] for o in pending["options"]] == [_TARGET]
    return pending


def test_insane_bravery_changes_home_control_without_changing_movement_offer() -> None:
    game, living = _command_start()
    view = game.view(viewer_player_id=_DEFENDER)
    request = view["pending_decision"]
    assert request is not None
    assert request["actor_id"] == _DEFENDER
    assert request["decision_type"] == "submit_stratagem_target_proposal"
    payload = request["payload"]
    assert isinstance(payload, dict)
    assert payload["declinable"] is True
    raw = payload["proposal_request"]
    assert isinstance(raw, dict)
    assert raw["target_binding"] is None
    proposal = StratagemTargetProposal.from_payload(cast(StratagemTargetProposalPayload, raw))
    assert proposal.stratagem_id == "insane-bravery"
    definition = proposal.catalog_record.definition
    assert definition.command_point_cost == _ledger(view)["command_points"] == 1
    assert definition.restriction_policy.once_per_battle
    (uid,) = (u for u, v in view["unit_display_by_id"].items() if v["owner_player_id"] == _DEFENDER)
    binding = StratagemTargetBinding(StratagemTargetKind.FRIENDLY_UNIT, _DEFENDER, uid)
    use = validate_json_value({"proposal": proposal.with_binding(binding).to_payload()})
    state = game.lifecycle.state
    assert state is not None
    (candidate,) = command_battle_shock_candidate_inventory(state, _DEFENDER, ())
    assert candidate.unit_instance_id == uid == _TARGET
    assert [reason.value for reason in candidate.eligibility_reasons] == [
        "at_or_below_half_strength"
    ]
    strength = candidate.below_half_strength_context
    assert strength.starting_model_count == 6
    assert strength.current_model_count == len(living) == 2
    assert strength.is_below_half_strength
    assert not strength.is_at_half_strength
    frozen = json.loads(json.dumps(game.to_persistence_payload()))
    with pytest.raises(GameLifecycleError, match="does not own"):
        game.submit_viewer_parameterized_payload(
            viewer=ViewerContext.for_player(_ATTACKER),
            request_id=request["request_id"],
            payload=use,
            result_id="wrong-viewer",
        )
    assert game.to_persistence_payload() == frozen
    # Correct actor and issued request, but claiming the visible opposing unit as friendly.
    (enemy,) = (
        ident
        for ident, unit in view["unit_display_by_id"].items()
        if unit["owner_player_id"] == _ATTACKER
    )
    foreign = StratagemTargetBinding(StratagemTargetKind.FRIENDLY_UNIT, _DEFENDER, enemy)
    refused = game.submit_viewer_parameterized_payload(
        viewer=ViewerContext.for_player(_DEFENDER),
        request_id=request["request_id"],
        payload=validate_json_value({"proposal": proposal.with_binding(foreign).to_payload()}),
        result_id="wrong-target-owner",
    )
    assert refused.status_kind is LifecycleStatusKind.INVALID
    assert refused.payload == {"invalid_reason": "target_owner_drift"}
    assert game.to_persistence_payload() == frozen
    assert game.view(viewer_player_id=_DEFENDER) == view
    offers: list[DecisionRequestViewPayload] = []
    for spent, data in ((False, stratagem_decline_payload()), (True, use)):
        child = game.fork()
        assert child.to_persistence_payload() == frozen
        status = child.submit_viewer_parameterized_payload(
            viewer=ViewerContext.for_player(_DEFENDER),
            request_id=request["request_id"],
            payload=data,
            result_id="bravery-use-or-decline",
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
        assert child.decision_record_count() == game.decision_record_count() + 1
        offers.append(_check_outcome(child, living, spent))
        assert game.to_persistence_payload() == frozen
    assert offers[0] == offers[1]
