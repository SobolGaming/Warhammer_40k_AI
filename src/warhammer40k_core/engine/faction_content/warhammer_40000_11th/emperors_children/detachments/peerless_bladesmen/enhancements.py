"""Peerless Bladesmen bearer-scoped options."""

from dataclasses import replace

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.weapon_profiles import RangeProfileKind
from warhammer40k_core.engine.additional_model_fight import AdditionalModelFight
from warhammer40k_core.engine.enhancement_weapon_characteristic import (
    enhancement_weapon_characteristic_binding,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.fight_start_bearer import FightStartBearerGrant
from warhammer40k_core.engine.stratagem_catalog import (
    eleventh_edition_core_stratagem_catalog_records,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierBinding
from warhammer40k_core.engine.stratagem_phase_use_exceptions import BearerStratagemDiscount
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    ec_additional_v1008 as source,
)

CONTRIBUTION_ID = "40k-app-v1008:emperors-children:peerless-bladesmen:distortion"


def runtime_contribution() -> RuntimeContentContribution:
    discount = BearerStratagemDiscount(
        detachment_id=source.PEERLESS,
        enhancement_id="faultless-opportunist",
        source_id=source.FAULTLESS_OPPORTUNIST_SOURCE_ID,
        stratagem_id="heroic-intervention",
    )
    (intervention,) = (
        row
        for row in eleventh_edition_core_stratagem_catalog_records()
        if row.definition.stratagem_id == discount.stratagem_id
    )
    definition = intervention.definition
    return RuntimeContentContribution(
        stratagem_cost_modifier_bindings=(
            StratagemCostModifierBinding(
                modifier_id=discount.source_id,
                source_id=discount.source_id,
                handler=discount.cost,
            ),
        ),
        stratagem_records=(
            replace(
                intervention,
                definition=replace(
                    definition,
                    effect_payload=discount.with_phase_exception(definition.effect_payload),
                ),
            ),
        ),
        contribution_id=CONTRIBUTION_ID,
        fight_phase_end_hook_bindings=(
            AdditionalModelFight(
                source.RISE_SOURCE_ID, source.PEERLESS, source.RISE, "Rise to the Challenge", 3
            ).binding(),
        ),
        fight_phase_start_hook_bindings=(
            FightStartBearerGrant(
                detachment_id=source.PEERLESS,
                enhancement_id="blinding-speed",
                label="Blinding Speed",
                rule=source.blinding_speed_rule_ir(),
                resolved_event="blinding_speed_resolved",
            ).binding(),
        ),
        weapon_profile_modifier_bindings=(
            enhancement_weapon_characteristic_binding(
                enhancement_id="distortion",
                source_id=CONTRIBUTION_ID,
                range_kind=RangeProfileKind.MELEE,
                characteristic_deltas=((Characteristic.ATTACKS, 1), (Characteristic.DAMAGE, 1)),
            ),
        ),
    )
