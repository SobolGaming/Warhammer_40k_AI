from dataclasses import replace
from typing import cast

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.actions import MissionActionStatus
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.mission_action_policies import (
    mission_action_policy_descriptors,
    mission_action_policy_for_pack,
    mission_action_policy_for_setup,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.primary_mission_action_integrity import (
    _validate_runtime_definition,  # pyright: ignore[reportPrivateUsage]
)
from warhammer40k_core.engine.primary_mission_action_options import (
    _validate_runtime_action,  # pyright: ignore[reportPrivateUsage]
)
from warhammer40k_core.engine.primary_mission_decision_integrity import (
    validate_primary_mission_action_start_decision_integrity,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayArtifactPayload, ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    chapter_approved_2026_27_mission_pack,
    stage4_pickup_mission_packs,
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LAYOUT = "priority-assets-vs-priority-assets-layout-1"
SETUP = {
    "select_secondary_missions": "fixed:assassination:bring_it_down",
    "select_reserve_declaration": "complete_reserve_declarations",
    "select_prebattle_action": "complete_prebattle_actions",
}


def _setup() -> MissionSetup:
    return MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{LAYOUT}",
        terrain_layout_id=LAYOUT,
        attacker_player_id="player-a",
        attacker_force_disposition_id="priority-assets",
        defender_player_id="player-b",
        defender_force_disposition_id="priority-assets",
    )


def _config() -> GameConfig:
    catalog, geometries = prices.roster_catalog("berzerkers")
    base = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    (angron,) = (u for u in base.units if u.selection.unit_selection_id == "angron")
    infiltrators = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id="goremongers",
            datasheet_id="000004076",
            model_profile_selections=(
                ModelProfileSelection("000004076:blood-herald", 1),
                ModelProfileSelection("000004076:goremongers", 7),
            ),
        ),
        declared_points=70,
    )
    roster = replace(
        base,
        army_list_id="sabotage-december",
        units=(angron, infiltrators),
        declared_total_points=420,
        attachment_declarations=(),
        dedicated_transport_manifests=(),
        force_disposition_id="priority-assets",
        provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
    )
    return GameConfig(
        game_id="sabotage-december",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=geometries,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_list=roster,
                points_source_package=prices.source_package(),
                army_id=f"mission-{side}",
                player_id=f"player-{side}",
            )
            for side in ("a", "b")
        ),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=_setup(),
    )


def _pose(index: int, player: str, model: str) -> Pose:
    if ":angron:" in model:
        x, y = 10.9, 56.5
    else:
        x, y = 33.6 + 1.56 * (index % 4), 40.25 + 1.56 * (index // 4)
    return Pose.at(x, y) if player == "player-a" else Pose.at(44 - x, 60 - y)


def test_december_sabotage_through_turn_end() -> None:
    session = LocalGameSession()
    session.start(_config())
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    for index in range(65):
        status = session.advance_until_decision_or_terminal()
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        family = request.decision_type
        result_id = f"sabotage:{index}"
        if state.active_player_id == "player-b" and state.battle_round == 1:
            break
        if request.is_parameterized_submission_request():
            payload = (
                deployment_placement_payload_for_request(
                    session.lifecycle, request=request, pose_factory=_pose
                )
                if family == "submit_deployment_placement"
                else choices.generate_payload(request=request)
            )
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=result_id, payload=payload
            )
        else:
            if family in ("select_deployment_unit", "resolve_sequencing_order"):
                option = request.options[0].option_id
            elif family in SETUP:
                option = SETUP[family]
            elif family == "start_mission_action":
                option = next(
                    o.option_id
                    for o in request.options
                    if isinstance(o.payload, dict)
                    and o.payload.get("mission_action_id") == "commit-sabotage"
                )
            else:
                option = choices.choose_option(request=request)
            status = session.submit_option(
                request_id=request.request_id, option_id=option, result_id=result_id
            )
        assert status.status_kind in (
            LifecycleStatusKind.ADVANCED,
            LifecycleStatusKind.WAITING_FOR_DECISION,
        ), (family, status.payload)
    else:
        pytest.fail("First turn did not finish.")
    (action,) = state.mission_action_states
    assert action.mission_action_id == "commit-sabotage"
    assert action.status is MissionActionStatus.COMPLETED
    controller = session.lifecycle.decision_controller
    events = controller.event_log.records
    (start,) = (e for e in events if e.event_type == "mission_action_started")
    (end,) = (e for e in events if e.event_type == "mission_action_completed")
    assert isinstance(start.payload, dict)
    assert isinstance(end.payload, dict)
    assert action.target_id == f"{LAYOUT}-expansion-01"
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    expected = f"{current_tournament_mission_pack().source_id}:primary-action:commit-sabotage"
    evidence = start.payload["mission_action_start_evidence"]
    assert isinstance(evidence, dict)
    assert evidence["source_id"] == expected
    assert end.payload["source_id"] == expected
    for invalid in (
        f"{warhammer_event_companion_2026_07_mission_pack().source_id}:primary-action:commit-sabotage",
        current_tournament_mission_pack().mission_action("commit-sabotage").source_id,
        f"{current_tournament_mission_pack().source_id}:primary-action:secure-asset",
    ):
        forged = replace(
            start,
            payload={
                **start.payload,
                "mission_action_start_evidence": {**evidence, "source_id": invalid},
            },
        )
        with pytest.raises(GameLifecycleError, match="start evidence identity drifted"):
            validate_primary_mission_action_start_decision_integrity(
                state=state,
                event_records=tuple(forged if e is start else e for e in events),
                decision_records=controller.records,
            )
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    artifact = ReplayArtifact.from_payload(cast(ReplayArtifactPayload, saved["replay_artifact"]))
    replay = ReplayRunner(artifact).run()
    assert replay.reproduced_exactly, replay.to_payload()
    assert replay.reproduced_decision_count == len(controller.records)
    assert replay.reproduced_event_count == len(events)
    assert replay.final_event_log_hash == saved["event_log_hash"]


def test_registered_primary_action_sources() -> None:
    july = warhammer_event_companion_2026_07_mission_pack()
    december = current_tournament_mission_pack()
    policies = mission_action_policy_descriptors()
    assert len(policies) == 10
    for template in policies:
        key = template.mission_action_id
        for pack in (july, december, *stage4_pickup_mission_packs()):
            policy = mission_action_policy_for_pack(pack, key)
            expected = december.source_id if pack is december else july.source_id
            action = pack.mission_action(key)
            assert action.source_id == f"{expected}:action:{key}"
            assert policy.source_id == f"{expected}:primary-action:{key}"
            assert policy == replace(
                template, source_package_id=expected, source_id=policy.source_id
            )
            _validate_runtime_action(action=action, policy=policy)
            _validate_runtime_definition(runtime_action=action, policy=policy)
            other = july if pack is december else december
            for invalid in (
                other.mission_action(key),
                replace(action, source_id=policy.source_id),
                replace(action, source_id=f"{expected}:action:unknown"),
                replace(action, victory_points=1),
            ):
                with pytest.raises(GameLifecycleError, match="runtime descriptor drifted"):
                    _validate_runtime_action(action=invalid, policy=policy)
                with pytest.raises(GameLifecycleError, match="runtime policy drifted"):
                    _validate_runtime_definition(runtime_action=invalid, policy=policy)


def test_reject_unregistered_or_crossed_pack() -> None:
    setup = _setup()
    july = warhammer_event_companion_2026_07_mission_pack()
    for invalid in (
        replace(setup, source_id=july.source_id),
        replace(setup, source_version=july.source_version),
        replace(setup, mission_pack_id="unknown"),
    ):
        with pytest.raises(
            GameLifecycleError, match=r"source identity drifted|Unsupported mission pack"
        ):
            mission_action_policy_for_setup(invalid, "commit-sabotage")
    with pytest.raises(GameLifecycleError, match="not registered"):
        mission_action_policy_for_setup(setup, "unknown")
    with pytest.raises(GameLifecycleError, match="no registered"):
        mission_action_policy_for_pack(chapter_approved_2026_27_mission_pack(), "commit-sabotage")


def test_interrupted_primary_action_requires_registered_runtime_source() -> None:
    from tests.phase17n_primary_mission_helpers import phase17n_started_primary_action_fixture
    from warhammer40k_core.engine.phase import BattlePhase
    from warhammer40k_core.engine.primary_mission_action_integrity import (
        validate_primary_mission_action_integrity,
    )
    from warhammer40k_core.engine.primary_mission_action_interruptions import (
        interrupt_mission_actions_for_battle_shock,
    )

    state, decisions, action, _ = phase17n_started_primary_action_fixture(
        layout_id="take-and-hold-vs-priority-assets-layout-1",
        attacker_force_disposition_id="take-and-hold",
        defender_force_disposition_id="priority-assets",
        player_id="player-b",
        mission_action_id="secure-asset",
        current_phase=BattlePhase.FIGHT,
    )
    (cancelled,) = interrupt_mission_actions_for_battle_shock(
        state=state,
        decisions=decisions,
        shocked_unit_ids=(action.unit_instance_id,),
        source_result_id="secure-asset-interruption-test",
    )
    assert cancelled.status is MissionActionStatus.INTERRUPTED
    events = decisions.event_log.records
    validate_primary_mission_action_integrity(
        state=state, event_records=events, decision_records=decisions.records
    )
    terminal = events[-1]
    assert terminal.event_type == "mission_action_interrupted"
    assert isinstance(terminal.payload, dict)
    july = warhammer_event_companion_2026_07_mission_pack()
    assert terminal.payload["source_id"] == july.mission_action("secure-asset").source_id
    for invalid in (
        current_tournament_mission_pack().mission_action("secure-asset").source_id,
        mission_action_policy_for_pack(july, "secure-asset").source_id,
    ):
        crossed = replace(terminal, payload={**terminal.payload, "source_id": invalid})
        with pytest.raises(GameLifecycleError, match="interruption source drifted"):
            validate_primary_mission_action_integrity(
                state=state,
                event_records=(*events[:-1], crossed),
                decision_records=decisions.records,
            )
