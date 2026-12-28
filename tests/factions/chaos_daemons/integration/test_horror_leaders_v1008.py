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


@pytest.mark.parametrize(
    ("body", "seed", "succeeds"),
    [
        pytest.param(BLUE, "0202", True, id="blue-brimstone"),
        pytest.param(PINK, "4e93", False, id="pink-failed"),
        pytest.param(PINK, "763d", True, id="pink-handoff"),
    ],
)
def test_hazardous_split_after_herald_finishes_shooting(
    body: str, seed: str, succeeds: bool
) -> None:
    from copy import deepcopy
    from dataclasses import replace

    from tests.factions.chaos_daemons.december_game import events as lifecycle_events
    from tests.factions.chaos_daemons.enrapturess import assert_replay
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind, UnitPlacement
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
    from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind

    config = replace(horror_roster(CASTER, body, attached=True), private_rng_seed=seed * 16)
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(26.9, 55.7),),
            "guard": tuple(Pose.at(29 + i * 1.4, y) for y in (55, 56.4) for i in range(5)),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    guard = units["guard"]
    first, *others = guard.own_model_ids()
    slot = state.battlefield_state.model_placement_by_id(first)
    target = units["belakor"].unit_instance_id
    uid = rules_unit_view_by_id(
        state=state, unit_instance_id=guard.unit_instance_id
    ).unit_instance_id
    if body == PINK:
        destroy_models_with_recorded_mortal_wounds(
            state=state,
            decisions=life.decision_controller,
            unit_instance_id=uid,
            model_instance_ids=tuple(others),
            application_id="prior-attrition",
            destroying_player_id="player-b",
        )
        s = session_from_casualty_checkpoint(exact_restore(life))
        life = s.lifecycle
    else:
        s = formation_session(life)
    assert life.state is not None
    prior_ids = frozenset(d.departure_id for d in life.state.primary_battlefield_departure_states)
    assert begin(s).decision_type == "select_shooting_unit"
    q = shooting_request(s, uid)
    (row,) = [w for w in weapon_rows(q) if w["weapon_profile_id"] == "000001462:arcane-fireball:2"]
    assert row["model_instance_id"] in units["leader"].own_model_ids()
    declare_shooting(s, q, [row], [target])
    for i in range(3):
        assert begin(s).decision_type == "select_psychic_attack_modifier_ignores"
        choose(s, "keep-all-modifiers", result_id=f"step-{i}")
    if body == BLUE:
        q = begin(s)
        assert q.decision_type == "select_mortal_wound_model"
        assert {o.option_id for o in q.options} == set(guard.own_model_ids())
        s = resume(s)
        life = s.lifecycle
        choose(s, first, result_id="step-3")
    records = life.decision_controller.event_log.records
    (completed,) = lifecycle_events(life, "attack_sequence_completed")
    (hazard,) = lifecycle_events(life, "hazardous_mortal_wounds_applied")
    (roll,) = lifecycle_events(life, "catalog_model_materialization_roll_resolved")
    (loss,) = [
        e
        for e in lifecycle_events(life, "model_destroyed")
        if payload_object(e.payload)["model_instance_id"] == first
    ]
    (packet,) = [
        e
        for e in lifecycle_events(life, "mortal_wound_model_destructions_finalized")
        if payload_object(e.payload)["model_destroyed_event_ids"] == [loss.event_id]
    ]
    assert (
        records.index(completed)
        < records.index(loss)
        < records.index(packet)
        < records.index(hazard)
        < records.index(roll)
    )
    info = payload_object(hazard.payload)
    assert info["attacking_unit_instance_id"] == uid
    assert info["hazardous_weapon_profile_ids"] == [row["weapon_profile_id"]]
    assert info["mortal_wounds"] == 1
    assert info["sequence_id"] == payload_object(completed.payload)["sequence_id"]
    proof = payload_object(roll.payload)
    assert proof["source_unit_instance_id"] == guard.unit_instance_id
    assert proof["destroyed_model_instance_id"] == first
    assert proof["attack_sequence_completed_event_id"] == completed.event_id
    assert proof["successful"] is succeeds
    saved = deepcopy(life.to_payload())
    saved["decisions"]["event_log"][records.index(hazard)]["event_type"] = "withheld_aggregate"
    with pytest.raises(GameLifecycleError, match="materialization Hazardous"):
        GameLifecycle.from_payload(saved)
    if succeeds:
        s = resume(s)
        q = begin(s)
        assert q.decision_type == "submit_catalog_model_materialization_placement"
        assert q.actor_id == "player-a"
        data = payload_object(q.payload)
        ids = data["model_instance_ids"]
        assert isinstance(ids, list)
        assert len(ids) == (2 if body == PINK else 1)
        spots = tuple(
            replace(slot, model_instance_id=payload_text(mid), pose=Pose.at(29 + 1.4 * k, 55))
            for k, mid in enumerate(ids)
        )
        proposal = PlacementProposalPayload(
            proposal_request_id=q.request_id,
            proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
            unit_instance_id=guard.unit_instance_id,
            placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
            attempted_placement=UnitPlacement(
                army_id=slot.army_id,
                player_id=slot.player_id,
                unit_instance_id=slot.unit_instance_id,
                model_placements=spots,
            ),
        )
        from warhammer40k_core.engine.catalog_model_materialization_runtime import (
            invalid_catalog_model_materialization_placement_status,
        )
        from warhammer40k_core.engine.decision_controller import DecisionController

        # Both malformed histories use the same real proposal as the legal
        # branch. One drops the aggregate and one repeats it after the offer.
        missing = DecisionController.from_payload(saved["decisions"])
        repeated = DecisionController.from_payload(life.decision_controller.to_payload())
        repeated.event_log.append(hazard.event_type, hazard.payload)
        duplicated = life.to_payload()
        duplicated["decisions"] = repeated.to_payload()
        with pytest.raises(GameLifecycleError, match="materialization duplicate Hazardous"):
            GameLifecycle.from_payload(duplicated)
        pending = life.state
        assert pending is not None
        before = pending.to_payload()
        first_record = len(s.lifecycle.decision_controller.records)
        status = s.submit_parameterized_payload(
            request_id=q.request_id,
            result_id="split",
            payload=validate_json_value(proposal.to_payload()),
        )
        accepted = s.lifecycle.decision_controller.records[first_record]
        assert accepted.request == q
        assert config.army_catalog is not None
        assert config.model_geometries is not None
        for damaged in (missing, repeated):
            assert damaged.queue.peek_next() == q
            checkpoint = damaged.to_payload()
            invalid = invalid_catalog_model_materialization_placement_status(
                state=pending,
                request=q,
                result=accepted.result,
                decisions=damaged,
                ability_indexes_by_player_id=runtime_content_bundle(
                    life
                ).ability_indexes_by_player_id,
                ruleset_descriptor=config.ruleset_descriptor,
                army_catalog=config.army_catalog,
                model_geometries=config.model_geometries,
            )
            assert invalid is not None
            assert invalid.status_kind is LifecycleStatusKind.INVALID
            assert pending.to_payload() == before
            assert damaged.to_payload() == checkpoint
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        assert len(events(s, "catalog_models_materialized")) == 1
        assert s.lifecycle.state is not None
        active = rules_unit_view_by_id(state=s.lifecycle.state, unit_instance_id=uid)
        assert {m.model_instance_id for m in active.alive_models()} == set(
            units["leader"].own_model_ids()
        ).union(() if body == PINK else others, (payload_text(mid) for mid in ids))
    assert begin(s).decision_type == "select_charging_unit"
    replacements = events(s, "catalog_unit_datasheet_replaced")
    if body == PINK and succeeds:
        (handoff,) = replacements
        assert handoff["source_event_id"] == completed.event_id
        assert handoff["replacement_datasheet_id"] == BLUE
        assert handoff["pruned_model_instance_ids"] == list(guard.own_model_ids())

        # The handoff prunes Pink models from the live roster, not from the
        # casualty ledger used by secondary missions at the Shooting boundary.
        from warhammer40k_core.engine.secondary_model_destruction_history import (
            secondary_model_destructions_for_boundary,
            validate_secondary_model_destruction_boundary_history,
        )

        paid = {m.model_instance_id: m.initial_wounds for m in guard.own_models}
        assert len(paid) == 10
        for current in (s.lifecycle, exact_restore(s.lifecycle)):
            boundary = current.state
            assert boundary is not None
            record = boundary.objective_control_records[-1]
            assert record.phase == "shooting"
            history = secondary_model_destructions_for_boundary(state=boundary, record=record)
            losses = [m for entry in history for m in entry.destroyed_models]
            assert len(losses) == len(paid)
            assert {m.model_instance_id: m.starting_wounds for m in losses} == paid
            assert all(
                entry.departure.affected_component_unit_instance_ids == (guard.unit_instance_id,)
                for entry in history
            )
            validate_secondary_model_destruction_boundary_history(
                state=boundary, record=record, history=history
            )
            prior = secondary_model_destructions_for_boundary(
                state=boundary, record=record, boundary_departure_ids=prior_ids
            )
            assert {m.model_instance_id for entry in prior for m in entry.destroyed_models} == set(
                others
            )
            with pytest.raises(GameLifecycleError, match="drifted from its boundary"):
                validate_secondary_model_destruction_boundary_history(
                    state=boundary, record=record, history=history, boundary_departure_ids=prior_ids
                )
            actual, *tail = history[0].destroyed_models
            wrong = replace(actual, starting_wounds=actual.starting_wounds + 1)
            altered = replace(history[0], destroyed_models=(wrong, *tail))
            with pytest.raises(GameLifecycleError, match="drifted from shared history"):
                validate_secondary_model_destruction_boundary_history(
                    state=boundary, record=record, history=(altered, *history[1:])
                )
            with pytest.raises(GameLifecycleError, match="duplicates an occurrence"):
                validate_secondary_model_destruction_boundary_history(
                    state=boundary, record=record, history=(*history, history[0])
                )
    else:
        assert not replacements
    assert_replay(s)

    if body == BLUE:
        # A later physical loss belongs in the battlefield history. Only models
        # present at muster contribute to the attached unit destruction.
        from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
        from warhammer40k_core.engine.model_destruction_triggers import (
            record_model_destruction_occurrences,
        )
        from warhammer40k_core.engine.primary_historical_event_integrity import (
            validate_primary_historical_event_integrity,
        )

        branch = exact_restore(s.lifecycle)
        branch_state = branch.state
        assert branch_state is not None
        (created,) = events(s, "catalog_models_materialized")
        created_ids = created["model_instance_ids"]
        assert isinstance(created_ids, list)
        (replacement,) = map(payload_text, created_ids)
        (leader,) = units["leader"].own_model_ids()
        for mid in (replacement, *others, leader):
            destroy_rule_model_for_fixture(
                state=branch_state,
                decisions=branch.decision_controller,
                model_id=mid,
                destroying_player_id="player-b",
                source_unit_id=None,
                source_model_id=None,
            )
        record_model_destruction_occurrences(
            state=branch_state,
            decisions=branch.decision_controller,
            registry=runtime_content_bundle(branch).unit_destroyed_hook_registry,
        )
        (completion,) = branch_state.primary_unit_destruction_states
        assert completion.destroyed_unit_instance_id == uid
        links = set(completion.source_battlefield_departure_ids)
        departures = {
            d.removed_model_instance_ids[0]: d.departure_id
            for d in branch_state.primary_battlefield_departure_states
        }
        assert set(departures) == {first, *others, replacement, leader}
        assert links == {departures[mid] for mid in (first, *others, leader)}
        validate_primary_historical_event_integrity(
            state=branch_state,
            event_records=branch.decision_controller.event_log.records,
            decision_records=branch.decision_controller.records,
            require_muster_event_provenance=True,
        )
        # Every physical loss still requires its own recorded departure.
        log = branch.decision_controller.event_log.records
        (mirror,) = [
            event
            for event in log
            if event.event_type == "primary_battlefield_departure_recorded"
            and payload_object(
                payload_object(event.payload)["primary_battlefield_departure_state"]
            )["departure_id"]
            == departures[replacement]
        ]
        with pytest.raises(GameLifecycleError, match="one authoritative recorded event"):
            validate_primary_historical_event_integrity(
                state=branch_state,
                event_records=tuple(event for event in log if event != mirror),
                decision_records=branch.decision_controller.records,
                require_muster_event_provenance=True,
            )
