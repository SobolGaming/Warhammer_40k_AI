"""December Blue Scribes' enemy Psychic Wound aura."""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.movement_end_area_damage import MovementEndAreaDamage
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WoundRollModifierBinding,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.turn_end_hooks import TurnEndHookBinding
from warhammer40k_core.engine.weapon_abilities import is_psychic_weapon_profile
from warhammer40k_core.rules.ability_damage_source import (
    AbilityDamageClassification,
    AbilityDamageSource,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008,
)

if TYPE_CHECKING:
    from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor

DATASHEET = "000001119"
MODEL_PROFILE = "000001119:the-blue-scribes"
SHEET_SOURCE = "40k-app:v1008:chaos-daemons:the-blue-scribes"
ABILITY = f"{DATASHEET}:sorcerous-syphon"
SOURCE = f"{SHEET_SOURCE}:{ABILITY}"
RANGE_INCHES = 12.0
BARRAGES_ABILITY = DATASHEET + ":sorcerous-barrages"
BARRAGES_SOURCE = SHEET_SOURCE + ":" + BARRAGES_ABILITY


@cache
def _descriptor() -> DatasheetAbilityDescriptor:
    catalog, _ = chaos_daemons_admission_v1008.expanded_catalog()
    (ability,) = (
        ability
        for ability in catalog.datasheet_by_id(DATASHEET).abilities
        if ability.ability_id == ABILITY and ability.source_id == SOURCE
    )
    return ability


def _syphon(context: WoundRollModifierContext | WoundGatheringContext) -> int:
    state = context.state
    if state.battlefield_state is None or not is_psychic_weapon_profile(context.weapon_profile):
        return 0
    attacker = rules_unit_view_by_id(
        state=state, unit_instance_id=context.attacking_unit_instance_id
    )
    placed = set(state.battlefield_state.placed_model_ids())
    for army in state.army_definitions:
        if army.player_id == attacker.owner_player_id:
            continue
        for unit in army.units:
            if unit.datasheet_id != DATASHEET or SHEET_SOURCE not in unit.datasheet_source_ids:
                continue
            if tuple(a for a in unit.datasheet_abilities if a.ability_id == ABILITY) != (
                _descriptor(),
            ):
                raise GameLifecycleError("December Sorcerous Syphon descriptor drift.")
            for emitter in unit.own_models:
                if (
                    emitter.is_alive
                    and emitter.model_profile_id == MODEL_PROFILE
                    and emitter.model_instance_id in placed
                    and rules_units_within(
                        state,
                        unit.unit_instance_id,
                        attacker.unit_instance_id,
                        RANGE_INCHES,
                        attacker_model_instance_id=emitter.model_instance_id,
                    )
                ):
                    # One named aura effect even if two physical copies overlap.
                    return -1
    return 0


def barrages_binding() -> TurnEndHookBinding:
    return _barrages().binding()


def barrages_continuation() -> MortalWoundFeelNoPainContinuationHookBinding:
    return _barrages().continuation()


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=SHEET_SOURCE,
        turn_end_hook_bindings=(barrages_binding(),),
        mortal_wound_feel_no_pain_hook_bindings=(barrages_continuation(),),
        wound_roll_modifier_bindings=(binding(),),
    )


def binding() -> WoundRollModifierBinding:
    return WoundRollModifierBinding(
        modifier_id=ABILITY,
        source_id=SOURCE,
        handler=_syphon,
        gathering_handler=_syphon,
    )


@cache
def _barrages() -> MovementEndAreaDamage:
    catalog, _ = chaos_daemons_admission_v1008.expanded_catalog()
    ability = BARRAGES_ABILITY
    source_id = BARRAGES_SOURCE
    (row,) = (
        a
        for a in catalog.datasheet_by_id(DATASHEET).abilities
        if a.ability_id == ability and a.source_id == source_id
    )
    if row.effect_description != (
        "At the end of your Movement phase, roll one D6 for each enemy unit "
        'within 6" of this model: '
        "on a 2-3, that unit suffers 1 mortal wound; on a 4-5, that unit suffers D3 mortal wounds; "
        "on a 6, that unit suffers D6 mortal wounds."
    ):
        raise GameLifecycleError("December Sorcerous Barrages descriptor drift.")
    # The v1008 capture omitted title tags. The owner's ruling (23 December 2026)
    # confirms Psychic for this ability and Aura for Syphon. Preserve the app text hash.
    source = AbilityDamageSource(
        source_id,
        "7aa98bd32d91b795deea737eb93caf0ac15bb8faa913c38066a43147f462b878",
        AbilityDamageClassification.PSYCHIC_ATTACK,
    )
    return MovementEndAreaDamage(
        DATASHEET, SHEET_SOURCE, MODEL_PROFILE, row, source, 6, (0, 1, 1, "D3", "D3", "D6")
    )
