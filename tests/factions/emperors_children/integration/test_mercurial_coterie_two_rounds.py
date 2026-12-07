"""Native two-round progression with two separate October MFM detachments."""

from functools import partial
from time import monotonic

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
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battle_round_hooks import (
    SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE,
)
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.coterie_of_the_conceited import (  # noqa: E501
    rule as coterie_rule,
)
from warhammer40k_core.engine.phase import GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10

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
