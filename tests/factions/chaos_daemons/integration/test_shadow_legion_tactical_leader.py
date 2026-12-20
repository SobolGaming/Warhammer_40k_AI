"""Ordinary Thralls on the December mission and terrain."""

from dataclasses import replace
from math import hypot

import pytest

from tests.epic_challenge_helpers import epic_proposal, submit_epic
from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import december_config
from tests.phase15c_fight_order_helpers import compact_test_unit_poses
from tests.support.section11_fixtures import choose
from tests.support.section12_fixtures import decline_moves
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.faction_content.bundle import COMMAND_POLICY
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as mfm


def _origin(*, guard_y: float | None = None) -> tuple[LocalGameSession, str]:
    config = december_config()
    alpha, beta = config.army_muster_requests
    own = player_army_list_from_json_bytes(mfm.roster_bytes("monster-mash"))
    other = player_army_list_from_json_bytes(mfm.roster_bytes("cavalcade-shadow-bloodthirster"))
    assert own.warlord_selection is not None
    profile = "000001130:great-unclean-one"
    g = PlayerArmyListUnit(
        declared_points=255,
        selection=UnitMusterSelection(
            unit_selection_id="guo",
            datasheet_id="000001130",
            model_profile_selections=(ModelProfileSelection(profile, 1),),
        ),
    )
    mash = replace(
        own,
        army_list_id="lord-epic-daemons",
        provenance=replace(own.provenance, source_format="test-variant-of-december-monster-mash"),
        detachment_selection=replace(alpha.detachment_selection, enhancement_ids=()),
        force_disposition_id=alpha.force_disposition_id,
        units=(g,),
        declared_total_points=255,
        warlord_selection=replace(
            own.warlord_selection,
            unit_selection_id="guo",
            model_profile_id=profile,
            source_id="player-army-list:lord-epic-daemons:warlord",
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    ally = PlayerArmyListUnit(
        declared_points=95,
        selection=UnitMusterSelection(
            unit_selection_id="lord",
            datasheet_id="csm-v1008:chaos-lord",
            model_profile_selections=(ModelProfileSelection("csm-v1008:chaos-lord:chaos-lord", 1),),
        ),
    )
    if guard_y is not None:
        guards = "csm-v1008:traitor-guardsmen-squad"
        ally = PlayerArmyListUnit(
            declared_points=65,
            selection=UnitMusterSelection(
                unit_selection_id="guards",
                datasheet_id=guards,
                model_profile_selections=(
                    ModelProfileSelection(guards + ":traitor-guardsmen", 9),
                    ModelProfileSelection(guards + ":traitor-sergeant", 1),
                ),
            ),
        )
    (belakor,) = tuple(u for u in other.units if u.selection.unit_selection_id == "belakor")
    leg = replace(
        other,
        army_list_id="lord-epic-legion",
        provenance=replace(other.provenance, source_format="test-variant-of-december-cavalcade"),
        detachment_selection=replace(beta.detachment_selection, enhancement_ids=()),
        units=(belakor, ally),
        declared_total_points=390 + ally.declared_points,
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    reqs = tuple(
        army_muster_request_from_player_army_list(
            catalog=config.army_catalog, army_list=row, army_id=aid, player_id=p
        )
        for row, aid, p in ((mash, "army-alpha", "player-a"), (leg, "army-beta", "player-b"))
    )
    config = replace(config, army_muster_requests=reqs)
    assert config.mission_setup is not None
    assert len(config.mission_setup.terrain_features) == 30
    positions = {"guo": (20.0, 57.0), "lord": (23.85, 57.0), "belakor": (32.085, 57.0)}
    if guard_y is not None:
        del positions["lord"]
        positions["guards"] = (5.5, guard_y)
    placements: dict[str, tuple[Pose, ...]] = {}

    for row in (*mash.units, *leg.units):
        pos = positions[row.selection.unit_selection_id]
        base = (
            config.army_catalog.datasheet_by_id(row.selection.datasheet_id)
            .model_profiles[0]
            .base_size
        )
        assert base.diameter_mm is not None
        radius = base.diameter_mm / 50.8
        count = 10 if row.selection.unit_selection_id == "guards" else 1
        poses = compact_test_unit_poses(origin=Pose.at(*pos), model_count=count)
        placements[row.selection.unit_selection_id] = poses
        for pose in poses:
            x, y = pose.position.x, pose.position.y
            assert radius < min(x, y, 44 - x, 60 - y)
            for f in config.mission_setup.terrain_features:
                dx = abs(x - f.footprint_center_x_inches) - f.footprint_width_inches / 2
                dy = abs(y - f.footprint_center_y_inches) - f.footprint_depth_inches / 2
                assert hypot(max(0, dx), max(0, dy)) > radius
    from warhammer40k_core.engine.phase import BattlePhase

    life, units = formation_model_scene(
        battle_phase=BattlePhase.SHOOTING if guard_y is not None else BattlePhase.FIGHT,
        config=config,
        poses=placements,
        turn_player_id="player-a" if guard_y is not None else "player-b",
    )
    state = life.state
    assert state is not None
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    if guard_y is not None:
        return formation_session(life), units["guards"].own_models[0].model_instance_id
    geo = {
        k: placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=u.unit_instance_id
        )[0]
        for k, u in units.items()
    }
    assert 0 < geo["lord"].range_to(geo["guo"]) < 1 < geo["belakor"].range_to(geo["guo"])
    assert state.command_point_total("player-b") == 0
    return formation_session(life), units["lord"].own_models[0].model_instance_id


def test_shadow_legion_tactical_leader_epic_challenge() -> None:
    s, model = _origin()
    assert s.decision_record_count() == FORMATION_DECISIONS
    r = decline_moves(s)
    assert r.actor_id == "player-b"
    assert r.decision_type == "select_fight_activation"
    choose(s, "fight:normal:army-beta:lord", result_id="choose-ordinary-lord")
    r = decline_moves(s)
    assert r.actor_id == "player-b"
    assert r.decision_type == "select_fight_unit_grant"
    assert "Make a Dark Pact" in {option.label for option in r.options}
    choose(s, "decline_fight_unit_grant", result_id="lord-declines-pact")
    r = decline_moves(s)
    assert r.actor_id == "player-b"
    assert r.decision_type == "submit_stratagem_target_proposal"
    payload = s.to_persistence_payload()
    s = LocalGameSession.from_persistence_payload(payload)
    assert s.to_persistence_payload() == payload
    opt = epic_proposal(r, model_id=model)
    assert opt.stratagem_id == "epic-challenge"
    submit_epic(s, r, opt)
    state = s.lifecycle.state
    assert state is not None
    (use,) = state.stratagem_use_records
    assert use.effects_resolved
    assert use.stratagem_id == "epic-challenge"
    assert use.player_id == "player-b"
    assert use.targeted_unit_instance_ids == ("army-beta:lord",)
    assert use.command_point_cost == state.command_point_total("player-b") == 0
    assert use.command_point_modifier_ids == (COMMAND_POLICY.tactical_source_rule_id + ":player-b",)
    saved = s.to_persistence_payload()
    cold = LocalGameSession.from_persistence_payload(saved)
    assert cold.to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(cold.replay_artifact(artifact_id="legion-epic")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == s.decision_record_count() - FORMATION_DECISIONS == 6


@pytest.mark.parametrize(("guard_y", "in_range"), [(50.7, True), (56.0, False)])
def test_guard_armour_depends_on_real_objective_and_attack_kind(
    guard_y: float, in_range: bool
) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.objective_geometry import measure_rules_unit_to_objective
    from warhammer40k_core.engine.objective_geometry_sources import mission_objective_geometries
    from warhammer40k_core.engine.phase import BattlePhase
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.runtime_modifiers import SaveOptionModifierContext
    from warhammer40k_core.engine.saves import SaveKind, save_options_for_model

    s, mid = _origin(guard_y=guard_y)
    data = s.to_persistence_payload()
    cold = LocalGameSession.from_persistence_payload(data)
    assert cold.to_persistence_payload() == data
    state = cold.lifecycle.state
    assert state is not None
    scenario = battlefield_scenario_for_state(state=state)
    target = "army-beta:guards"
    ru = rules_unit_view_by_id(state=state, unit_instance_id=target)
    on = {
        m.model_instance_id
        for objective in mission_objective_geometries(state)
        for m in measure_rules_unit_to_objective(
            scenario=scenario, rules_unit=ru, objective=objective
        )
        if m.within_control_range
    }
    assert bool(on) is in_range
    a = rules_unit_view_by_id(state=state, unit_instance_id="army-alpha:guo").own_models[0]
    registry = runtime_content_bundle(cold.lifecycle).runtime_modifier_registry
    catalog = cold.lifecycle.config.army_catalog
    profiles = {
        profile.profile_id: profile
        for item in catalog.wargear
        if item.wargear_id in a.wargear_ids
        for profile in item.weapon_profiles
    }
    source = "40k-app:v1008:chaos-space-marines:traitor-guardsmen-squad"
    for weapon, ranged in (("putrid-vomit:standard", True), ("bilesword:strike", False)):
        profile = profiles["000001130:" + weapon]
        options = save_options_for_model(model=ru.model_by_id(mid), armor_penetration=-2)
        context = SaveOptionModifierContext(
            state=state,
            target_unit_instance_id=target,
            save_options=options,
            source_phase=BattlePhase.SHOOTING if ranged else BattlePhase.FIGHT,
            attacking_unit_instance_id="army-alpha:guo",
            attacker_model_instance_id=a.model_instance_id,
            allocated_model_instance_id=mid,
            weapon_profile=profile,
        )
        updated = registry.modified_save_options(context)
        assert updated
        assert any(opt.save_kind == SaveKind.ARMOUR for opt in options)
        for raw, current in zip(options, updated, strict=True):
            if in_range and ranged and raw.save_kind == SaveKind.ARMOUR:
                assert current.characteristic_target_number == raw.characteristic_target_number - 1
                assert current.armor_penetration == raw.armor_penetration
                assert current.roll_modifiers == raw.roll_modifiers
                assert current.source_rule_ids.count(source) == 1
            else:
                assert current == raw


@pytest.mark.parametrize(("guard_y", "required"), [(50.7, 4), (56.0, 5)])
def test_guardsman_allocated_armour(guard_y: float, required: int) -> None:
    """Resolve a defender model choice and save, independently of shooting LOS."""
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.damage_allocation import (
        AttackAllocation,
        DamageAllocationModelDecision,
        allocation_context_for_unit,
        allocation_groups_for_context,
        build_damage_allocation_model_request,
    )
    from warhammer40k_core.engine.decision import DiceRollManager
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.runtime_modifiers import SaveOptionModifierContext
    from warhammer40k_core.engine.saves import (
        SaveKind,
        resolve_saving_throw,
        save_options_for_model,
        saving_throw_roll_spec,
    )

    session, _ = _origin(guard_y=guard_y)
    life = session.lifecycle
    state = life.state
    assert state is not None
    target = "army-beta:guards"
    guards = rules_unit_view_by_id(state=state, unit_instance_id=target)
    shooter = rules_unit_view_by_id(state=state, unit_instance_id="army-alpha:guo").own_models[0]
    (profile,) = (
        w
        for item in life.config.army_catalog.wargear
        if item.wargear_id in shooter.wargear_ids
        for w in item.weapon_profiles
        if w.profile_id == "000001130:putrid-vomit:standard"
    )
    ctx = allocation_context_for_unit(state=state, target_unit_instance_id=target)
    assert len(ctx.legal_model_ids()) == 10
    with pytest.raises(GameLifecycleError, match="must be legal"):
        AttackAllocation.from_context(
            ctx, allocated_model_id=shooter.model_instance_id, forced=False
        )
    groups = allocation_groups_for_context(state=state, allocation_context=ctx)
    group = max(groups, key=lambda g: len(g.model_ids))
    ids = tuple(i for i in group.model_ids if i in ctx.legal_model_ids())
    decisions = DecisionController()
    request = build_damage_allocation_model_request(
        request_id="twisted-defence:allocate",
        defender_player_id=guards.owner_player_id,
        allocation_context=ctx,
        allocation_group=group,
        legal_model_ids=ids,
        save_die=None,
        attack_context={
            "weapon_profile_id": profile.profile_id,
            "attacker_model_instance_id": shooter.model_instance_id,
        },
    )
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        result_id="twisted-defence:selected", request=request, selected_option_id=ids[-1]
    )
    decisions.submit_result(result)
    selected = DamageAllocationModelDecision.from_result(request=request, result=result)
    assert selected.player_id == "player-b"
    allocation = AttackAllocation.from_context(
        ctx, allocated_model_id=selected.selected_model_id, forced=False
    )
    mid = allocation.allocated_model_id
    model = guards.model_by_id(mid)
    options = save_options_for_model(model=model, armor_penetration=-2)
    registry = runtime_content_bundle(life).runtime_modifier_registry
    updated = registry.modified_save_options(
        SaveOptionModifierContext(
            state=state,
            target_unit_instance_id=target,
            save_options=options,
            source_phase=BattlePhase.SHOOTING,
            attacking_unit_instance_id="army-alpha:guo",
            attacker_model_instance_id=shooter.model_instance_id,
            allocated_model_instance_id=mid,
            weapon_profile=profile,
        )
    )
    (armour,) = (v for v in updated if v.save_kind == SaveKind.ARMOUR)
    assert armour.characteristic_target_number == required
    assert armour.armor_penetration == -2
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    rolled = manager.roll(
        saving_throw_roll_spec(
            save_kind=SaveKind.ARMOUR,
            player_id=selected.player_id,
            allocated_model_id=mid,
            attack_context_id=request.request_id,
        )
    )
    resolved = resolve_saving_throw(roll_state=rolled, options=updated)
    assert resolved.target_number == required
    assert resolved.successful is (rolled.current_total - 2 >= required)
    followup = allocation_context_for_unit(
        state=state, target_unit_instance_id=target, already_allocated_model_ids=(mid,)
    )
    assert followup.legal_model_ids() == (mid,)
    assert (
        DecisionController.from_payload(decisions.to_payload()).to_payload()
        == decisions.to_payload()
    )
