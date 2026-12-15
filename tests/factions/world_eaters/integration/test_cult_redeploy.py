"""Strategic Slaughter from the December player lists through the deployment adapter."""

from dataclasses import replace

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    SETUP,
    assert_exact_replay,
    config_for_cult,
    cult_deployment_pose,
)
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.phase import GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.reserves import ReserveKind, ReserveStatus, ReserveUnitPointValue


def test_strategic_slaughter_redeploys_three_mixed_units_per_player() -> None:
    session = LocalGameSession()
    config = config_for_cult(redeploy=True)
    reserve_points = tuple(
        ReserveUnitPointValue(
            f"{army.army_id}:{unit.unit_selection_id}",
            unit.points
            + sum(
                item.points
                for item in army.enhancement_point_values
                if item.target_unit_selection_id == unit.unit_selection_id
            ),
            unit.source_id,
        )
        for army in config.army_muster_requests
        for unit in army.unit_points
    )
    session.start(replace(config, reserve_unit_points=reserve_points))
    state = session.lifecycle.state
    assert state is not None
    remaining = {
        f"player-{side}": [f"cult-{side}:{u}" for u in ("jakhals", "goremongers", "jakhals-2")]
        for side in ("a", "b")
    }
    selected: list[str] = []
    for i in range(55):
        request = pending_request(session)
        if state.stage is GameLifecycleStage.BATTLE:
            break
        family = request.decision_type
        result_id = f"redeploy:{i}"
        if family == "submit_deployment_placement":
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=deployment_placement_payload_for_request(
                    session.lifecycle,
                    request=request,
                    pose_factory=lambda i, p, m: cult_deployment_pose(i, p, m, forward=False),
                ),
            )
        else:
            if family == "select_redeploy_unit":
                assert request.actor_id is not None
                roster = remaining[request.actor_id]
                choices = {
                    o.option_id: o.payload
                    for o in request.options
                    if o.option_id.startswith("redeploy_to_strategic_reserves:")
                }
                if roster:
                    unit_id = roster.pop(0)
                    selected.append(unit_id)
                    option = f"redeploy_to_strategic_reserves:{unit_id}"
                    grant = choices[option]
                    assert isinstance(grant, dict)
                    assert grant["ignore_strategic_reserves_limit"] is True
                    assert all(
                        "angron" not in key and "slaughterbound" not in key for key in choices
                    )
                else:
                    assert not choices
                    option = "complete_redeploys"
            elif family in ("select_deployment_unit", "resolve_sequencing_order"):
                option = request.options[0].option_id
            else:
                option = SETUP[family]
            status = session.submit_option(
                request_id=request.request_id, result_id=result_id, option_id=option
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    assert state.stage is GameLifecycleStage.BATTLE
    assert len(selected) == 6
    assert state.battlefield_state is not None
    for unit_id in selected:
        reserve = state.reserve_state_for_unit(unit_id)
        assert reserve is not None
        assert reserve.reserve_kind is ReserveKind.STRATEGIC_RESERVES
        assert reserve.status is ReserveStatus.IN_RESERVES
        assert state.battlefield_state.unit_placement_or_none(unit_id) is None
    for side in ("a", "b"):
        assert (
            state.battlefield_state.unit_placement_or_none(f"cult-{side}:goremongers-2") is not None
        )
    assert_exact_replay(session)
