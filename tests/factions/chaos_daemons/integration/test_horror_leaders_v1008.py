"""December native Horror attachments against the selected stock superset."""

import pytest

from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import exact_restore
from tests.factions.chaos_daemons.enrapturess import resume
from tests.factions.chaos_daemons.horror_leaders import BLUE, CASTER, FLUX, PINK, horror_roster
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import declare_shooting, shooting_request, weapon_rows
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import validate_roster_legality
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stealth import stealth_source_inventory
from warhammer40k_core.engine.unit_coherency import rules_unit_coherency_result
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("leader", [FLUX, CASTER], ids=["fluxmaster", "changecaster"])
@pytest.mark.parametrize("body", [PINK, BLUE], ids=["pink", "blue"])
@pytest.mark.parametrize("attached", [True, False], ids=["attached", "nearby"])
def test_horror_leader_window(leader: str, body: str, attached: bool) -> None:
    config = horror_roster(leader, body, attached=attached)
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(26.9, 55.7),),
            "guard": tuple(Pose.at(29 + i * 1.4, y) for y in (55, 56.4) for i in range(5)),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b" if leader == FLUX else "player-a",
    )
    state = life.state
    assert state is not None
    view = rules_unit_view_by_id(state=state, unit_instance_id=units["guard"].unit_instance_id)
    assert view.is_attached_rules_unit is attached
    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    own_ids = set(units["guard"].own_model_ids())
    (bearer,) = units["leader"].own_model_ids()
    assert {m.model_instance_id for m in view.alive_models()} == own_ids | (
        {bearer} if attached else set()
    )
    assert rules_unit_coherency_result(
        scenario=battlefield_scenario_for_state(state=state),
        ruleset_descriptor=config.ruleset_descriptor,
        rules_unit=view,
    ).is_coherent
    target = units["belakor"].unit_instance_id
    registry = runtime_content_bundle(life).runtime_modifier_registry
    _, covered, _ = stealth_source_inventory(
        state=state,
        target_unit_instance_id=view.unit_instance_id,
        runtime_modifier_registry=registry,
    )
    assert covered == (own_ids | {bearer} if attached and leader == FLUX else set())
    if leader == FLUX:
        session = _defend(session, view.unit_instance_id, target, attached, own_ids)
    else:
        session = _attack(session, view.unit_instance_id, target, attached, body, own_ids)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="horror-leader")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


def _defend(
    session: LocalGameSession, unit: str, shooter: str, attached: bool, guards: set[str]
) -> LocalGameSession:
    choose(session, shooter, result_id="attacker")
    choose(session, "decline_shooting_unit_grant", result_id="decline")
    declaration = choose(session, "normal", result_id="normal")
    (weapon,) = [
        w
        for w in weapon_rows(declaration)
        if w["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    ]
    declare_shooting(session, declaration, [weapon], [unit])
    current = begin(session)
    assert (current.decision_type == "select_psychic_attack_modifier_ignores") is attached
    if attached:
        context = payload_object(current.payload)
        assert context["target_unit_instance_id"] == unit
        assert context["skill_modifier"] == 1
    session = resume(session)
    for i in range(24):
        current = begin(session)
        if current.decision_type == "select_psychic_attack_modifier_ignores":
            assert attached
            choose(session, "keep-all-modifiers", result_id=f"keep-{i}")
        elif current.decision_type in (
            "select_damage_allocation_model",
            "select_mortal_wound_model",
        ):
            assert {o.option_id for o in current.options} <= guards
            choose(session, current.options[0].option_id, result_id=f"allocate-{i}")
        else:
            break
    assert current.decision_type in {
        "submit_catalog_model_materialization_placement",
        "select_charging_unit",
        "select_shooting_unit",
    }
    assert events(session, "attack_sequence_completed")
    saves = [
        payload_object(e["payload"])
        for e in events(session, "attack_sequence_step")
        if e["step"] == "save"
    ]
    assert any(save["unmodified_roll"] != 6 for save in saves), saves
    assert all(payload_text(save["allocated_model_id"]) in guards for save in saves)
    assert all(
        record.request.decision_type != "select_dice_result_override"
        for record in session.lifecycle.decision_controller.records
    )
    assert not events(session, "dice_result_overridden")
    assert not events(session, "dice_result_override_declined")
    exact_restore(session.lifecycle)
    return session


def _attack(
    session: LocalGameSession, unit: str, target: str, attached: bool, body: str, guards: set[str]
) -> LocalGameSession:
    declaration = shooting_request(session, unit)
    profile = {
        BLUE: "000002583:coruscating-blue-flames:1",
        PINK: "000002584:coruscating-pink-flames:standard",
    }[body]
    weapons = [w for w in weapon_rows(declaration) if w["weapon_profile_id"] == profile]
    assert {payload_text(w["model_instance_id"]) for w in weapons} == guards
    session = resume(session)
    declare_shooting(session, declaration, weapons, [target] * len(weapons))
    for i in range(60):
        current = begin(session)
        if current.decision_type in ("select_charging_unit", "select_shooting_unit"):
            break
        assert current.decision_type == "select_psychic_attack_modifier_ignores", (
            current.decision_type
        )
        choose(session, "keep-all-modifiers", result_id=f"retain-{i}")
    assert events(session, "attack_sequence_completed")
    hits = [
        payload_object(e["payload"])
        for e in events(session, "attack_sequence_step")
        if e["step"] == "hit"
    ]
    critical = [h for h in hits if h["critical"]]
    assert critical
    assert all(h["generated_hits"] == 1 + int(attached) for h in critical)
    exact_restore(session.lifecycle)
    return session


@pytest.mark.parametrize(
    ("leader", "body", "duplicate", "reason"),
    [
        (FLUX, "000001142", False, "not allowed by source datasheet"),
        (CASTER, "000001142", False, "not allowed by source datasheet"),
        ("000001589", BLUE, False, "not allowed by source datasheet"),
        ("000001589", PINK, False, "not allowed by source datasheet"),
        ("000001148", BLUE, False, "no attachment eligibility"),
        ("000001148", PINK, False, "no attachment eligibility"),
        (FLUX, BLUE, True, "exceeds one Leader"),
        (FLUX, PINK, True, "exceeds one Leader"),
    ],
)
def test_reject_wrong_or_duplicate_horror_leader(
    leader: str, body: str, duplicate: bool, reason: str
) -> None:
    config = horror_roster(leader, body, attached=True, duplicate=duplicate)
    assert config.army_catalog is not None
    report = validate_roster_legality(
        catalog=config.army_catalog,
        request=config.army_muster_requests[0],
        model_geometries=config.model_geometries,
    )
    assert not report.is_legal
    (violation,) = report.violations
    assert violation.violation_code == "attachment_declaration_invalid"
    assert reason in violation.message
