"""Public ingress authority: no preceding setup or unrelated phases."""

import json

import pytest

from tests.support.section02_fixtures import Section02Definitions
from tests.support.section09_fixtures import events
from tests.support.section20_fixtures import SPAWN, ingress_request, reserve_scene, submit_ingress
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.ingress_lifetimes import ingress_movement_locked
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.reserves import ReserveStatus
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("sheet", ["000004193", SPAWN])
def test_public_ingress_rejects_malformed_then_bad_geometry_and_commits_fresh_retry(
    section20_definitions: Section02Definitions, sheet: str
) -> None:
    s = reserve_scene(section20_definitions, sheet=sheet)
    session = s.session()
    request = ingress_request(session, s.unit)
    before = s.state.to_payload()
    records = session.lifecycle.decision_controller.to_payload()
    invalid = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="s20:malformed",
        payload={"proposal_request_id": request.request_id},
    )
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert s.state.to_payload() == before
    assert session.lifecycle.decision_controller.to_payload() == records
    invalid = submit_ingress(
        session,
        request,
        s.unit,
        tuple(Pose.at(20, 15 + i * 2.5) for i in range(len(s.unit.own_models))),
        result_id="s20:bad-strip",
    )
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert s.state.battlefield_state is not None
    assert s.state.battlefield_state.unit_placement_or_none(s.unit.unit_instance_id) is None
    assert s.state.reserve_states[0].status is ReserveStatus.IN_RESERVES
    assert not s.state.phase_movement_history
    retry = session.lifecycle.pending_decision_request()
    assert retry is not None
    assert retry.decision_type == "select_movement_unit"
    status = session.submit_option(
        request_id=retry.request_id, result_id="s20:retry-select", option_id=s.unit.unit_instance_id
    )
    assert status.decision_request is not None
    status = session.submit_option(
        request_id=status.decision_request.request_id,
        result_id="s20:retry-ingress",
        option_id="ingress",
    )
    assert status.decision_request is not None
    status = submit_ingress(
        session,
        status.decision_request,
        s.unit,
        tuple(Pose.at(2, 15 + i * 2.5) for i in range(len(s.unit.own_models))),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    arrived = s.state.reserve_state_for_unit(s.unit.unit_instance_id)
    assert arrived is not None
    assert arrived.status is ReserveStatus.ARRIVED
    assert (
        tuple(
            p.model_instance_id
            for p in s.state.battlefield_state.unit_placement_by_id(
                s.unit.unit_instance_id
            ).model_placements
        )
        == s.unit.own_model_ids()
    )
    history = s.state.phase_movement_history[-1]
    assert history.is_ingress
    assert history.setup_kind is not None
    assert history.model_instance_ids == s.unit.own_model_ids()
    assert (
        events(session, "reinforcement_unit_arrived")[-1]["unit_instance_id"]
        == s.unit.unit_instance_id
    )
    for phase, locked in (
        (BattlePhase.MOVEMENT, True),
        (BattlePhase.SHOOTING, True),
        (BattlePhase.CHARGE, False),
        (BattlePhase.FIGHT, False),
    ):
        s.state.battle_phase_index = s.state.battle_phase_sequence.index(phase)
        assert ingress_movement_locked(s.state, s.unit.unit_instance_id) is locked
    s.state.battle_phase_index = s.state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    for viewer in ("owner", "opponent"):
        view = session.view(viewer_player_id=viewer)
        assert json.loads(json.dumps(view)) == view
    assert (
        json.loads(json.dumps(session.lifecycle.decision_controller.to_payload()))
        == session.lifecycle.decision_controller.to_payload()
    )


def test_supported_core_checkpoint_ingress_preserves_restore_and_exact_replay() -> None:
    from tests.order63_reserve_transport_helpers import reserve_transport_session
    from tests.order63_reserve_transport_helpers import submit_ingress as canonical_ingress

    # The native clause kernel deliberately has no admitted complete roster.
    # Keep strict restoration assertions at an existing supported Core checkpoint,
    # retaining the separate native-provider/roster and Q18-01 qualifications.
    session = reserve_transport_session()
    initial = session.lifecycle.to_payload()
    canonical_ingress(session)
    final = session.lifecycle.to_payload()
    restored = LocalGameSession.from_persistence_payload(
        json.loads(json.dumps(session.to_persistence_payload()))
    )
    assert restored.lifecycle.to_payload() == final
    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id="s20:ingress",
            initial_lifecycle_payload=initial,
            final_lifecycle=session.lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay


def _raised_enemy_session(*, frame: bool, enemy_y: float) -> LocalGameSession:
    from dataclasses import replace

    from tests.core_stratagem_helpers import _config
    from tests.disembark_eligibility_helpers import disembark_session
    from warhammer40k_core.core.datasheet import BaseSizeDefinition, BaseSizeKind
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import necron_constructs_v1008

    # The Core enemy borrows the provisional raised square and its 120 x 92 mm
    # support. Only FRAME changes which parts count for horizontal clearance.
    key = "core-vehicle-monster"
    config = _config(beta_datasheet_ids=(key,))
    catalog = config.army_catalog
    sheet = catalog.datasheet_by_id(key)
    (profile,) = sheet.model_profiles
    profile = replace(
        profile, base_size=BaseSizeDefinition(BaseSizeKind.OVAL, length_mm=120, width_mm=92)
    )
    sheet = replace(sheet, model_profiles=(profile,))
    if frame:
        sheet = replace(
            sheet, keywords=replace(sheet.keywords, keywords=(*sheet.keywords.keywords, "FRAME"))
        )
    alpha, beta = config.army_muster_requests
    (enemy,) = beta.unit_selections
    (selected,) = enemy.model_profile_selections
    enemy = replace(
        enemy, model_profile_selections=(replace(selected, model_profile_id=key, model_count=1),)
    )
    config = replace(
        config,
        army_catalog=replace(
            catalog,
            datasheets=tuple(sheet if d.datasheet_id == key else d for d in catalog.datasheets),
        ),
        model_geometries=(
            replace(necron_constructs_v1008.construct_geometry("obelisk"), model_profile_id=key),
        ),
        army_muster_requests=(alpha, replace(beta, unit_selections=(enemy,))),
    )
    return disembark_session(
        config=config,
        reserve_transport=True,
        unit_poses={
            "army-alpha:remaining-unit": tuple(Pose.at(30 + i * 1.3, 30) for i in range(5)),
            "army-beta:enemy-unit": (Pose.at(12, enemy_y),),
        },
    )


@pytest.mark.parametrize("frame", [True, False])
def test_ingress_enemy_projection_requires_horizontal_clearance(*, frame: bool) -> None:
    from tests.disembark_eligibility_helpers import TRANSPORT_ID
    from tests.order63_reserve_transport_helpers import placement
    from tests.support.section03_fixtures import scenario
    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
    from warhammer40k_core.engine.reserves import resolve_reserve_arrival

    # 15.55 - 2 - (92.5 + 50) / 25.4 < 8, while using the support clears 8.
    session = _raised_enemy_session(frame=frame, enemy_y=15.55)
    state = session.lifecycle.state
    assert state is not None
    result = resolve_reserve_arrival(
        scenario=scenario(state),
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        reserve_state=state.reserve_states[0],
        attempted_placement=placement(session, TRANSPORT_ID, x=12, y=2),
        battle_round=2,
        placement_kind=BattlefieldPlacementKind.STRATEGIC_RESERVES,
    )
    assert [v.violation_code.value for v in result.violations] == (
        ["reserve_enemy_distance"] if frame else []
    )
    assert result.is_valid is not frame


@pytest.mark.parametrize(
    ("frame", "y", "valid"), [(True, 4.9, False), (True, 4.7, True), (False, 4.9, True)]
)
def test_rapid_passengers_inherit_horizontal_enemy_projection(
    *, frame: bool, y: float, valid: bool
) -> None:
    from tests.disembark_eligibility_helpers import PASSENGER_ID
    from tests.order63_reserve_transport_helpers import rapid_disembark
    from tests.order63_reserve_transport_helpers import submit_ingress as canonical_ingress
    from warhammer40k_core.engine.damage_allocation import unit_by_id

    # The carrier clears 8 inches. Moving the passengers 0.2 inches forward
    # takes their leading edges across the same limit.
    session = _raised_enemy_session(frame=frame, enemy_y=17)
    initial = session.lifecycle.to_payload()
    canonical_ingress(session)
    status = rapid_disembark(session, y=y)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert (status.status_kind is not LifecycleStatusKind.INVALID) is valid, status
    assert (state.battlefield_state.unit_placement_or_none(PASSENGER_ID) is not None) is valid
    assert (PASSENGER_ID in state.transport_cargo_states[0].embarked_unit_instance_ids) is not valid
    if not valid:
        assert isinstance(status.payload, dict)
        violations = status.payload["violations"]
        assert isinstance(violations, list)
        passenger = unit_by_id(state=state, unit_instance_id=PASSENGER_ID)
        assert len(violations) == len(passenger.own_models)
        blocked: list[str] = []
        for violation in violations:
            assert isinstance(violation, dict)
            assert violation["violation_code"] == "rapid_disembark_ingress_restriction"
            passenger_id = violation["model_instance_id"]
            assert isinstance(passenger_id, str)
            blocked.append(passenger_id)
        assert set(blocked) == set(passenger.own_model_ids())
    if frame:
        replay = ReplayRunner(
            ReplayArtifact.capture(
                artifact_id="s20:raised",
                initial_lifecycle_payload=initial,
                final_lifecycle=session.lifecycle,
            )
        ).run()
        assert replay.reproduced_exactly, replay
