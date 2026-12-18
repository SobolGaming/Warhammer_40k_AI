from __future__ import annotations

from dataclasses import replace
from functools import cache

from warhammer40k_core.engine.datasheet_faction_access import (
    DatasheetFactionAccessRegistry,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari import mustering
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import daemonkin


@cache
def default_datasheet_faction_access_registry() -> DatasheetFactionAccessRegistry:
    registry = DatasheetFactionAccessRegistry.from_bindings(
        mustering.datasheet_faction_access_bindings()
    )
    return replace(registry, detachment_bindings=(*registry.detachment_bindings, daemonkin.CLAIM))


__all__ = ("default_datasheet_faction_access_registry",)
