"""Stock Tormentbringer and Hellflayer formation shared across destruction windows."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import enrapturess_config
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_hellflayers_v1008 as guards,
)


def attached_hellflayers_config(count: int) -> GameConfig:
    base = enrapturess_config(attached=False, solo=True, seed="01")
    catalog = base.army_catalog
    assert catalog is not None
    assert base.model_geometries is not None
    assert catalog.datasheet_by_id(guards.UNIT).datasheet_id == guards.UNIT
    ours, theirs = base.army_muster_requests
    request = replace(
        ours,
        unit_selections=(
            *ours.unit_selections,
            UnitMusterSelection(
                unit_selection_id="leader",
                datasheet_id=guards.LEADER,
                model_profile_selections=(ModelProfileSelection("000004100:tormentbringer", 1),),
            ),
            *(
                UnitMusterSelection(
                    unit_selection_id=key,
                    datasheet_id=guards.UNIT,
                    model_profile_selections=(ModelProfileSelection(guards.PHYSICAL, n),),
                )
                for key, n in (("guard", count), ("other", 1))
            ),
        ),
        attachment_declarations=(AttachmentDeclaration("leader", "guard"),),
        unit_points=(),
        points_source_package_id=None,
    )
    points = calculate_mfm_army_points(catalog=catalog, request=request).roster_unit_point_values()
    assert {item.unit_selection_id: item.points for item in points} == {
        "harp": 60,
        "leader": 135,
        "guard": 80 * count,
        "other": 80,
    }
    paid = replace(
        request, unit_points=points, points_source_package_id=ours.points_source_package_id
    )
    return replace(base, army_muster_requests=(paid, theirs))


def lash_config(*, guard_count: int = 1, second_target: bool = False) -> GameConfig:
    base = attached_hellflayers_config(guard_count)
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    assert theirs.warlord_selection is not None
    (leader, guard) = (
        u for u in ours.unit_selections if u.unit_selection_id in ("leader", "guard")
    )
    (enemy,) = (u for u in ours.unit_selections if u.unit_selection_id == "harp")
    paired = replace(
        ours,
        unit_selections=(leader, guard),
        warlord_selection=replace(
            ours.warlord_selection,
            unit_selection_id="leader",
            model_profile_id=leader.model_profile_selections[0].model_profile_id,
        ),
        unit_points=(),
        points_source_package_id=None,
    )
    targets = (enemy, replace(enemy, unit_selection_id="outside")) if second_target else (enemy,)
    opposition = replace(
        theirs,
        unit_selections=targets,
        warlord_selection=replace(
            theirs.warlord_selection,
            unit_selection_id="harp",
            model_profile_id=enemy.model_profile_selections[0].model_profile_id,
        ),
        unit_points=(),
        points_source_package_id=None,
    )
    return replace(
        base,
        army_muster_requests=tuple(
            replace(
                q,
                unit_points=calculate_mfm_army_points(
                    catalog=base.army_catalog, request=q
                ).roster_unit_point_values(),
                points_source_package_id=ours.points_source_package_id,
            )
            for q in (paired, opposition)
        ),
    )


def assert_lash_turn_end(game: LocalGameSession, group: str) -> None:
    import json

    import pytest

    from tests.factions.chaos_daemons.enrapturess import resume
    from tests.support.section11_fixtures import begin, choose
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError

    request = begin(game)
    assert request.decision_type == "resolve_sequencing_order"
    game = resume(game)
    state = game.lifecycle.state
    assert state is not None
    assert (state.active_player_id, state.battle_round) == ("player-a", 1)
    assert not state.advanced_unit_states
    assert not state.fell_back_unit_states
    (cleanup,) = state.end_turn_cleanup_states
    assert cleanup.completes_boundary
    (history,) = {
        r.boundary_checkpoint.advanced_unit_state_jsons
        for r in state.objective_control_record_authorities
    }
    (serialized,) = history
    assert json.loads(serialized)["unit_instance_id"] == group
    invalid = game.lifecycle.to_payload()
    invalid["state"]["advanced_unit_states"] = [json.loads(serialized)]
    with pytest.raises(GameLifecycleError, match="live movement survived turn cleanup"):
        GameLifecycle.from_payload(invalid)
    missing = game.lifecycle.to_payload()
    missing["state"]["end_turn_cleanup_states"] = []
    with pytest.raises(GameLifecycleError, match="retained unit history"):
        GameLifecycle.from_payload(missing)
    # Recompute both hashes to exercise movement authority with valid checksums.
    from warhammer40k_core.core.descriptor_hash import canonical_payload_sha256
    from warhammer40k_core.engine.event_log import canonical_json
    from warhammer40k_core.engine.objective_control_record_authority import (
        ObjectiveControlRecordAuthority,
    )
    from warhammer40k_core.engine.primary_mission_boundary_checkpoint_evidence import (
        PrimaryMissionBoundaryCheckpoint,
    )

    authority = state.objective_control_record_authorities[0]
    (record,) = (
        r
        for r in state.objective_control_records
        if r.record_id == authority.objective_control_record_id
    )
    tampered = authority.boundary_checkpoint.to_payload()
    del tampered["checkpoint_hash"], tampered["checkpoint_id"]
    row = json.loads(serialized)
    assert row["can_shoot"] is False
    row["can_shoot"] = True
    tampered["advanced_unit_state_jsons"] = [canonical_json(row)]
    digest = canonical_payload_sha256(tampered)
    tampered["checkpoint_hash"] = digest
    tampered["checkpoint_id"] = "primary-mission-boundary:" + digest
    forged = ObjectiveControlRecordAuthority.create(
        record=record,
        boundary_checkpoint=PrimaryMissionBoundaryCheckpoint.from_payload(tampered),
        retained_sticky_objective_control_states=authority.retained_sticky_objective_control_states,
    )
    changed = game.lifecycle.to_payload()
    changed["state"]["objective_control_record_authorities"][0] = forged.to_payload()
    with pytest.raises(GameLifecycleError, match="retained unit history"):
        GameLifecycle.from_payload(changed)
    # JSON numbers must not compare equal to booleans in the activation copy.
    from copy import deepcopy

    from tests.support.section02_consumers import payload_object

    wrong_roll = deepcopy(game.lifecycle.to_payload())
    (activation,) = (
        payload_object(event["payload"])
        for event in wrong_roll["decisions"]["event_log"]
        if event["event_type"] == "movement_activation_completed"
    )
    die = payload_object(activation["advance_roll"])
    roll_request = payload_object(die["request"])
    expression = payload_object(payload_object(roll_request["spec"])["expression"])
    assert expression["modifier"] == 0
    expression["modifier"] = False
    with pytest.raises(GameLifecycleError, match="accepted Advance roll drifted"):
        GameLifecycle.from_payload(wrong_roll)
    (primary,) = (
        o.option_id for o in request.options if o.option_id.startswith("next:primary-scoring:")
    )
    choose(game, primary, result_id="score-primary")
    assert (state.active_player_id, state.battle_round) != ("player-a", 1)
    assert not state.advanced_unit_states
    assert not state.fell_back_unit_states


def assert_lash_distances(
    state: GameState, *, group: str, target: str, engaged_model: str | None
) -> None:
    """Verify the actual bases and isolate engagement from weapon range."""
    from itertools import combinations

    from warhammer40k_core.engine.physical_engagement import geometry_models_are_physically_engaged
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit as placed,
    )

    chariots = placed(state=state, unit_instance_id=group)
    (enemy,) = placed(state=state, unit_instance_id=target)
    assert all(not a.base_overlaps(b) for a, b in combinations((*chariots, enemy), 2))
    assert all(0 < m.range_to(enemy) < 12 for m in chariots)
    engaged = {
        m.model_id
        for m in chariots
        if geometry_models_are_physically_engaged(
            first_models=(m,),
            second_models=(enemy,),
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
        )
    }
    assert engaged == (set() if engaged_model is None else {engaged_model})


def leave_one_wound(
    life: GameLifecycle, target: str, victim: str, *, initial: int, key: str
) -> None:
    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplicationProgress,
        continue_mortal_wound_application,
        model_by_id,
    )
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )

    state = life.state
    assert state is not None
    assert state.current_battle_phase is not None
    assert model_by_id(state=state, model_instance_id=victim).current_wounds == initial
    prior = continue_mortal_wound_application(
        state=state,
        decisions=life.decision_controller,
        request_id=key,
        progress=MortalWoundApplicationProgress.start(
            application_id=key,
            source_rule_id="fixture:prior-wounds",
            source_context={"source_kind": "fixture"},
            target_unit_instance_id=target,
            defender_player_id="player-a",
            mortal_wounds=initial - 1,
            spill_over=False,
            priority_model_ids=(victim,),
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id="player-b",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=state.current_battle_phase,
                source_step="fixture",
            ),
        ),
    )
    assert prior.request is None
    assert prior.application is not None
    assert model_by_id(state=state, model_instance_id=victim).current_wounds == 1
    assert not events(life, "model_destroyed")
