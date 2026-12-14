"""Distortion modifies only the assigned bearer's melee weapons."""

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.weapon_profiles import RangeProfileKind
from warhammer40k_core.engine.enhancement_weapon_characteristic import (
    enhancement_weapon_characteristic_binding,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution

CONTRIBUTION_ID = "40k-app-v1008:emperors-children:peerless-bladesmen:distortion"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        weapon_profile_modifier_bindings=(
            enhancement_weapon_characteristic_binding(
                enhancement_id="distortion",
                source_id=CONTRIBUTION_ID,
                range_kind=RangeProfileKind.MELEE,
                characteristic_deltas=((Characteristic.ATTACKS, 1), (Characteristic.DAMAGE, 1)),
            ),
        ),
    )
