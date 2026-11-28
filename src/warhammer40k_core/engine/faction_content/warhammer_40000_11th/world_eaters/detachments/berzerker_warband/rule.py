from warhammer40k_core.engine.detachment_weapon_characteristic import (
    detachment_weapon_characteristic_binding,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:berzerker_warband:rule"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        weapon_profile_modifier_bindings=(
            detachment_weapon_characteristic_binding(
                faction_id=source.WORLD_EATERS_FACTION_ID,
                faction_keyword=source.WORLD_EATERS_FACTION_KEYWORD,
                detachment_id=source.BERZERKER_WARBAND_ID,
                source_id=source.RELENTLESS_RAGE_SOURCE_ID,
                required_datasheet_source_id=source.SOURCE_PACKAGE_ID,
                weapon_scope=source.RELENTLESS_RAGE_WEAPON_SCOPE,
                characteristic=source.RELENTLESS_RAGE_CHARACTERISTIC,
                delta=source.RELENTLESS_RAGE_DELTA,
            ),
        ),
    )
