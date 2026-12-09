"""Native two-round progression with two separate October MFM detachments."""

from copy import deepcopy
from functools import partial
from time import monotonic

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.emperors_children.court_spectacle_v995 import (
    PLAYERS,
    phase_progression_evidence,
    submit_standard_smoke_decision,
)
from tests.factions.emperors_children.mercurial_coterie_v995 import (
    COTERIE,
    LAYOUT,
    MERCURIAL,
    mercurial_coterie_config,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battle_round_hooks import (
    SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE,
)
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.coterie_of_the_conceited import (  # noqa: E501
    rule as coterie_rule,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import (
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_mercurial_host_ir_support_2026_27 as mercurial_source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)

_NOISE_MARINE_FORMATIONS = {
    ("player-a", "noise-marines-1"): (3.75, 48.3),
    ("player-b", "noise-marines-1"): (2.75, 48.3),
    ("player-a", "noise-marines-2"): (11.5, 43.4),
    ("player-b", "noise-marines-2"): (11.5, 43.4),
}


def _noise_marine_pose(x: float, y: float, index: int, player: str, _model_id: str) -> Pose:
    px = x + 1.7 * (index % 3 - 1)
    py = y + 1.7 * (index // 3)
    if player == PLAYERS[0]:
        return Pose.at(px, py)
    return Pose.at(44 - px, 60 - py, facing_degrees=180)


@pytest.mark.parametrize("with_grant", [True, False], ids=["tactical-perfection", "control-roster"])
def test_tactical_perfection_restores_after_muster_and_replays_setup(with_grant: bool) -> None:
    config = (
        mercurial_coterie_config()
        if with_grant
        else mercurial_coterie_config(
            mercurial_assignments=(("lord-exultant", "loathsome-dexterity"),)
        )
    )
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    request = status.decision_request
    assert request is not None
    assert request.decision_type == "select_secondary_missions"
    assert not session.lifecycle.decision_controller.records
    initial = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(initial)
    assert restored.to_persistence_payload() == initial

    assert config.army_catalog is not None
    bare_army = muster_army(
        catalog=config.army_catalog,
        request=config.army_muster_requests[0],
        model_geometries=config.model_geometries,
    )
    target = "wave2-a:lord-kakophonist-1"
    bare_abilities = bare_army.unit_by_id(target).datasheet_abilities
    state = restored.lifecycle.state
    assert state is not None
    grants = tuple(
        (unit.unit_instance_id, ability)
        for army in state.army_definitions
        for unit in army.units
        for ability in unit.datasheet_abilities
        if ability.ability_id == mercurial_source.TACTICAL_PERFECTION_ID
    )
    if not with_grant:
        assert grants == ()
        army = state.army_definition_for_player(PLAYERS[0])
        assert army is not None
        assert army.unit_by_id(target).datasheet_abilities == bare_abilities
        return

    ((owner, grant),) = grants
    source = mercurial_source.tactical_perfection_rule_ir()
    assert owner == target
    assert grant.source_id == source.source_id
    assert grant.rule_ir_payload == source.to_payload()
    _assert_tactical_perfection_rejects_altered_receipts(session)

    for _ in PLAYERS:
        request = status.decision_request
        assert request is not None
        assert request.decision_type == "select_secondary_missions"
        status = submit_standard_smoke_decision(session, status, request)
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.to_payload()
    assert len(session.lifecycle.decision_controller.records) == len(PLAYERS)
    checkpoint = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="tactical-perfection")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics


def _assert_tactical_perfection_rejects_altered_receipts(session: LocalGameSession) -> None:
    for tamper in ("missing", "wrong-owner", "duplicate"):
        lifecycle = deepcopy(session.lifecycle.to_payload())
        (event,) = tuple(
            row
            for row in lifecycle["decisions"]["event_log"]
            if row["event_type"] == "enhancement_effects_applied"
        )
        payload = event["payload"]
        assert isinstance(payload, dict)
        effects = payload["effects"]
        assert isinstance(effects, list)
        (receipt,) = tuple(
            effect
            for effect in effects
            if isinstance(effect, dict) and "datasheet_ability" in effect
        )
        assert isinstance(receipt, dict)
        if tamper == "missing":
            effects.remove(receipt)
        elif tamper == "wrong-owner":
            receipt["target_unit_instance_id"] = "wave2-b:lord-kakophonist-1"
        else:
            effects.append(receipt)
        with pytest.raises(GameLifecycleError, match="Enhancement army grant differs"):
            GameLifecycle.from_payload(lifecycle)


def test_mercurial_and_coterie_play_two_rounds_on_official_layout() -> None:
    config = mercurial_coterie_config()
    session = LocalGameSession()
    session.start(config)

    deadline = monotonic() + 300
    for _ in range(800):
        assert monotonic() < deadline, "Two-round smoke exceeded 300 seconds."
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round == 3:
            break

        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert status.decision_request is not None
        request = status.decision_request
        if (
            request.decision_type == "submit_deployment_placement"
            and (
                (
                    deployment := DeploymentPlacementRequest.from_decision_request_payload(
                        request.payload
                    )
                ).player_id,
                deployment.unit_instance_id.rsplit(":", 1)[-1],
            )
            in _NOISE_MARINE_FORMATIONS
        ):
            result = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"layout-2:{request.request_id}",
                payload=deployment_placement_payload_for_request(
                    session.lifecycle,
                    request=request,
                    pose_factory=partial(
                        _noise_marine_pose,
                        *_NOISE_MARINE_FORMATIONS[
                            (deployment.player_id, deployment.unit_instance_id.rsplit(":", 1)[-1])
                        ],
                    ),
                ),
            )
        elif request.decision_type == "select_redeploy_unit":
            result = session.submit_option(
                request_id=request.request_id,
                result_id=f"complete-redeploys:{request.request_id}",
                option_id="complete_redeploys",
            )
        elif request.decision_type == SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE:
            result = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"coterie-pledge:{request.request_id}",
                payload={"submission_kind": request.decision_type, "quantity": 1},
            )
        elif is_select_next_sequencing_participant_request(request):
            result = session.submit_option(
                request_id=request.request_id,
                result_id=f"fight-start-order:{request.request_id}",
                option_id=request.options[0].option_id,
            )
        elif (
            request.decision_type == "use_stratagem"
            and (
                embrace := next(
                    (
                        option
                        for option in request.options
                        if option.label.casefold().startswith("embrace the pain")
                        and "noise-marines-1" in option.option_id
                    ),
                    None,
                )
            )
            is not None
        ):
            result = session.submit_option(
                request_id=request.request_id,
                result_id=f"embrace-the-pain:{request.request_id}",
                option_id=embrace.option_id,
            )
        else:
            result = submit_standard_smoke_decision(session, status, request)
        assert result.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }, result.to_payload()
    else:
        raise AssertionError("Two-round smoke exceeded its decision budget.")

    evidence = phase_progression_evidence(session, rounds=2, expected_enhancements=(2, 1))
    assert evidence["layout"] == LAYOUT
    assert tuple(army.detachment_selection.detachment_ids for army in state.army_definitions) == (
        (MERCURIAL,),
        (COTERIE,),
    )
    assert config.army_catalog is not None
    for army, muster, disposition in zip(
        state.army_definitions,
        config.army_muster_requests,
        ("reconnaissance", "priority-assets"),
        strict=True,
    ):
        assert army.force_disposition_id == disposition
        assert army.warlord_selection is not None
        assert army.warlord_selection.unit_selection_id == "fulgrim"
        assert sum(unit.datasheet_id == "000004088" for unit in army.units) == 2
        assert (
            calculate_mfm_army_points(
                catalog=config.army_catalog,
                request=muster,
                source_package=mfm_2026_10.source_package(),
            ).total_points
            == 2000
        )
    assert any(use.stratagem_id == "000010015004" for use in state.stratagem_use_records)
    settlements = state.faction_rule_states_for_player(
        player_id=PLAYERS[1], state_kind=coterie_rule.SETTLEMENT_STATE_KIND
    )
    assert len(settlements) == 2
    for round_number, settlement in enumerate(settlements, start=1):
        assert settlement.payload == {
            "battle_round": round_number,
            "quantity": 1,
            "destruction_ids": [],
            "passed": False,
            "points": 0,
        }
    checkpoint = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
