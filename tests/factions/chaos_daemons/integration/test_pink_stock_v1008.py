"""Strict December Pink Horrors stock admission and reserve choice."""

from copy import deepcopy
from dataclasses import replace
from math import isclose

import pytest

from tests.factions.chaos_daemons.december_game import december_config, exact_restore
from tests.shared.category_migration.horror_split_materialization import (
    _authenticated_materialization_evidence,
    _unit_by_id,
    authenticated_catalog_materialized_model_payloads_by_unit_id,
    resolve_horror_completion,
)
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.catalog_model_materialization_runtime import (
    CATALOG_UNIT_DATASHEET_REPLACED_EVENT,
)
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)

SHEET = "000002584"
PROFILE = "000002584:pink-horror"
FLAMES = "000002584:coruscating-pink-flames"
CLAWS = "000002584:pink-claws"
ICON = SHEET + ":daemonic-icon"
INSTRUMENT = SHEET + ":instrument-of-chaos"


def test_reviewed_pink_stock() -> None:
    audit = sources.source_audit("december-v1008-daemons-pink-horrors-2026-12-16")
    (page,) = audit.observations
    assert page.capture_sha256 == "00ff646e79b2170d43c73d04b57c27ab4b84ec4b28e4bfa7e570b52ebf156ebe"
    config = december_config()
    catalog = config.army_catalog
    assert catalog is not None
    assert config.model_geometries is not None
    sheet = catalog.datasheet_by_id(SHEET)
    assert sheet.source_ids == ("40k-app:v1008:chaos-daemons:pink-horrors",)
    assert DatasheetDefinition.from_payload(sheet.to_payload()) == sheet
    (entry,) = sheet.composition
    assert (entry.model_profile_id, entry.min_models, entry.max_models) == (PROFILE, 10, 10)
    assert [o.default_wargear_ids for o in sheet.wargear_options] == [(), (), (FLAMES,), (CLAWS,)]
    assert [o.option_id for o in sheet.wargear_options] == [
        SHEET + ":daemonic-icon:option-2",
        SHEET + ":instrument-of-chaos:option-1",
        PROFILE + ":default:coruscating-pink-flames",
        PROFILE + ":default:pink-claws",
    ]
    gear = {w.wargear_id: w for w in catalog.wargear}
    for option, item, other in zip(
        sheet.wargear_options[:2], (ICON, INSTRUMENT), (INSTRUMENT, ICON), strict=True
    ):
        assert option.model_profile_id == PROFILE
        assert option.allowed_wargear_ids == (item,)
        assert (option.min_selections, option.max_selections) == (0, 1)
        (condition,) = option.conditions
        assert condition.wargear_ids == (other,)
        assert gear[item].source_ids == sheet.source_ids
        (ability,) = (a for a in sheet.abilities if a.source_wargear_id == item)
        assert ability.source_id == sheet.source_ids[0] + ":" + item
    for item in (FLAMES, CLAWS):
        (weapon,) = gear[item].weapon_profiles
        assert weapon.profile_id == item + ":standard"
    (shape,) = (g for g in config.model_geometries if g.model_profile_id == PROFILE)
    assert shape.model_geometry_id == PROFILE + ":geometry"
    assert ModelGeometryCatalogRecord.from_payload(shape.to_payload()) == shape
    (base,) = shape.footprint.parts
    expected_radius = 16 / 25.4
    expected_height = 38 / 25.4
    assert base.radius_x_inches == base.radius_y_inches
    assert isclose(base.radius_y_inches, expected_radius, rel_tol=0, abs_tol=expected_radius * 1e-6)
    assert isclose(
        shape.height.height_inches, expected_height, rel_tol=0, abs_tol=expected_height * 1e-6
    )
    assert shape.evidence[1].reviewer_status.value == "provisional_estimate"


def _pink_config(config: GameConfig, points: int) -> GameConfig:
    assert config.army_catalog is not None
    original = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    (leader,) = (u for u in original.units if u.selection.unit_selection_id == "belakor")
    pink = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id="pink",
            datasheet_id=SHEET,
            model_profile_selections=(ModelProfileSelection(PROFILE, 10),),
        ),
        declared_points=points,
    )
    army = replace(
        original, units=(leader, pink), declared_total_points=leader.declared_points + points
    )
    request = army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=army, army_id="mash", player_id="player-a"
    )
    return replace(config, army_muster_requests=(request, config.army_muster_requests[1]))


def test_pink_stock_rejects_wrong_price() -> None:
    with pytest.raises(PlayerArmyListError, match="declared unit points"):
        _pink_config(december_config(), 149)


def test_pink_stock_strict_reserves_restore_and_replay() -> None:
    session = LocalGameSession()
    session.start(_pink_config(december_config(), 150))
    for index in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"mission-{index}")
    pending = begin(session)
    assert pending.actor_id == "player-a"
    assert pending.decision_type == "select_reserve_declaration"
    option = "declare_deep_strike:mash:pink"
    assert option in {o.option_id for o in pending.options}
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert begin(restored) == pending
    choose(restored, option, result_id="pink-reserves")
    state = restored.lifecycle.state
    assert state is not None
    assert set(state.unarrived_reserve_model_ids()) == {
        f"mash:pink:{PROFILE}:{index:03d}" for index in range(1, 11)
    }
    exact_restore(restored.lifecycle)
    artifact = restored.replay_artifact(artifact_id="pink-stock")
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly

    # A reserve declaration cannot authorize a datasheet handoff.
    changed = deepcopy(restored.lifecycle.to_payload())
    log = changed["decisions"]["event_log"]
    orphan = deepcopy(log[-1])
    orphan["event_type"] = CATALOG_UNIT_DATASHEET_REPLACED_EVENT
    orphan["event_id"] = f"event-{len(log) + 1:06d}"
    orphan["payload"] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "attack_sequence_id": None,
        "source_phase": "shooting",
        "action_phase": "shooting",
        "parent_battle_phase": "shooting",
        "source_step": "attack_sequence_completed",
        "source_event_id": log[-1]["event_id"],
        "catalog_record_id": "unissued",
        "clause_id": "unissued",
        "source_rule_id": "unissued",
        "unit_instance_id": "mash:pink",
        "previous_datasheet_id": SHEET,
        "replacement_datasheet_id": "000002583",
        "retained_model_instance_ids": [*sorted(state.unarrived_reserve_model_ids())],
        "pruned_model_instance_ids": [],
        "starting_strength_preserved": True,
    }
    log.append(orphan)
    with pytest.raises(GameLifecycleError, match="active replacement source"):
        GameLifecycle.from_payload(changed)


@pytest.mark.parametrize(
    ("seed", "casualties", "attached"), [("01", 2, False), ("02", 4, False), ("02", 2, True)]
)
def test_stock_pink_split_after_casualty(seed: str, casualties: int, attached: bool) -> None:

    from tests.factions.chaos_daemons.december_formation import (
        formation_model_scene,
        formation_session,
    )
    from tests.factions.chaos_daemons.december_game import events
    from tests.factions.chaos_daemons.enrapturess import enrapturess_config
    from tests.factions.chaos_daemons.horror_leaders import CASTER, PINK, horror_roster
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import submit
    from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.geometry.pose import Pose

    # Preserve the paid ten-model selection in a compact legal roster against Be'lakor.
    if attached:
        base = horror_roster(CASTER, PINK, attached=True, seed=seed)
        own, enemy = base.army_muster_requests
        leader_key, guard_key = "leader", "guard"
        caster, guard = own.unit_selections
        outfitted = replace(
            guard,
            wargear_selections=(
                WargearSelection(ICON + ":option-2", PROFILE, (ICON,)),
                WargearSelection(INSTRUMENT + ":option-1", PROFILE, (INSTRUMENT,)),
            ),
        )
        own = replace(own, unit_selections=(caster, outfitted))
    else:
        base = enrapturess_config(attached=False, solo=True, seed=seed)
        pink_request = _pink_config(base, 150).army_muster_requests[0]
        own, enemy = base.army_muster_requests
        assert own.points_source_package_id == pink_request.points_source_package_id
        assert pink_request.unit_selections[-1].unit_selection_id == "pink"
        assert pink_request.unit_points[-1].unit_selection_id == "pink"
        own = replace(
            own,
            unit_selections=(*own.unit_selections, pink_request.unit_selections[-1]),
            unit_points=(*own.unit_points, pink_request.unit_points[-1]),
        )
        leader_key, guard_key = "harp", "pink"
    life, units = formation_model_scene(
        config=replace(base, army_muster_requests=(own, enemy)),
        poses={
            leader_key: (Pose.at(26.9, 55.7) if attached else Pose.at(18, 55),),
            guard_key: tuple(Pose.at(29 + i * 1.4, y) for y in (55, 56.4) for i in range(5)),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    session = formation_session(life)
    pink = units[guard_key]
    assert life.state is not None
    bearers = {
        model.model_instance_id
        for model in pink.own_models
        if {ICON, INSTRUMENT}.intersection(model.wargear_ids)
    }
    assert len(bearers) == (2 if attached else 0)
    target = rules_unit_view_by_id(state=life.state, unit_instance_id=pink.unit_instance_id)
    assert target.is_attached_rules_unit is attached
    belakor = units["belakor"]
    assert len(pink.own_models) == 10
    assert begin(session).decision_type == "select_shooting_unit"

    choose(session, belakor.unit_instance_id, result_id="attacker")
    choose(session, "decline_shooting_unit_grant", result_id="decline")
    declaration = choose(session, "normal", result_id="normal")
    (shade,) = [
        r
        for r in weapon_rows(declaration)
        if r["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    ]
    status = submit(session, [shade], [target.unit_instance_id], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    for i in range(12):
        request = begin(session)
        if request.decision_type not in (
            "select_damage_allocation_model",
            "select_mortal_wound_model",
        ):
            break
        assert request.actor_id == "player-a"
        eligible = bearers if attached else set(pink.own_model_ids())
        victim = next(o.option_id for o in request.options if o.option_id in eligible)
        choose(session, victim, result_id=f"allocate-{i}")
    else:
        pytest.fail("Incomplete attack")
    (completed,) = events(life, "attack_sequence_completed")
    assert life.state is not None
    assert life.state.battlefield_state is not None
    dead = set(life.state.battlefield_state.removed_model_ids).intersection(pink.own_model_ids())
    rolls = [
        payload_object(e.payload)
        for e in events(life, "catalog_model_materialization_roll_resolved")
        if payload_object(e.payload)["attack_sequence_completed_event_id"] == completed.event_id
    ]
    assert len(dead) == casualties
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="pink-split"))
        .run()
        .reproduced_exactly
    )
    assert rolls
    assert rolls[0]["clause_id"] == "000002584-split-pink-into-blue"
    assert rolls[0]["destroyed_model_instance_id"] in dead
    assert rolls[0]["success_threshold"] == 4
    from warhammer40k_core.engine.battlefield_state import (
        BattlefieldPlacementKind,
        ModelPlacement,
        UnitPlacement,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind

    created: set[str] = set()
    if seed == "01":
        assert request.decision_type == "select_charging_unit"
        assert len(rolls) == 2
        assert all(r["successful"] is False for r in rolls)
        assert not events(life, "catalog_models_materialized")
        assert not events(life, "catalog_unit_datasheet_replaced")
        return
    assert [payload_object(r["roll"])["current_total"] for r in rolls] == (
        [1, 5] if attached else [3, 6]
    )
    assert request.decision_type == "submit_catalog_model_materialization_placement"
    assert life.config.model_geometries is not None
    profile = "000002584:blue-horror-brimstone-horror"
    (shape,) = (g for g in life.config.model_geometries if g.model_profile_id == profile)
    assert isclose(shape.footprint.parts[0].radius_x_inches * 2 * 25.4, 25)
    for j in range(casualties):
        q = begin(session)
        if q.decision_type != "submit_catalog_model_materialization_placement":
            break
        assert q.actor_id == "player-a"
        payload = payload_object(q.payload)
        assert payload["materialization_descriptor_id"] == "horror-materialization:blue-horror"
        roll_event = events(life, "catalog_model_materialization_roll_resolved")[-1]
        assert payload["roll_event_id"] == roll_event.event_id
        ids = tuple(
            f"{pink.unit_instance_id}:materialized:{roll_event.event_id}:{i:02d}" for i in (1, 2)
        )
        assert payload["model_instance_ids"] == list(ids)
        spots = tuple(
            ModelPlacement(
                army_id=own.army_id,
                player_id=q.actor_id,
                unit_instance_id=pink.unit_instance_id,
                model_instance_id=mid,
                pose=Pose.at(31.2 + 2.4 * j + 1.2 * k, 53.5),
            )
            for k, mid in enumerate(ids)
        )
        proposal = PlacementProposalPayload(
            proposal_request_id=q.request_id,
            proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
            unit_instance_id=pink.unit_instance_id,
            placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
            attempted_placement=UnitPlacement(
                army_id=own.army_id,
                player_id=q.actor_id,
                unit_instance_id=pink.unit_instance_id,
                model_placements=spots,
            ),
        )
        result = session.submit_parameterized_payload(
            request_id=q.request_id,
            result_id=f"blue-{j}",
            payload=validate_json_value(proposal.to_payload()),
        )
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
        created.update(ids)
    assert created
    assert begin(session).decision_type != "submit_catalog_model_materialization_placement"
    final_rolls = [
        payload_object(e.payload)
        for e in events(life, "catalog_model_materialization_roll_resolved")
    ]
    assert len(final_rolls) == casualties
    assert {str(r["destroyed_model_instance_id"]) for r in final_rolls} == dead
    assert len(created) == 2 * sum(r["successful"] is True for r in final_rolls)
    assert not events(life, "catalog_unit_datasheet_replaced")
    assert life.state
    view = rules_unit_view_by_id(state=life.state, unit_instance_id=pink.unit_instance_id)
    assert view.is_attached_rules_unit is attached
    if attached:
        assert dead == bearers
        assert all({ICON, INSTRUMENT}.isdisjoint(m.wargear_ids) for m in view.alive_models())
        (leader,) = units[leader_key].own_model_ids()
        assert {m.model_instance_id for m in view.alive_models()} == (
            (set(pink.own_model_ids()) - dead) | created | {leader}
        )
    assert {
        m.model_instance_id for m in view.alive_models() if m.model_profile_id == profile
    } == created
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="pink-after"))
        .run()
        .reproduced_exactly
    )


def test_pre_muster_catalog_history_rejected() -> None:
    from typing import cast

    from warhammer40k_core.adapters.setup_smoke import canonical_setup_prebattle_smoke_config
    from warhammer40k_core.engine.unit_factory import UnitInstancePayload

    life = GameLifecycle()
    life.start(canonical_setup_prebattle_smoke_config())
    saved = life.to_payload()
    assert not saved["state"]["army_definitions"]
    assert GameLifecycle.from_payload(deepcopy(saved)).to_payload() == saved
    malformed = deepcopy(saved)
    malformed["state"]["catalog_unit_predecessors"] = [cast(UnitInstancePayload, {})]
    with pytest.raises(GameLifecycleError, match="Invalid catalog predecessor template"):
        GameLifecycle.from_payload(malformed)
    saved["state"]["catalog_materialized_model_ids"] = ["invented"]
    with pytest.raises(GameLifecycleError, match="requires mustered armies"):
        GameLifecycle.from_payload(saved)


def test_final_pink_handoff() -> None:
    _pink_volleys(prior_scoring=False)


def test_pink_split_preserves_prior_scoring_checkpoint() -> None:
    _pink_volleys(prior_scoring=True)


def _pink_volleys(*, prior_scoring: bool) -> None:

    from tests.factions.chaos_daemons.december_formation import (
        formation_model_scene,
    )
    from tests.factions.chaos_daemons.december_game import events
    from tests.factions.chaos_daemons.enrapturess import psychic_melee_config
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import submit
    from warhammer40k_core.engine.battle_shock import battle_shock_leadership_target_for_rules_unit
    from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
    from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
    from warhammer40k_core.engine.shooting_selection_range import target_in_range_model_ids
    from warhammer40k_core.geometry.pose import Pose

    # Preserve the paid ten-model selection in a compact legal roster against Be'lakor.
    base = psychic_melee_config(friendly=False)
    pink_request = _pink_config(base, 150).army_muster_requests[0]
    own, enemy = base.army_muster_requests
    assert own.points_source_package_id == pink_request.points_source_package_id
    assert pink_request.unit_selections[-1].unit_selection_id == "pink"
    assert pink_request.unit_points[-1].unit_selection_id == "pink"
    own = replace(
        own,
        unit_selections=(*own.unit_selections, pink_request.unit_selections[-1]),
        unit_points=(*own.unit_points, pink_request.unit_points[-1]),
    )
    life, units = formation_model_scene(
        config=replace(base, army_muster_requests=(own, enemy)),
        poses={
            "caster": (Pose.at(18, 55),),
            "harp": (Pose.at(39, 58.5),),
            "pink": tuple(Pose.at(29 + i * 1.4, y) for y in (55, 56.4) for i in range(5)),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.FIGHT if prior_scoring else BattlePhase.SHOOTING,
        turn_player_id="player-a" if prior_scoring else "player-b",
    )

    from tests.factions.chaos_daemons.enrapturess import assert_replay
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from warhammer40k_core.engine.battlefield_state import (
        BattlefieldPlacementKind,
        ModelPlacement,
        UnitPlacement,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    created: list[str] = []
    assert life.state is not None
    field = life.state.battlefield_state
    assert field is not None
    target = units["pink"]
    uid = target.unit_instance_id

    from warhammer40k_core.engine.primary_mission_boundary_checkpoint import (
        capture_primary_mission_boundary_checkpoint,
    )
    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        primary_mission_model_placements_from_checkpoint,
    )
    from warhammer40k_core.engine.primary_position_membership import (
        build_primary_rules_unit_membership_from_model_placements,
    )
    from warhammer40k_core.engine.primary_scoring_commit_checkpoint import (
        PRIMARY_SCORING_COMMIT_BOUNDARY_KIND,
    )

    early = capture_primary_mission_boundary_checkpoint(
        state=life.state,
        boundary_kind=PRIMARY_SCORING_COMMIT_BOUNDARY_KIND,
        player_id="player-a" if prior_scoring else "player-b",
        runtime_modifier_registry=runtime_content_bundle(life).runtime_modifier_registry,
    )
    original = primary_mission_model_placements_from_checkpoint(state=life.state, checkpoint=early)
    original_membership = build_primary_rules_unit_membership_from_model_placements(
        state=life.state,
        rules_unit_instance_id=uid,
        owner_player_id="player-a",
        component_unit_instance_ids=(uid,),
        model_placements=original,
    )
    early_index = len(life.decision_controller.event_log.records)
    inquiry = None
    if not prior_scoring:
        # Read-only service query for the uninvolved caster. No trigger, roll or result.
        from warhammer40k_core.engine.battle_shock import BattleShockTestReason
        from warhammer40k_core.engine.battle_shock_test_service import (
            BattleShockTestRuntime,
            materialize_battle_shock_test_request,
        )

        before_query = life.to_payload()
        assert not life.state.battle_shocked_unit_ids
        inquiry = materialize_battle_shock_test_request(
            runtime=BattleShockTestRuntime.from_runtime_content_bundle(
                runtime_content_bundle(life)
            ),
            state=life.state,
            decisions=life.decision_controller,
            request_id="pink-profile-query",
            target_unit_instance_id=units["caster"].unit_instance_id,
            reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
            active_player_id="player-b",
            phase=BattlePhase.SHOOTING,
            phase_start_battle_shocked_unit_ids=(),
        )
        assert life.to_payload() == before_query
        destroy_models_with_recorded_mortal_wounds(
            state=life.state,
            decisions=life.decision_controller,
            unit_instance_id=uid,
            model_instance_ids=tuple(
                mid for i, mid in enumerate(target.own_model_ids()) if i not in (3, 4, 8, 9)
            ),
            application_id="prior-attrition",
            destroying_player_id="player-b",
        )
    life = exact_restore(life)
    session = session_from_casualty_checkpoint(life)

    if prior_scoring:
        # A's Fight turn end commits scoring evidence before B's actual Command and Movement.
        from warhammer40k_core.engine.primary_scoring_commit_checkpoint import (
            primary_scoring_commit_checkpoint_from_events,
        )
        from warhammer40k_core.engine.stratagems import stratagem_decline_payload

        for ix in range(14):
            q = begin(session)
            rid = f"cmd-{ix}"
            if q.decision_type == "select_shooting_unit":
                assert q.actor_id == "player-b"
                break
            if q.decision_type == "submit_stratagem_target_proposal":
                decline = session.submit_parameterized_payload(
                    request_id=q.request_id, result_id=rid, payload=stratagem_decline_payload()
                )
                assert decline.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            else:
                opt = {
                    "select_movement_unit": q.options[0].option_id,
                    "select_movement_action": "remain_stationary",
                    "use_stratagem": "decline_stratagem_window",
                }[q.decision_type]
                choose(session, opt, result_id=rid)
        else:
            pytest.fail("Shooting expected after genuine Command")
        assert life.state is not None
        (evidence,) = [
            r
            for r in life.state.primary_scoring_state_evidence_records
            if r.phase == "fight" and r.scoring_player_id == "player-a"
        ]
        (oc,) = [
            row
            for row in life.state.objective_control_record_authorities
            if row.boundary_checkpoint.phase == "command"
        ]
        assert oc.boundary_checkpoint.active_player_id == "player-b"
        commit_i, commit = primary_scoring_commit_checkpoint_from_events(
            event_records=life.decision_controller.event_log.records,
            objective_control_record_id=evidence.objective_control_record_id,
            scoring_boundary_kind=evidence.scoring_boundary_kind.value,
            scoring_player_id="player-a",
        )
        assert commit.phase == "fight"
        assert commit.boundary_kind == "primary_scoring_commit"
        assert commit.battle_round == 1
        assert {
            r.model_instance_id for r in commit.model_states if r.component_unit_instance_id == uid
        } == set(target.own_model_ids())
        prior = primary_mission_model_placements_from_checkpoint(
            state=life.state, checkpoint=commit
        )
        assert prior == original
        early, early_index = commit, commit_i
        exact_restore(life)

    for shooter, profile in (
        ("harp", "000001589:heartstring-lyre:1"),
        ("belakor", "000001148:betraying-shades:witchfire"),
    ):
        request = begin(session)
        assert request.decision_type == "select_shooting_unit"
        request = choose(session, units[shooter].unit_instance_id, result_id=shooter)
        if request.decision_type == "select_shooting_unit_grant":
            choose(session, "decline_shooting_unit_grant", result_id="decline-" + shooter)
        declaration = choose(session, "normal", result_id="normal-" + shooter)
        (row,) = (w for w in weapon_rows(declaration) if w["weapon_profile_id"] == profile)
        status = submit(session, [row], [uid], "normal", result_id="shoot-" + shooter)
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        for i in range(44 if prior_scoring else 8):
            q = begin(session)

            if prior_scoring and q.decision_type == "use_stratagem":
                choose(session, "decline_stratagem_window", result_id=f"{shooter}-skip-{i}")
            elif q.decision_type == "resolve_sequencing_order":
                assert shooter == "belakor"
                assert q.actor_id == "player-a"
                assert not events(life, "catalog_unit_datasheet_replaced")
                (split,) = (
                    o.option_id
                    for o in q.options
                    if o.option_id.endswith(f":000002584-split-pink-into-blue:{uid}")
                )
                assert len(q.options) == 2
                assert any(
                    o.option_id.endswith(f":000002584:horrors-datasheet-handoff:{uid}")
                    for o in q.options
                )
                exact_restore(life)
                choose(session, split, result_id=f"order-{shooter}-{i}")
            elif q.decision_type in {"select_damage_allocation_model", "select_mortal_wound_model"}:
                assert q.actor_id == "player-a"
                opt = min(
                    (o.option_id for o in q.options),
                    key=lambda mid: (mid not in target.own_model_ids(), mid),
                )
                choose(session, opt, result_id=f"{shooter}-wound-{i}")
            elif q.decision_type == "submit_catalog_model_materialization_placement":
                assert q.actor_id == "player-a"
                data = payload_object(q.payload)
                assert data["source_unit_instance_id"] == uid

                assert (
                    data["source_rule_id"]
                    == "40k-app:v1008:chaos-daemons:pink-horrors:000002584:split"
                )
                assert data["materialization_descriptor_id"] == "horror-materialization:blue-horror"
                assert data["clause_id"] == "000002584-split-pink-into-blue"
                ids = data["model_instance_ids"]
                assert isinstance(ids, list)
                assert ids == [
                    f"{uid}:materialized:{data['roll_event_id']}:{j:02d}" for j in (1, 2)
                ]
                slot = field.model_placement_by_id(target.own_model_ids()[3])
                spots: list[ModelPlacement] = []
                for mid in ids:
                    assert isinstance(mid, str)
                    spots.append(
                        replace(
                            slot,
                            model_instance_id=mid,
                            pose=Pose.at(
                                34.4 - 1.1 * (len(created) % 4), 53.7 - 1.1 * (len(created) // 4)
                            ),
                        )
                    )
                    created.append(mid)
                proposal = PlacementProposalPayload(
                    proposal_request_id=q.request_id,
                    proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
                    unit_instance_id=uid,
                    placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
                    attempted_placement=UnitPlacement(
                        army_id=slot.army_id,
                        player_id=slot.player_id,
                        unit_instance_id=uid,
                        model_placements=tuple(spots),
                    ),
                )
                result = session.submit_parameterized_payload(
                    request_id=q.request_id,
                    result_id=f"{shooter}-split-{i}",
                    payload=validate_json_value(proposal.to_payload()),
                )
                assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
            else:
                break
        assert life.state is not None
        live = rules_unit_view_by_id(state=life.state, unit_instance_id=uid).alive_models()
        rolls = [
            payload_object(e.payload)
            for e in events(life, "catalog_model_materialization_roll_resolved")
        ]
        assert all(
            r["success_threshold"] == 4 and r["clause_id"] == "000002584-split-pink-into-blue"
            for r in rolls
        )
        assert len(created) == 2 * sum(r["successful"] is True for r in rolls)
        from warhammer40k_core.engine.secondary_scoring_state_evidence_authority import (
            secondary_boundary_starting_strength,
        )

        assert life.state is not None
        checkpoint_now = capture_primary_mission_boundary_checkpoint(
            state=life.state,
            boundary_kind="objective_control",
            player_id="player-b",
            runtime_modifier_registry=runtime_content_bundle(life).runtime_modifier_registry,
        )
        strengths = secondary_boundary_starting_strength(
            boundary_state=life.state, checkpoint=checkpoint_now
        )
        (starting,) = [r for r in strengths if r.unit_instance_id == uid]
        assert starting.starting_model_count == 10
        assert {m.model_instance_id for m in live} <= {
            row.model_instance_id for row in checkpoint_now.model_states
        }

        if prior_scoring:
            if shooter == "harp":
                # The corrected mandatory reroll offer enters the roll history even
                # on decline. All four saves succeed before Be'lakor shoots.
                assert begin(session).decision_type == "select_shooting_unit"
                assert any(
                    payload_object(event.payload)["result_id"] == "harp-skip-0"
                    for event in events(life, "stratagem_window_declined")
                )
                saves = [
                    payload_object(event.payload)
                    for event in events(life, "dice_rolled")
                    if payload_object(payload_object(event.payload)["spec"])["roll_type"]
                    == "attack_sequence.save.invulnerable"
                ]
                assert [save["total"] for save in saves] == [4, 5, 5, 4]
                assert not rolls
                assert not created
                assert {m.model_instance_id for m in live} == set(target.own_model_ids())
                assert not events(life, "catalog_models_materialized")
                exact_restore(life)
                continue
            assert shooter == "belakor"
            assert [payload_object(r["roll"])["current_total"] for r in rolls] == [4, 3, 4, 6]
            assert len(created) == 6
            assert len(live) == 12
            assert set(created) <= {m.model_instance_id for m in live}
            assert not events(life, "catalog_unit_datasheet_replaced")
            births = events(life, "catalog_models_materialized")
            records = life.decision_controller.event_log.records
            assert len(births) == 3
            assert all(records.index(birth) > early_index for birth in births)
            for pair, event in enumerate(births):
                assert (
                    payload_object(event.payload)["model_instance_ids"]
                    == created[2 * pair : 2 * pair + 2]
                )
            birth = births[0]
            from warhammer40k_core.engine.objective_control_replacement_history import (
                boundary_roster,
            )

            assert life.state is not None
            (command,) = [
                r
                for r in life.state.objective_control_record_authorities
                if r.boundary_checkpoint.phase == "command"
            ]
            (record,) = [
                r
                for r in life.state.objective_control_records
                if r.record_id == command.objective_control_record_id
            ]
            with pytest.raises(GameLifecycleError, match="catalog event cutoff drifted"):
                boundary_roster(
                    state=life.state,
                    record=record,
                    checkpoint=command.boundary_checkpoint,
                    event_records=records,
                    boundary_index=records.index(birth) + 1,
                )
            prior_restore = exact_restore(life)
            assert prior_restore.state is not None
            from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
            from warhammer40k_core.engine.secondary_scoring_state_evidence_authority import (
                secondary_scoring_boundary_state,
            )

            # The earlier Fight control checkpoint carries both fixed-card witnesses.
            restored_state = prior_restore.state
            (fight,) = [
                row
                for row in restored_state.objective_control_records
                if row.phase == "fight"
                and row.active_player_id == "player-a"
                and row.timing is ObjectiveControlTiming.TURN_END
            ]
            authority, historical = secondary_scoring_boundary_state(
                state=restored_state, record=fight
            )
            frozen = authority.boundary_checkpoint
            assert frozen.has_secondary_scoring_authority_witnesses
            from warhammer40k_core.engine.primary_mission_boundary_checkpoint import (
                starting_strength_records_from_checkpoint,
            )

            strength = starting_strength_records_from_checkpoint(frozen)
            assert len(strength) == 4
            assert strength == tuple(
                sorted(historical.starting_strength_records, key=lambda item: item.unit_instance_id)
            )
            earlier = rules_unit_view_by_id(state=historical, unit_instance_id=uid)
            assert (
                tuple(m.model_instance_id for m in earlier.alive_models()) == target.own_model_ids()
            )
            assert set(created) <= set(restored_state.catalog_materialized_model_ids)
            assert (
                primary_mission_model_placements_from_checkpoint(
                    state=prior_restore.state,
                    checkpoint=early,
                    subsequent_events=records[early_index:],
                )
                == original
            )
            # Forge a matching source in every prior OC witness as well as the registry.
            from warhammer40k_core.core.descriptor_hash import canonical_payload_sha256
            from warhammer40k_core.engine.event_log import canonical_json
            from warhammer40k_core.engine.objective_control_record_authority import (
                ObjectiveControlRecordAuthority,
            )

            tampered = prior_restore.to_payload()
            (entry,) = [
                r
                for r in tampered["state"]["starting_strength_records"]
                if r["unit_instance_id"] == uid
            ]
            original_json = canonical_json(entry)
            entry["source_id"] = "audit:wrong-source"
            by_id = {r.record_id: r for r in restored_state.objective_control_records}
            for witness_index, witness in enumerate(
                restored_state.objective_control_record_authorities
            ):
                oc_snapshot = witness.boundary_checkpoint
                strength_rows = oc_snapshot.starting_strength_record_jsons
                assert strength_rows.count(original_json) == 1
                content = oc_snapshot.to_payload()
                del content["checkpoint_id"], content["checkpoint_hash"]
                content["starting_strength_record_jsons"] = [
                    canonical_json(entry) if line == original_json else line
                    for line in strength_rows
                ]
                digest = canonical_payload_sha256(content)
                content["checkpoint_id"] = f"primary-mission-boundary:{digest}"
                content["checkpoint_hash"] = digest
                tampered["state"]["objective_control_record_authorities"][witness_index] = (
                    ObjectiveControlRecordAuthority.create(
                        record=by_id[witness.objective_control_record_id],
                        boundary_checkpoint=oc_snapshot.from_payload(content),
                        retained_sticky_objective_control_states=witness.retained_sticky_objective_control_states,
                    ).to_payload()
                )
            with pytest.raises(GameLifecycleError, match="Starting Strength muster identity drift"):
                GameLifecycle.from_payload(tampered)
            assert_replay(session)
            return
        if shooter == "harp":
            assert [payload_object(r["roll"])["current_total"] for r in rolls] == [5, 6]
            assert not events(life, "catalog_unit_datasheet_replaced")
            assert len(live) == 6
            assert all(m.datasheet_id == SHEET for m in live)
            assert {m.model_instance_id for m in live if m.model_profile_id == PROFILE} == set(
                target.own_model_ids()[8:]
            )
            assert {
                m.model_instance_id
                for m in live
                if m.model_profile_id == "000002584:blue-horror-brimstone-horror"
            } == set(created)
        else:
            assert len(rolls) == 4
            assert {str(r["destroyed_model_instance_id"]) for r in rolls} == {
                target.own_model_ids()[i] for i in (3, 4, 8, 9)
            }
            (handoff,) = events(life, "catalog_unit_datasheet_replaced")
            data = payload_object(handoff.payload)
            assert data["source_event_id"] == events(life, "attack_sequence_completed")[-1].event_id
            assert data["unit_instance_id"] == uid
            assert data["previous_datasheet_id"] == SHEET
            assert data["replacement_datasheet_id"] == "000002583"
            assert data["pruned_model_instance_ids"] == list(target.own_model_ids())
            assert data["retained_model_instance_ids"] == created
            assert {m.model_instance_id for m in live} == set(created)
            for m in live:
                assert (m.datasheet_id, m.model_profile_id) == (
                    "000002583",
                    "000002583:blue-horrors",
                )
                assert "horror-materialization:blue-horror" in m.source_ids
                assert set(m.wargear_ids) == {
                    "000002583:blue-claws",
                    "000002583:coruscating-blue-flames",
                }
        # The same physical Blue Horror is within six inches in both volleys.
        # Only the change to the Blue datasheet enables Sullen Malevolence.
        for current in (life, exact_restore(life)):
            state = current.state
            assert state is not None
            enemy_id = units["belakor"].unit_instance_id
            assert created[0] in target_in_range_model_ids(
                attacker_models=present_geometry_models_for_rules_unit(
                    state=state, unit_instance_id=enemy_id
                ),
                target_models=present_geometry_models_for_rules_unit(
                    state=state, unit_instance_id=uid
                ),
                range_inches=6,
            )
            bundle = runtime_content_bundle(current)
            view = rules_unit_view_by_id(state=state, unit_instance_id=enemy_id)
            ids_in_view = tuple(m.model_instance_id for m in view.alive_models())
            index = bundle.ability_indexes_by_player_id[view.owner_player_id]
            base_ld = battle_shock_leadership_target_for_rules_unit(
                view, current_model_ids=ids_in_view, ability_index=index, state=None
            )
            actual_ld = battle_shock_leadership_target_for_rules_unit(
                view,
                current_model_ids=ids_in_view,
                ability_index=index,
                state=state,
                runtime_modifier_registry=bundle.runtime_modifier_registry,
            )
            assert actual_ld == base_ld + (0 if shooter == "harp" else 1)
    assert_replay(session)
    assert inquiry is not None
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        historical_battle_shock_authority_context,
    )
    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        physical_model_authority_before_event,
    )

    assert life.state is not None
    restored = exact_restore(life)
    assert restored.state is not None
    assert life.state.catalog_predecessors == restored.state.catalog_predecessors
    assert len(life.state.catalog_predecessors) == 10
    for viewer in restored.state.player_ids:
        public = restored.state.to_public_payload(viewer_player_id=viewer)
        assert "catalog_unit_predecessors" not in public
        assert "catalog_materialized_model_ids" not in public
    forged = deepcopy(restored.to_payload())
    assert "catalog_unit_predecessors" in forged["state"]
    old = forged["state"]["catalog_unit_predecessors"][0]["own_models"]
    original_model = next(row for row in old if row["model_instance_id"] in target.own_model_ids())
    original_model["starting_wounds"] = 2
    with pytest.raises(GameLifecycleError, match="contradicts authenticated materialization"):
        GameLifecycle.from_payload(forged)
    duplicate = deepcopy(restored.to_payload())
    assert "catalog_materialized_model_ids" in duplicate["state"]
    birth_ids = duplicate["state"]["catalog_materialized_model_ids"]
    birth_ids.append(birth_ids[0])
    with pytest.raises(GameLifecycleError, match="Malformed catalog materialized"):
        GameLifecycle.from_payload(duplicate)
    records = restored.decision_controller.event_log.records
    born = records.index(events(restored, "catalog_models_materialized")[0])
    replaced_at = records.index(events(restored, "catalog_unit_datasheet_replaced")[0])
    for at in (born, born + 1, replaced_at, replaced_at + 1):
        rows = physical_model_authority_before_event(
            state=restored.state,
            event_records=records,
            decision_records=restored.decision_controller.records,
            event_index=at,
        )
        authority_ids = {r.model_instance_id for r in rows}
        assert (created[0] in authority_ids) == (at > born)
        assert authority_ids.intersection(target.own_model_ids()) == (
            set(target.own_model_ids()) if at <= replaced_at else set()
        )
        context = historical_battle_shock_authority_context(
            state=restored.state,
            event_records=records,
            decision_records=restored.decision_controller.records,
            boundary_event_index=at,
            request=inquiry,
            active_player_id="player-b",
            phase=BattlePhase.SHOOTING,
            phase_start_battle_shocked_unit_ids=(),
            historical_effect_sources=runtime_content_bundle(restored),
        )
        roster_unit, army = context.unit_and_army(uid)
        assert army.player_id == "player-a"
        assert context.physical_models == rows
        assert context.starting_strength(uid).starting_model_count == 10
        pink = set(target.own_model_ids())
        retained = set(created)
        wounds = {r.model_instance_id: r.wounds_remaining for r in rows}
        assert set(roster_unit.own_model_ids()) == (pink | retained).intersection(wounds)
        assert context.later_destroyed_model_ids.intersection(pink) == {
            mid for mid in pink.intersection(wounds) if wounds[mid] > 0
        }
        for member in roster_unit.own_models:
            mid = member.model_instance_id
            assert member.wounds_remaining == wounds[mid]
            assert member.datasheet_id == (SHEET if at <= replaced_at else "000002583")
            if mid in retained:
                assert member.model_profile_id == (
                    "000002584:blue-horror-brimstone-horror"
                    if at <= replaced_at
                    else "000002583:blue-horrors"
                )
        assert not context.later_destroyed_model_ids.intersection(retained)
    # Agreement between two copies cannot establish event-time membership.
    for inject_future in (True, False):
        checkpoint = deepcopy(restored.to_payload())
        snapshot = checkpoint["state"]["primary_rules_unit_turn_start_snapshots"][0]
        (component,) = (
            c
            for membership in snapshot["rules_unit_memberships"]
            for c in membership["component_memberships"]
            if c["unit_instance_id"] == uid
        )
        before_ids = component["evaluated_model_instance_ids"]
        assert set(before_ids) == set(target.own_model_ids())
        if inject_future:
            before_ids.append(created[0])
            before_ids.sort()
        else:
            witnessed = {
                mid
                for witness in component["objective_marker_witnesses"]
                for mid in witness["model_instance_ids"]
            }
            before_ids.remove(next(mid for mid in before_ids if mid not in witnessed))
        first = next(
            event
            for event in checkpoint["decisions"]["event_log"]
            if event["event_type"] == "primary_turn_start_evidence_recorded"
        )
        raw = payload_object(first["payload"])
        raw["primary_rules_unit_turn_start_snapshot"] = validate_json_value(snapshot)
        first["payload"] = raw
        with pytest.raises(GameLifecycleError, match="replacement turn-start membership drift"):
            GameLifecycle.from_payload(checkpoint)

    with pytest.raises(GameLifecycleError, match="model authority inventory drifted"):
        primary_mission_model_placements_from_checkpoint(state=restored.state, checkpoint=early)
    prior = primary_mission_model_placements_from_checkpoint(
        state=restored.state, checkpoint=early, subsequent_events=records[early_index:]
    )
    assert prior == original
    assert (
        build_primary_rules_unit_membership_from_model_placements(
            state=restored.state,
            rules_unit_instance_id=uid,
            owner_player_id="player-a",
            component_unit_instance_ids=(uid,),
            model_placements=prior,
        )
        == original_membership
    )


def test_handoff_requires_exact_prior_model_and_casualty_evidence() -> None:
    scenario, _, decisions = _authenticated_materialization_evidence(destruction_kind="attack")
    assert resolve_horror_completion(scenario.runtime, scenario.context) is None
    events = scenario.decisions.event_log.records
    (handoff,) = (e for e in events if e.event_type == CATALOG_UNIT_DATASHEET_REPLACED_EVENT)
    assert isinstance(handoff.payload, dict)

    def verify(records: tuple[EventRecord, ...]) -> None:
        authenticated_catalog_materialized_model_payloads_by_unit_id(
            game_id=scenario.state.game_id,
            catalog=scenario.package.army_catalog,
            expected_armies=(scenario.source_army, scenario.enemy_army),
            event_records=records,
            decision_records=decisions,
        )

    from warhammer40k_core.engine.catalog_materialization_integrity import (
        authenticated_catalog_history,
    )

    history = authenticated_catalog_history(
        game_id=scenario.state.game_id,
        catalog=scenario.package.army_catalog,
        expected_armies=(scenario.source_army, scenario.enemy_army),
        event_records=events,
        decision_records=decisions,
    )
    (reconstructed,) = history.handoffs
    assert reconstructed == _unit_by_id(scenario.state, scenario.bodyguard.unit_instance_id)
    assert reconstructed.datasheet_id == "000002583"
    assert len(reconstructed.own_models) == 2
    verify(events)
    changes: dict[str, JsonValue] = {
        "action_phase": "fight",
        "pruned_model_instance_ids": [],
        "retained_model_instance_ids": [],
        "starting_strength_preserved": 1,
        "previous_datasheet_id": "foreign",
        "source_event_id": events[0].event_id,
        "attack_sequence_id": "foreign",
        "source_step": "foreign",
        "parent_battle_phase": "fight",
        "battle_round": True,
    }
    for field, value in changes.items():
        changed = replace(handoff, payload={**handoff.payload, field: value})
        with pytest.raises(GameLifecycleError, match="replacement"):
            verify(tuple(changed if e == handoff else e for e in events))
    changed = replace(
        handoff,
        payload={**handoff.payload, "parent_battle_phase": "fight", "source_phase": "fight"},
    )
    with pytest.raises(GameLifecycleError, match="replacement casualty timing"):
        verify(tuple(changed if e == handoff else e for e in events))
    with pytest.raises(GameLifecycleError, match="replacement"):
        verify((*events, replace(handoff, event_id="event-reused")))


@pytest.mark.parametrize("contact", [True, False], ids=["leader-engaged", "clear"])
def test_pink_pistol_through_attached_leader(contact: bool) -> None:
    from tests.factions.chaos_daemons.december_formation import (
        formation_model_scene,
        formation_session,
    )
    from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
    from tests.factions.chaos_daemons.horror_leaders import CASTER, horror_roster
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import accepted_pools, submit
    from tests.support.section11_fixtures import events
    from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit as placed,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.geometry.pose import Pose

    (page,) = sources.source_audit("december-v1008-daemons-pink-horrors-2026-12-16").observations
    assert page.capture_sha256 == "00ff646e79b2170d43c73d04b57c27ab4b84ec4b28e4bfa7e570b52ebf156ebe"
    assert (
        'Coruscating pink flames (Coruscating Pink Flames)\nPSYCHIC\nPISTOL\n18"\n2\n3+\n4\n-1\n1\n'
        in page.operative_text
    )
    (caster,) = (
        o
        for o in sources.source_audit(sources.BOUNDED_ID).observations
        if o.source_id.endswith(":changecaster")
    )
    assert (
        caster.capture_sha256 == "b8f51a615f7a697844bfa44065d8caaf001d1a958fc4f5ca25222fba88f6d62c"
    )
    assert (
        "While this model is leading a unit, ranged weapons equipped by models "
        "in that unit have the [SUSTAINED HITS 1] ability." in caster.operative_text
    )
    cfg = horror_roster(CASTER, SHEET, attached=True)
    assert cfg.army_catalog is not None
    (gear,) = (g for g in cfg.army_catalog.wargear if g.wargear_id == FLAMES)
    (printed,) = gear.weapon_profiles
    assert {k.value for k in printed.keywords} == {"Pistol", "Psychic"}
    life, units = formation_model_scene(
        config=cfg,
        poses={
            "leader": (Pose.at(26.9, 55.7),),
            "guard": tuple(Pose.at(29 + i * 1.4, y) for y in (55, 56.4) for i in range(5)),
            "belakor": (Pose.at(22.9 if contact else 20.5, 55.7),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    group = rules_unit_view_by_id(state=state, unit_instance_id=units["guard"].unit_instance_id)
    assert group.is_attached_rules_unit
    uid = group.unit_instance_id
    enemy = units["belakor"].unit_instance_id
    (leader,) = units["leader"].own_model_ids()
    guards = units["guard"].own_model_ids()
    (target,) = placed(state=state, unit_instance_id=enemy)
    distances = {m.model_id: m.range_to(target) for m in placed(state=state, unit_instance_id=uid)}
    assert set(distances) == set(guards) | {leader}
    assert {
        mid
        for mid, d in distances.items()
        if d <= cfg.ruleset_descriptor.engagement_policy.horizontal_inches
    } == ({leader} if contact else set())
    s = formation_session(life)
    assert begin(s).decision_type == "select_shooting_unit"
    modes = choose(s, uid, result_id="formation")
    kind = "close_quarters" if contact else "normal"
    assert [o.option_id for o in modes.options] == [kind]
    rows = weapon_rows(choose(s, kind, result_id="mode"))
    flames = [w for w in rows if w["weapon_profile_id"] == FLAMES + ":standard"]
    assert len(flames) == 10
    assert {str(r["model_instance_id"]) for r in flames} == set(guards)
    other = [r for r in rows if r not in flames]
    assert {str(r["model_instance_id"]) for r in other} == (set() if contact else {leader})
    assert {str(r["weapon_profile_id"]) for r in other} == (
        set() if contact else {CASTER + ":arcane-fireball:1", CASTER + ":arcane-fireball:2"}
    )
    (row,) = [w for w in flames if w["model_instance_id"] == guards[0]]
    s = resume(s)
    before = s.to_persistence_payload()
    invalid = submit(
        s, [row], [enemy], "normal" if contact else "close_quarters", result_id="wrong-mode"
    )
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert before == s.to_persistence_payload()
    result = submit(s, [row], [enemy], kind, result_id="pink")
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    (pool,) = accepted_pools(s)
    assert pool["attacker_model_instance_id"] == guards[0]
    assert pool["target_unit_instance_id"] == enemy
    assert pool["shooting_type"] == kind
    assert pool["attacks"] == 2
    keywords = payload_object(pool["weapon_profile"])["keywords"]
    assert isinstance(keywords, list)
    assert {str(k) for k in keywords} == {"Pistol", "Psychic", "Sustained Hits"}
    for i in range(6):
        if events(s, "attack_sequence_completed"):
            break
        q = begin(s)
        assert q.decision_type == "select_psychic_attack_modifier_ignores", q.decision_type
        choose(s, "keep-all-modifiers", result_id=f"retain-{i}")
    assert len(events(s, "attack_sequence_completed")) == 1
    hits = [
        payload_object(e["payload"])
        for e in events(s, "attack_sequence_step")
        if e["step"] == "hit"
    ]
    assert len(hits) == 2
    assert all(h["is_psychic_attack"] for h in hits)
    assert all(h["weapon_profile_id"] == FLAMES + ":standard" for h in hits)
    assert_replay(resume(s))
