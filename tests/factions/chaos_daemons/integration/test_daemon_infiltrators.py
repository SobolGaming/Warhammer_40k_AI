"""Restore the complete formation and verify the deployed physical footprint."""

from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.enrapturess import enrapturess_config, resume
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object
from warhammer40k_core.adapters.capability_manifest_runtime import (
    validate_selected_ability_runtime_evidence,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.ability_coverage import ability_coverage_rows_from_catalog
from warhammer40k_core.engine.army_mustering import validate_roster_legality
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.faction_content.runtime_evidence import (
    active_runtime_evidence_inventory,
)
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose

ANCHORS = {
    "scribes": (2.7, 57),
    "leader": (8, 57),
    "tree": (4.6, 42),
    "mirror": (19, 57),
    "blue": (2, 37),
    "belakor": (40.8, 2.4),
}


def pose(index: int, _player: str, model: str) -> Pose:
    x, y = ANCHORS[model.split(":")[1]]
    return Pose.at(x + 1.35 * (index % 5), y + 1.35 * (index // 5))


def test_infiltrators_against_both_zones() -> None:
    c = enrapturess_config(attached=False, solo=True, seed="01")
    assert c.army_catalog is not None
    a, b = c.army_muster_requests
    assert a.warlord_selection is not None
    units = tuple(
        UnitMusterSelection(
            unit_selection_id=key,
            datasheet_id=mid.split(":")[0],
            model_profile_selections=(ModelProfileSelection(mid, n),),
        )
        for key, mid, n in [
            ("scribes", "000001119:the-blue-scribes", 1),
            ("blue", "000002583:blue-horrors", 10),
            ("tree", "000001470:feculent-gnarlmaw", 1),
            ("leader", "000004100:tormentbringer", 1),
            ("mirror", "000001647:contorted-epitome", 1),
        ]
    )
    a0 = replace(
        a,
        unit_selections=units,
        warlord_selection=replace(
            a.warlord_selection,
            unit_selection_id="scribes",
            model_profile_id="000001119:the-blue-scribes",
        ),
        unit_points=(),
        points_source_package_id=None,
    )
    amounts = calculate_mfm_army_points(
        catalog=c.army_catalog, request=a0
    ).roster_unit_point_values()
    a = replace(a0, points_source_package_id=a.points_source_package_id, unit_points=amounts)
    assert a.roster_legality_required
    assert b.roster_legality_required
    restored_request = type(a).from_payload(a.to_payload())
    assert restored_request == a
    assert validate_roster_legality(
        catalog=c.army_catalog, request=restored_request, model_geometries=c.model_geometries
    ).is_legal
    for unit in units:
        (profile,) = unit.model_profile_selections
        for count in [9, 11] if unit.unit_selection_id == "blue" else [2]:
            invalid = replace(unit, model_profile_selections=(replace(profile, model_count=count),))
            altered = replace(a, unit_selections=tuple(invalid if u == unit else u for u in units))
            report = validate_roster_legality(
                catalog=c.army_catalog,
                request=type(a).from_payload(altered.to_payload()),
                model_geometries=c.model_geometries,
            )
            assert not report.is_legal
            assert [
                (v.violation_code, v.unit_selection_id)
                for v in report.violations
                if v.violation_code == "unit_selection_invalid"
            ] == [("unit_selection_invalid", unit.unit_selection_id)]
    session = LocalGameSession()
    session.start(replace(c, army_muster_requests=(a, b)))
    status = session.advance_until_decision_or_terminal()
    denied: set[str] = set()
    while session.decision_record_count() < 32:
        state = session.lifecycle.state
        assert state is not None
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
        q = status.decision_request
        assert q is not None
        kind = q.decision_type
        if state.battle_round == 1:
            break
        result_id = f"bundle-{session.decision_record_count()}"
        if kind == "submit_deployment_placement":
            proposal = deployment_placement_payload_for_request(
                session.lifecycle, request=q, pose_factory=pose
            )
            ctx = DeploymentPlacementRequest.from_decision_request_payload(q.payload)
            role = ctx.unit_instance_id.split(":")[1]
            if role in {"tree", "blue", "mirror"}:

                def forbidden(i: int, _player: str, _model: str, role: str = role) -> Pose:
                    if role == "mirror":
                        return Pose.at(*ANCHORS["tree"])
                    return Pose.at(4 + 1.35 * (i % 5), 3 + 1.35 * (i // 5))

                bad = deployment_placement_payload_for_request(
                    session.lifecycle, request=q, pose_factory=forbidden
                )
                before = session.lifecycle.to_payload()
                refused = session.submit_parameterized_payload(
                    request_id=q.request_id, result_id="invalid-" + role, payload=bad
                )
                assert refused.status_kind is LifecycleStatusKind.INVALID
                violations = payload_object(refused.payload)["violations"]
                assert isinstance(violations, list)
                expected_code = (
                    "deployment_zone_violation"
                    if role == "mirror"
                    else "infiltrators_enemy_zone_distance"
                )
                assert {str(payload_object(v)["violation_code"]) for v in violations} == {
                    expected_code
                }
                affected = [payload_object(v)["model_instance_id"] for v in violations]
                assert sorted(x for x in affected if isinstance(x, str)) == sorted(
                    ctx.model_instance_ids
                )
                assert affected.count(None) == int(role == "mirror")
                assert session.lifecycle.to_payload() == before
                session = resume(session)
                denied.add(role)
            status = session.submit_parameterized_payload(
                request_id=q.request_id, result_id=result_id, payload=proposal
            )
        else:
            option = (
                q.options[0].option_id
                if kind == "select_deployment_unit"
                else {
                    "select_secondary_missions": "fixed:assassination:bring_it_down",
                    "select_reserve_declaration": "complete_reserve_declarations",
                    "select_prebattle_action": "complete_prebattle_actions",
                }[kind]
            )
            status = session.submit_option(
                request_id=q.request_id, result_id=result_id, option_id=option
            )
    else:
        pytest.fail("Did not reach the opening of the battle")
    assert denied == {"blue", "tree", "mirror"}
    assert state.battle_round == 1
    assert state.battlefield_state is not None
    assert len(state.battlefield_state.placed_model_ids()) == 15
    rows = ability_coverage_rows_from_catalog(
        catalog=c.army_catalog, datasheet_ids=tuple(u.datasheet_id for u in a.unit_selections)
    )
    assert len(rows) == 27
    assert all(row.support_stage.value == "engine_consumed" for row in rows)
    assert len({k for r in rows for k in r.runtime_consumer_ids}) == 20
    expected = active_runtime_evidence_inventory(runtime_content_bundle(session.lifecycle))
    restored = resume(session)
    actual = active_runtime_evidence_inventory(runtime_content_bundle(restored.lifecycle))
    assert expected == actual
    validate_selected_ability_runtime_evidence(
        ability_rows=rows, expected_active_evidence=expected, active_evidence=actual
    )
    rep = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="deployment")).run()
    assert rep.reproduced_exactly
    assert rep.reproduced_decision_count == session.decision_record_count() == 16
    print("exact", rep.reproduced_decision_count, rep.final_event_log_hash, flush=True)
