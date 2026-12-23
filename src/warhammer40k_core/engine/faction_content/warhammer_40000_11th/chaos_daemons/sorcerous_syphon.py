"""December Blue Scribes' enemy Psychic Wound aura."""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WoundRollModifierBinding,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.weapon_abilities import is_psychic_weapon_profile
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


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=SHEET_SOURCE,
        wound_roll_modifier_bindings=(
            WoundRollModifierBinding(
                modifier_id=ABILITY,
                source_id=SOURCE,
                handler=_syphon,
                gathering_handler=_syphon,
            ),
        ),
    )
