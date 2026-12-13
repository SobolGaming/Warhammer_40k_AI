"""December card effects on a deliberately provisional Prince geometry fixture."""

from dataclasses import replace
from typing import cast

import pytest
from tests.factions.world_eaters.unit.vessels_enhancements_scenarios import (
    FOOT,
    build_prince_rows,
    build_v995_roster,
    build_vessels_package,
    scoped_vessels_roster,
    skip_vessels_request,
    vessels_session,
    vessels_state,
)
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.core.weapon_profiles import WeaponKeyword, WeaponProfile
from warhammer40k_core.engine.ability_catalog import (
    build_player_ability_index,
    catalog_ability_records_from_catalog,
)
from warhammer40k_core.engine.catalog_datasheet_rule_runtime import CatalogDatasheetRuleRuntime
from warhammer40k_core.engine.catalog_datasheet_rule_support import (
    clause_is_charge_end_weapon_ability_grant,
)
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    EffectExpirationBoundary,
    EffectExpirationKind,
    PersistingEffect,
)
from warhammer40k_core.engine.fights_first import CHARGE_FIGHTS_FIRST_EFFECT_KIND
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload, RuleParameter
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)


def test_charge_grant_rejects_wrong_duration_and_profile_selector() -> None:
    bindings = december.bindings_from_source_package(mfm_2026_12.faction_package())
    rule = RuleIR.from_payload(cast(RuleIRPayload, bindings.devastating_assault.rule_ir_payload))
    (clause,) = rule.clauses
    assert clause_is_charge_end_weapon_ability_grant(clause)
    assert clause.duration is not None
    assert not clause_is_charge_end_weapon_ability_grant(
        replace(
            clause,
            duration=replace(clause.duration, parameters=(RuleParameter("endpoint", "phase"),)),
        )
    )
    (effect,) = clause.effects
    for invalid in (("x", "x"), "bad-scalar"):
        malformed = replace(
            effect,
            parameters=(
                RuleParameter("weapon_profile_ids", invalid),
                RuleParameter("weapon_ability", "Devastating Wounds"),
            ),
        )
        assert not clause_is_charge_end_weapon_ability_grant(replace(clause, effects=(malformed,)))


def test_december_foot_prince_proximity_and_charge_grants() -> None:
    base = build_v995_roster()
    princes = build_prince_rows(base)
    package = build_vessels_package(base, princes)
    bindings = december.bindings_from_source_package(mfm_2026_12.faction_package())
    catalog = bindings.bind_catalog(package.army_catalog)
    sheet = catalog.datasheet_by_id(FOOT)
    assert bindings.lord_of_murder in sheet.abilities
    assert bindings.devastating_assault in sheet.abilities
    assert bindings.strategic_commander in sheet.abilities
    assert bindings.tactical_leader in sheet.abilities
    assert all(a.ability_id != f"{FOOT}:direct-the-slaughter" for a in sheet.abilities)
    with pytest.raises(december.WorldEatersDecemberBindingError, match="retained ability"):
        bindings.bind_catalog(catalog)
    prince = next(row for row in princes if row.selection.datasheet_id == FOOT)
    escort = next(row for row in base.units if row.selection.unit_selection_id == "eightbound-1")
    roster = scoped_vessels_roster(base, (prince, escort), warlord=prince)
    session = vessels_session(replace(package, army_catalog=catalog), (roster, roster))
    for _ in range(80):
        request = pending_request(session)
        if vessels_state(session).current_battle_phase is BattlePhase.MOVEMENT:
            break
        skip_vessels_request(session, request)
    else:
        pytest.fail("Opening movement not reached")
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    state = vessels_state(restored)
    runtime = CatalogDatasheetRuleRuntime(
        {
            army.player_id: build_player_ability_index(
                catalog_ability_records_from_catalog(catalog),
                army=army,
                catalog=catalog,
            )
            for army in state.army_definitions
        },
        tuple(state.army_definitions),
    )
    friendly, enemy = state.army_definitions
    source = next(unit for unit in friendly.units if unit.datasheet_id == FOOT)
    infantry = next(unit for unit in friendly.units if unit.datasheet_id != FOOT)
    shooter = next(unit for unit in enemy.units if unit.datasheet_id == FOOT)
    (restriction,) = runtime.shooting_target_restriction_bindings()
    target = ShootingTargetRestrictionContext(
        state=state,
        player_id=enemy.player_id,
        battle_round=state.battle_round,
        attacking_unit_instance_id=shooter.unit_instance_id,
        attacker_model_instance_id=shooter.own_models[0].model_instance_id,
        target_unit_instance_id=source.unit_instance_id,
    )
    assert restriction.handler(target) is None
    battlefield = state.battlefield_state
    assert battlefield is not None
    placement = battlefield.unit_placement_by_id(infantry.unit_instance_id)

    def escort_at(x: float) -> None:
        moved = replace(
            placement,
            model_placements=tuple(
                replace(model, pose=Pose.at(x + 2.1 * i, 57.0))
                for i, model in enumerate(placement.model_placements)
            ),
        )
        state.replace_battlefield_state(battlefield.with_unit_placement(moved))

    # 60mm and 40mm bases. Measure edge-to-edge, not between centres.
    escort_at(6 + 3 + 50 / 25.4 - 0.001)
    decision = restriction.handler(target)
    assert decision is not None
    assert decision.violation_code == "conditional_lone_operative_range"
    escort_at(6 + 3 + 50 / 25.4 + 0.001)
    assert restriction.handler(target) is None

    (grant,) = (
        b
        for b in runtime.weapon_profile_modifier_bindings()
        if source.unit_instance_id in b.modifier_id
        and b.source_id == bindings.devastating_assault.source_id
    )
    profiles = tuple(
        profile
        for item in catalog.wargear
        if item.wargear_id.startswith(f"{FOOT}:")
        for profile in item.weapon_profiles
    )
    assert len(profiles) == 3

    def modified(profile: WeaponProfile, attacker: str) -> WeaponProfile:
        return grant.handler(
            WeaponProfileModifierContext(
                state=state,
                source_phase=BattlePhase.FIGHT,
                attacking_unit_instance_id=source.unit_instance_id,
                attacker_model_instance_id=attacker,
                target_unit_instance_id=shooter.unit_instance_id,
                weapon_profile=profile,
            )
        )

    model_id = source.own_models[0].model_instance_id
    assert all(modified(profile, model_id) == profile for profile in profiles)
    charge = PersistingEffect(
        effect_id="test:charge",
        source_rule_id="core-rules:charge:fights-first",
        owner_player_id=friendly.player_id,
        target_unit_instance_ids=(source.unit_instance_id,),
        started_battle_round=state.battle_round,
        started_phase=BattlePhaseKind.CHARGE,
        expiration=EffectExpiration.end_turn(
            battle_round=state.battle_round, player_id=friendly.player_id
        ),
        effect_payload={"effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND},
    )
    state.record_persisting_effect(charge)
    for profile in profiles:
        updated = modified(profile, model_id)
        assert (WeaponKeyword.DEVASTATING_WOUNDS in updated.keywords) == (
            profile.profile_id
            in {f"{FOOT}:hellforged-weapons:strike", f"{FOOT}:hellforged-weapons:sweep"}
        )
        assert modified(profile, infantry.own_models[0].model_instance_id) == profile
    assert charge in state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            EffectExpirationKind.END_TURN, state.battle_round, player_id=friendly.player_id
        )
    )
    assert all(modified(profile, model_id) == profile for profile in profiles)
