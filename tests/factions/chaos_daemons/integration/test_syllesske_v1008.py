"""Delightful Agonies after a native Lord of Change shooting attack."""

from dataclasses import replace
from typing import cast

from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.december_game import december_config, events
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_state import UnitPlacement
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_clause_is_supported_first_death_return,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
from warhammer40k_core.engine.return_placement_legality import validate_returned_model_endpoints
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.rule_ir import (
    RuleConditionKind,
    RuleIR,
    RuleIRPayload,
    parameter_payload,
)


def test_syllesske_returns_only_outside_enemy_engagement_range() -> None:
    catalog = december_config().army_catalog
    assert catalog is not None
    (source,) = (
        ability
        for ability in catalog.datasheet_by_id("000001649").abilities
        if ability.ability_id == "000001649:delightful-agonies"
    )
    (clause,) = RuleIR.from_payload(cast(RuleIRPayload, source.rule_ir_payload)).clauses
    (distance,) = (c for c in clause.conditions if c.kind is RuleConditionKind.DISTANCE_PREDICATE)
    assert parameter_payload(distance.parameters)["object_quantity"] == "any"

    def accepts(key: str, value: str | bool) -> bool:
        assert key in parameter_payload(distance.parameters)
        revised = replace(
            distance,
            parameters=tuple(
                replace(p, value=value) if p.key == key else p for p in distance.parameters
            ),
        )
        candidate = replace(
            clause, conditions=tuple(revised if c is distance else c for c in clause.conditions)
        )
        return catalog_rule_clause_is_supported_first_death_return(candidate)

    assert accepts("object_quantity", "one_or_more")
    assert not accepts("object_quantity", "all")
    assert not accepts("negated", False)
    assert not accepts("object_allegiance", "friendly")
    assert not accepts("object_kind", "model")
    assert not accepts("range_kind", "distance")
    assert not accepts("predicate", "within")
    assert catalog_rule_clause_is_supported_first_death_return(clause)


def _config() -> GameConfig:
    base = december_config()
    catalog = base.army_catalog
    assert catalog is not None
    ours, theirs = base.army_muster_requests
    profile = "000001649:syllesske"
    assert ours.warlord_selection is not None
    target = UnitMusterSelection(
        unit_selection_id="syllesske",
        datasheet_id="000001649",
        model_profile_selections=(ModelProfileSelection(profile, 1),),
    )
    own = replace(
        ours,
        unit_selections=(target,),
        warlord_selection=replace(
            ours.warlord_selection, unit_selection_id="syllesske", model_profile_id=profile
        ),
        unit_points=(),
        points_source_package_id=None,
        attachment_declarations=(),
        detachment_selection=replace(ours.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        enhancement_point_values=(),
    )
    other = replace(
        theirs,
        unit_selections=tuple(
            u
            for u in theirs.unit_selections
            if u.unit_selection_id in ("belakor", "lord-of-change-1")
        ),
        unit_points=(),
        points_source_package_id=None,
        attachment_declarations=(),
        detachment_selection=replace(theirs.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        enhancement_point_values=(),
    )
    return replace(
        base,
        private_rng_seed="05" * 32,
        army_muster_requests=tuple(
            replace(
                request,
                points_source_package_id=ours.points_source_package_id,
                unit_points=calculate_mfm_army_points(
                    catalog=catalog, request=request
                ).roster_unit_point_values(),
            )
            for request in (own, other)
        ),
    )


def _lethal_volley() -> tuple[LocalGameSession, UnitPlacement, str, str]:
    life, units = formation_scene(
        config=_config(),
        origins={
            "syllesske": Pose.at(22, 57.5),
            "lord-of-change-1": Pose.at(37.2, 57.5),
            "belakor": Pose.at(6.9, 57.5),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    target = units["syllesske"].unit_instance_id
    original = state.battlefield_state.unit_placement_by_id(target)
    (casualty,) = original.model_placements
    session = formation_session(life)
    request = begin(session)
    assert request.decision_type == "select_faction_rule_shooting_phase_start_option"
    (spell,) = [o for o in request.options if o.option_id.endswith("_sustained_hits_d3")]
    choose(session, spell.option_id, result_id="magicks")
    choose(session, units["lord-of-change-1"].unit_instance_id, result_id="select")
    declaration = choose(session, "normal", result_id="normal")
    assert declaration.decision_type == "submit_shooting_declaration"
    weapons = [
        w
        for w in weapon_rows(declaration)
        if w["weapon_profile_id"]
        in {"000001120:bolt-of-change:focused-witchfire", "000001120:rod-of-sorcery:standard"}
    ]
    assert len(weapons) == 2
    result = submit(session, weapons, [target, target], "normal")
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    for i in range(36):
        request = begin(session)
        if request.decision_type == "select_shooting_unit":
            assert request.actor_id == "player-b"
            assert "complete_shooting_phase" in {o.option_id for o in request.options}
            assert state.current_battle_phase is BattlePhase.SHOOTING
            assert casualty.model_instance_id in state.battlefield_state.removed_model_ids
            assert not events(life, "return_on_death_roll_resolved")
            return session, original, units["lord-of-change-1"].unit_instance_id, f"finish-{i}"
        if request.decision_type == "select_target_replacement":
            assert casualty.model_instance_id in state.battlefield_state.removed_model_ids
        assert state.current_battle_phase is BattlePhase.SHOOTING, [
            payload_object(entry.payload)["success"]
            for entry in events(life, "return_on_death_roll_resolved")
        ]
        if request.decision_type in (
            "select_attack_weapon_group",
            "select_attack_allocation_order",
            "select_resolve_target_unit",
            "select_damage_allocation_model",
            "select_mortal_wound_model",
            "resolve_sequencing_order",
        ):
            option = request.options[0].option_id
        else:
            option = {
                "select_psychic_attack_modifier_ignores": "keep-all-modifiers",
                "select_target_replacement": "decline_target_replacement",
                "use_stratagem": "decline_stratagem_window",
                "resolve_reaction_window": "decline",
            }[request.decision_type]
        choose(session, option, result_id=f"finish-{i}")
    raise AssertionError("Missing phase-end choice")


def test_syllesske_delightful_agonies_returns_full_at_phase_end() -> None:
    from copy import deepcopy

    import pytest

    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
    from warhammer40k_core.engine.phase import GameLifecycleError

    session, original, source_unit, end_id = _lethal_volley()
    target = original.unit_instance_id
    (casualty,) = original.model_placements
    choose(session, "complete_shooting_phase", result_id=end_id)
    request = begin(session)
    assert request.decision_type == "submit_return_on_death_placement"
    life = session.lifecycle
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    assert request.actor_id == "player-a"
    assert state.current_battle_phase is BattlePhase.SHOOTING
    assert state.battlefield_state.model_placement_or_none(casualty.model_instance_id) is None
    (pending,) = state.pending_return_on_death
    assert pending.source_ability_id == "000001649:delightful-agonies"
    source = "40k-app:v1008:chaos-daemons:syllesske:000001649:delightful-agonies"
    assert pending.source_rule_id == source
    assert pending.source_clause_id == f"{source}:clause:001"
    spent = f"{source}/{source}:clause:001/{casualty.model_instance_id}/battle"
    assert state.return_on_death_consumed_keys == [spent]
    assert pending.destroyed_model_instance_id == casualty.model_instance_id
    assert pending.success_threshold == 2
    assert pending.resolution_timing == "phase_end"
    assert pending.placement_preference == "as_close_as_possible"
    assert pending.engagement_range_restriction
    assert not pending.resolved
    (roll,) = events(life, "return_on_death_roll_resolved")
    (death,) = events(life, "model_destroyed")
    assert payload_object(death.payload)["model_instance_id"] == casualty.model_instance_id
    assert payload_object(death.payload)["source_rules_unit_instance_id"] == source_unit
    (capture,) = events(life, "return_on_death_pending_created")
    assert payload_object(capture.payload)["model_destroyed_event_id"] == death.event_id
    assert payload_object(roll.payload)["pending_id"] == pending.pending_id
    assert payload_object(roll.payload)["success_threshold"] == 2
    assert payload_object(roll.payload)["success"] is True
    values = payload_object(payload_object(roll.payload)["roll_state"])["current_values"]
    assert isinstance(values, list)
    (face,) = values
    assert type(face) is int
    assert 2 <= face <= 6
    assert not events(life, "return_on_death_failed_roll")
    checkpoint = session.to_persistence_payload()
    resumed = LocalGameSession.from_persistence_payload(checkpoint)
    assert resumed.to_persistence_payload() == checkpoint
    # A self-consistent placement owned by the other player must be rejected
    # before resolving the pending return, restoring wounds or popping the queue.
    foreign_owner = replace(
        original,
        player_id="player-b",
        model_placements=(replace(casualty, player_id="player-b"),),
    )
    malformed = payload_object(validate_json_value(original.to_payload()))
    models = malformed["model_placements"]
    assert isinstance(models, list)
    payload_object(models[0])["pose"] = {}
    for result_id, invalid in (
        (
            "foreign-owner",
            {
                "submission_kind": request.decision_type,
                "attempted_placement": foreign_owner.to_payload(),
            },
        ),
        (
            "empty-pose",
            {"submission_kind": request.decision_type, "attempted_placement": malformed},
        ),
        (
            "unrelated-envelope",
            PlacementProposalPayload(
                proposal_request_id=request.request_id,
                proposal_kind=ProposalKind.REINFORCEMENT,
                placement_kind=BattlefieldPlacementKind.RETURN_TO_BATTLEFIELD,
                unit_instance_id=target,
                attempted_placement=original,
            ).to_payload(),
        ),
    ):
        rejected = resumed.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload=validate_json_value(invalid),
        )
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        assert resumed.to_persistence_payload() == checkpoint
        assert begin(resumed) == request
    # The original pose is still legal. An otherwise valid endpoint a quarter
    # inch away cannot satisfy the closest-possible requirement.
    displaced = replace(original, model_placements=(replace(casualty, pose=Pose.at(22.25, 57.5)),))
    assert casualty.pose.distance_2d_to(displaced.model_placements[0].pose) == 0.25
    validate_returned_model_endpoints(
        state=state,
        ruleset_descriptor=state.ruleset_descriptor_for_runtime_policy(),
        placements=displaced.model_placements,
        placement_label="Displaced return",
    )
    rejected = resumed.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="displaced",
        payload=validate_json_value(
            {
                "submission_kind": request.decision_type,
                "attempted_placement": displaced.to_payload(),
            }
        ),
    )
    assert rejected.status_kind is LifecycleStatusKind.INVALID
    assert (
        payload_object(rejected.payload)["invalid_reason"]
        == "malformed_or_invalid:GameLifecycleError"
    )
    assert resumed.to_persistence_payload() == checkpoint
    assert begin(resumed) == request
    result = resumed.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="restore",
        payload=validate_json_value(
            {"submission_kind": request.decision_type, "attempted_placement": original.to_payload()}
        ),
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.message
    after = resumed.lifecycle.state
    assert after is not None
    assert after.battlefield_state is not None
    assert after.battlefield_state.unit_placement_by_id(target) == original
    assert after.army_definitions[0].source_unit_by_id(target).own_models[0].current_wounds == 9
    assert after.pending_return_on_death_by_id(pending.pending_id).resolved
    assert after.return_on_death_consumed_keys == [spent]
    (completion,) = events(resumed.lifecycle, "return_on_death_set_back_up_completed")
    completed = payload_object(completion.payload)
    assert completed["request_id"] == request.request_id
    assert completed["placement"] == original.to_payload()
    assert completed["pending"] == replace(pending, resolved=True).to_payload()
    restored = LocalGameSession.from_persistence_payload(resumed.to_persistence_payload())
    assert restored.to_persistence_payload() == resumed.to_persistence_payload()
    assert restored.lifecycle.state is not None
    assert restored.lifecycle.state.return_on_death_consumed_keys == [spent]
    assert (
        ReplayRunner.from_payload(resumed.replay_artifact(artifact_id="syllesske"))
        .run()
        .reproduced_exactly
    )

    # After the return resolves, the spent key must still belong to that casualty.
    saved = restored.lifecycle.to_payload()
    (killer,) = after.army_definitions[1].source_unit_by_id(source_unit).own_models
    foreign = f"{source}/{source}:clause:001/{killer.model_instance_id}/battle"
    assert foreign != spent
    changes: tuple[list[str], ...] = ([], [foreign], sorted([spent, foreign]))
    for keys in changes:
        changed = deepcopy(saved)
        changed_state = changed["state"]
        assert changed_state is not None
        assert changed_state["return_on_death_consumed_keys"] == [spent]
        changed_state["return_on_death_consumed_keys"] = keys
        with pytest.raises(GameLifecycleError, match="return_on_death_consumed_keys"):
            GameLifecycle.from_payload(changed)
    assert restored.lifecycle.to_payload() == saved
    _second_shooting_death(restored, original, source_unit, spent)


def _second_shooting_death(
    session: LocalGameSession, original: UnitPlacement, source_unit: str, spent: str
) -> None:
    from tests.support.sorcerer_native import native_choice
    from warhammer40k_core.engine.destruction_provenance import (
        DestructionAttackKind,
        ModelDestructionAttribution,
    )

    life = session.lifecycle
    assert life.state is not None
    (first_return,) = life.state.pending_return_on_death
    assert first_return.resolved
    (casualty,) = original.model_placements
    mid = casualty.model_instance_id
    unit_id = original.unit_instance_id
    (first_death,) = events(life, "model_destroyed")
    (placement,) = events(life, "return_on_death_set_back_up_completed")
    saw_own_turn = False
    selected_spell = False
    for _ in range(48):
        q = begin(session)
        assert life.state is not None
        turn = life.state.battle_round, life.state.active_player_id
        assert turn in {(1, "player-b"), (2, "player-a"), (2, "player-b")}
        if turn == (2, "player-a"):
            saw_own_turn = True
        if turn == (2, "player-b") and q.decision_type == "select_shooting_unit":
            assert q.actor_id == "player-b"
            break
        if (
            turn == (2, "player-b")
            and q.decision_type == "select_faction_rule_shooting_phase_start_option"
        ):
            assert q.actor_id == "player-b"
            (spell,) = [o for o in q.options if o.option_id.endswith("_sustained_hits_d3")]
            choose(session, spell.option_id, result_id="second-magicks")
            selected_spell = True
            continue
        assert q.decision_type in {
            "select_faction_rule_battle_round_option",
            "resolve_sequencing_order",
            "select_movement_unit",
            "select_movement_action",
            "select_shooting_unit",
            "select_charging_unit",
            "use_stratagem",
            "submit_stratagem_target_proposal",
        }, q
        native_choice(session)
    else:
        raise AssertionError("Missing second enemy Shooting phase")
    assert saw_own_turn
    assert selected_spell
    assert life.state.battlefield_state is not None
    assert life.state.battlefield_state.unit_placement_by_id(unit_id) == original
    (returned,) = life.state.army_definitions[0].source_unit_by_id(unit_id).own_models
    assert returned.current_wounds == 9

    declarations: list[str] = []
    for step in range(64):
        q = begin(session)
        current = life.state
        assert current is not None
        assert (current.battle_round, current.active_player_id) == (2, "player-b")
        if current.current_battle_phase in (BattlePhase.CHARGE, BattlePhase.FIGHT):
            break
        assert current.current_battle_phase is BattlePhase.SHOOTING
        if q.decision_type == "select_shooting_unit":
            assert q.actor_id == "player-b"
            assert current.battlefield_state is not None
            if mid in current.battlefield_state.removed_model_ids:
                choose(session, "complete_shooting_phase", result_id="second-end")
                continue
            assert len(declarations) < 2
            shooter = source_unit if not declarations else "cav:belakor"
            profiles = (
                ("000001120:bolt-of-change:focused-witchfire", "000001120:rod-of-sorcery:standard")
                if not declarations
                else ("000001148:betraying-shades:witchfire",)
            )
            choose(session, shooter, result_id=f"second-unit-{step}")
            request = choose(session, "normal", result_id=f"second-mode-{step}")
            assert request.decision_type == "submit_shooting_declaration"
            rows = [r for r in weapon_rows(request) if r["weapon_profile_id"] in profiles]
            assert len(rows) == len(profiles)
            assert all(any(row["weapon_profile_id"] == p for row in rows) for p in profiles)
            result = submit(
                session, rows, [unit_id] * len(rows), "normal", result_id=f"second-shot-{step}"
            )
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
            declarations.append(shooter)
            continue
        if q.decision_type == "select_target_replacement":
            choose(session, "decline_target_replacement", result_id=f"second-decline-{step}")
            continue
        assert q.decision_type in {
            "select_attack_weapon_group",
            "select_attack_allocation_order",
            "select_resolve_target_unit",
            "select_damage_allocation_model",
            "select_mortal_wound_model",
            "resolve_sequencing_order",
            "select_psychic_attack_modifier_ignores",
            "use_stratagem",
            "submit_stratagem_target_proposal",
            "resolve_reaction_window",
        }, q
        native_choice(session)
    else:
        raise AssertionError("Second Shooting phase did not close")
    assert declarations
    assert current.battlefield_state is not None
    assert mid in current.battlefield_state.removed_model_ids
    assert not current.army_definitions[0].source_unit_by_id(unit_id).own_models[0].is_alive
    first, second = [
        e
        for e in events(life, "model_destroyed")
        if payload_object(e.payload)["model_instance_id"] == mid
    ]
    assert first == first_death
    trace = life.decision_controller.event_log.records
    assert trace.index(placement) < trace.index(second)
    assert isinstance(second.payload, dict)
    kill = ModelDestructionAttribution.from_model_destroyed_payload(second.payload)
    assert kill.destroying_player_id == "player-b"
    assert kill.source_rules_unit_instance_id == declarations[-1]
    assert kill.destruction_provenance.attack_kind is DestructionAttackKind.RANGED
    assert current.pending_return_on_death == [first_return]
    assert current.return_on_death_consumed_keys == [spent]
    for kind in (
        "pending_created",
        "roll_resolved",
        "set_back_up_requested",
        "set_back_up_completed",
    ):
        (original_event,) = events(life, "return_on_death_" + kind)
        assert trace.index(original_event) < trace.index(second)
    saved = session.to_persistence_payload()
    actual = LocalGameSession.from_persistence_payload(saved)
    assert actual.to_persistence_payload() == saved
    artifact = actual.replay_artifact(artifact_id="syllesske-second-death")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) > 0
    assert replay.final_event_log_hash == replay_event_log_hash(life)


def test_syllesske_advance_only_allows_the_assault_whip_at_nine_inches() -> None:
    from math import isclose

    from tests.factions.chaos_daemons.movement import move_formation
    from tests.support.section10_fixtures import accepted_pools
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_component_unit as placed,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.stealth import rules_unit_has_native_stealth

    # Syll'Esske and Be'lakor have 50 mm and 100 mm round bases respectively.
    life, units = formation_scene(
        config=_config(),
        origins={
            "syllesske": Pose.at(22, 57.5),
            "lord-of-change-1": Pose.at(37.2, 57.5),
            "belakor": Pose.at(22 - 10 - 75 / 25.4, 57.5),
        },
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    shooter = units["syllesske"].unit_instance_id
    (bearer,) = units["syllesske"].own_model_ids()
    target = units["belakor"].unit_instance_id

    def distance() -> float:
        assert life.state is not None
        (caster,) = placed(state=life.state, component_unit_instance_id=shooter)
        (enemy,) = placed(state=life.state, component_unit_instance_id=target)
        return caster.range_to(enemy)

    assert isclose(distance(), 10, rel_tol=0, abs_tol=1e-9)
    session = formation_session(life)
    assert begin(session).decision_type == "select_movement_unit"
    choose(session, shooter, result_id="move")
    advance = choose(session, "advance", result_id="advance")
    assert advance.decision_type == "submit_movement_proposal"
    moved = move_formation(session, advance, -1)
    assert moved.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, moved.message
    assert len(events(life, "advance_roll_resolved")) == 1
    assert isclose(distance(), 9, rel_tol=0, abs_tol=1e-9)
    assert begin(session).decision_type == "select_shooting_unit"
    kind = choose(session, shooter, result_id="shoot")
    assert [option.option_id for option in kind.options] == ["assault"]
    declaration = choose(session, "assault", result_id="select-assault")
    assert declaration.decision_type == "submit_shooting_declaration"
    (row,) = weapon_rows(declaration)
    assert row["model_instance_id"] == bearer
    assert row["weapon_profile_id"] == "000001649:scourging-whip:1"
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    assert rules_unit_has_native_stealth(
        rules_unit_view_by_id(state=state, unit_instance_id=target)
    )
    fired = submit(restored, [row], [target], "assault")
    assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
    (pool,) = accepted_pools(restored)
    assert pool["weapon_instance_id"] == row["weapon_instance_id"]
    assert pool["weapon_profile_id"] == row["weapon_profile_id"]
    assert pool["target_unit_instance_id"] == target
    assert pool["shooting_type"] == "assault"
    profile = payload_object(pool["weapon_profile"])
    assert profile["keywords"] == ["Assault"]
    assert payload_object(profile["skill"])["final"] == 3
    assert payload_object(profile["range_profile"])["distance_inches"] == 9
    hits = [
        payload_object(step["payload"])
        for event in events(restored.lifecycle, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "hit"
    ]
    assert len(hits) == 6
    assert [hit["target_number"] for hit in hits] == [4] * 6
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="advance-whip"))
        .run()
        .reproduced_exactly
    )


def test_syllesske_failed_first_death_roll_stays_spent() -> None:
    session, original, source_unit, _ = _lethal_volley()
    (casualty,) = original.model_placements
    victim = casualty.model_instance_id
    life = session.lifecycle
    state = life.state
    assert state is not None
    (pending,) = state.pending_return_on_death
    source = "40k-app:v1008:chaos-daemons:syllesske:000001649:delightful-agonies"
    assert pending.source_rule_id == source
    assert pending.source_clause_id == f"{source}:clause:001"
    assert pending.destroyed_model_instance_id == victim
    assert pending.owner_player_id == "player-a"
    assert pending.trigger_phase == "shooting"
    assert pending.resolution_timing == "phase_end"
    assert not pending.resolved
    spent = f"{source}/{source}:clause:001/{victim}/battle"
    assert state.return_on_death_consumed_keys == [spent]
    (death,) = events(life, "model_destroyed")
    assert payload_object(death.payload)["model_instance_id"] == victim
    assert payload_object(death.payload)["source_rules_unit_instance_id"] == source_unit
    (capture,) = events(life, "return_on_death_pending_created")
    assert payload_object(capture.payload)["model_destroyed_event_id"] == death.event_id
    choice = choose(session, "complete_shooting_phase", result_id="end-volley")
    assert state.current_battle_phase is BattlePhase.FIGHT
    assert choice.decision_type == "resolve_sequencing_order"
    (rolled,) = events(life, "return_on_death_roll_resolved")
    result = payload_object(rolled.payload)
    assert result["pending_id"] == pending.pending_id
    assert result["phase"] == "shooting"
    assert result["success_threshold"] == 2
    assert result["success"] is False
    roll = payload_object(result["roll_state"])
    natural = payload_object(roll["original_result"])
    assert natural["source"] == "rng"
    assert natural["values"] == [1]
    assert roll["current_values"] == [1]
    assert roll["rerolls"] == []
    assert roll["result_override"] is None
    (failed,) = events(life, "return_on_death_failed_roll")
    assert payload_object(failed.payload)["pending_id"] == pending.pending_id
    assert payload_object(failed.payload)["roll_state"] == roll
    assert not events(life, "return_on_death_set_back_up_requested")
    assert not events(life, "return_on_death_set_back_up_completed")
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for current in (state, restored.lifecycle.state):
        assert current is not None
        assert current.battlefield_state is not None
        assert current.battlefield_state.model_placement_or_none(victim) is None
        assert victim in current.battlefield_state.removed_model_ids
        assert current.return_on_death_consumed_keys == [spent]
        assert current.pending_return_on_death_by_id(pending.pending_id) == replace(
            pending, resolved=True
        )
    artifact = restored.replay_artifact(artifact_id="syllesske-failed-return")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) > 0
    assert replay.final_event_log_hash == replay_event_log_hash(restored.lifecycle)


def test_delightful_agonies_cannot_return_into_the_killers_engagement_range() -> None:
    from math import isclose

    from tests.psychic_modifier_helpers import submit_fixture_request
    from tests.support.section12_fixtures import decline_moves, melee_payload
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_component_unit as placed,
    )

    # The 50 mm and 100 mm round bases start 0.9 inches apart.
    life, units = formation_scene(
        config=replace(_config(), private_rng_seed="01" * 32),
        origins={
            "syllesske": Pose.at(22, 57.5),
            "lord-of-change-1": Pose.at(37.2, 57.5),
            "belakor": Pose.at(22 - 0.9 - 75 / 25.4, 57.5),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    target = units["syllesske"].unit_instance_id
    attacker = units["belakor"].unit_instance_id
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    original = state.battlefield_state.unit_placement_by_id(target)
    (casualty,) = original.model_placements
    (victim,) = placed(state=state, component_unit_instance_id=target)
    (enemy,) = placed(state=state, component_unit_instance_id=attacker)
    assert isclose(victim.range_to(enemy), 0.9, rel_tol=0, abs_tol=1e-9)
    session = formation_session(life)
    activation = decline_moves(session)
    assert activation.decision_type == "select_fight_activation"
    assert activation.actor_id == "player-b"
    request = choose(session, "fight:normal:" + attacker, result_id="select-belakor")
    assert request.decision_type == "select_fight_unit_grant"
    assert request.actor_id == "player-b"
    request = choose(session, "decline_fight_unit_grant", result_id="no-grant")
    assert request.decision_type == "submit_melee_declaration"
    (strike,) = [
        row
        for row in weapon_rows(request)
        if row["weapon_profile_id"] == "000001148:the-blade-of-shadows:strike"
    ]
    assert strike["engaged_target_unit_instance_ids"] == [target]
    payload = payload_object(melee_payload(request))
    rows = payload["declarations"]
    assert isinstance(rows, list)
    (row,) = rows
    attack = payload_object(row)
    assert attack["weapon_instance_id"] == strike["weapon_instance_id"]
    attack["weapon_profile_id"] = strike["weapon_profile_id"]
    result = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="strike", payload=payload
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    for _ in range(32):
        request = begin(session)
        if request.decision_type == "submit_return_on_death_placement":
            break
        assert state.current_battle_phase is BattlePhase.FIGHT, request.decision_type
        assert request.decision_type != "select_fight_activation", request.actor_id
        submit_fixture_request(session, request)
    else:
        raise AssertionError("Missing Fight phase return")
    assert request.actor_id == "player-a"
    (death,) = events(life, "model_destroyed")
    assert payload_object(death.payload)["source_rules_unit_instance_id"] == attacker
    assert payload_object(death.payload)["model_instance_id"] == casualty.model_instance_id
    (pending,) = state.pending_return_on_death
    assert (
        pending.source_rule_id
        == "40k-app:v1008:chaos-daemons:syllesske:000001649:delightful-agonies"
    )
    assert pending.engagement_range_restriction
    assert pending.destroyed_model_instance_id == casualty.model_instance_id
    (roll,) = events(life, "return_on_death_roll_resolved")
    assert payload_object(roll.payload)["success"] is True
    assert payload_object(roll.payload)["pending_id"] == pending.pending_id
    (still_present,) = placed(state=state, component_unit_instance_id=attacker)
    assert isclose(victim.range_to(still_present), 0.9, rel_tol=0, abs_tol=1e-9)
    saved = session.to_persistence_payload()
    resumed = LocalGameSession.from_persistence_payload(saved)
    assert begin(resumed) == request
    policy = state.ruleset_descriptor_for_runtime_policy().engagement_policy
    assert policy.horizontal_inches == 2.0
    # The original and a 1.0000005-inch gap are still engaged. The
    # 2.4-inch gap is clear, but unnecessarily far from the original pose.
    for name, x, z in (
        ("engaged", 22.0, 0),
        ("inside", 22.1000005, 0),
        ("floating", 22.0, 10),
        ("beyond-tolerance", 23.100002, 0),
        ("clear-but-farther", 23.2, 0),
        ("too-far", 23.5, 0),
    ):
        attempt = (
            original
            if name == "engaged"
            else replace(original, model_placements=(replace(casualty, pose=Pose.at(x, 57.5, z)),))
        )
        validate_returned_model_endpoints(
            state=state,
            ruleset_descriptor=state.ruleset_descriptor_for_runtime_policy(),
            placements=attempt.model_placements,
            placement_label="Return proposal",
        )
        rejected = resumed.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=name,
            payload=validate_json_value(
                {
                    "submission_kind": request.decision_type,
                    "attempted_placement": attempt.to_payload(),
                }
            ),
        )
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        assert (
            payload_object(rejected.payload)["invalid_reason"]
            == "malformed_or_invalid:GameLifecycleError"
        )
        assert resumed.to_persistence_payload() == saved
        assert begin(resumed) == request
    # Move directly away by the remaining 1.1 inches plus half the
    # closest-placement tolerance to clear the inclusive engagement boundary.
    clear = replace(original, model_placements=(replace(casualty, pose=Pose.at(23.1000005, 57.5)),))
    accepted = resumed.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="clear",
        payload=validate_json_value(
            {"submission_kind": request.decision_type, "attempted_placement": clear.to_payload()}
        ),
    )
    assert accepted.status_kind is not LifecycleStatusKind.INVALID, accepted.message
    after = resumed.lifecycle.state
    assert after is not None
    assert after.battlefield_state is not None
    assert after.battlefield_state.unit_placement_by_id(target) == clear
    (returned,) = placed(state=after, component_unit_instance_id=target)
    assert isclose(returned.range_to(still_present), 2.0000005, rel_tol=0, abs_tol=1e-9)
    assert after.pending_return_on_death_by_id(pending.pending_id).resolved
    artifact = resumed.replay_artifact(artifact_id="fight-return")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == replay_event_log_hash(resumed.lifecycle)
    prefix = artifact["initial_lifecycle"]["decisions"]["records"]
    assert len(prefix) == 4
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) == 9
    assert len(prefix) + replay.reproduced_decision_count == resumed.decision_record_count()
