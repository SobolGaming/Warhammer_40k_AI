"""December single-model target-test source."""

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.engine.attack_target_battle_shock import AttackTargetTest
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008,
)

ABILITY = "000001118:formless-horror"
SOURCE = "40k-app:v1008:chaos-daemons:the-changeling:" + ABILITY


def descriptor() -> DatasheetAbilityDescriptor:
    catalog, _ = chaos_daemons_admission_v1008.expanded_catalog()
    (ability,) = (
        a
        for a in catalog.datasheet_by_id("000001118").abilities
        if a.ability_id == ABILITY and a.source_id == SOURCE
    )
    return ability


TEST = AttackTargetTest("000001118", "000001118:the-changeling", SOURCE, descriptor)
