from warhammer40k_core.engine.enhancement_weapon_characteristic import (
    enhancement_weapon_characteristic_binding,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_berzerker_warband_enhancements_v995 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:berzerker_warband:enhancements"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        weapon_profile_modifier_bindings=(
            enhancement_weapon_characteristic_binding(
                enhancement_id=source.BERZERKER_GLAIVE_ID,
                source_id=source.BERZERKER_GLAIVE_SOURCE_ID,
                range_kind=source.BERZERKER_GLAIVE_RANGE_KIND,
                characteristic_deltas=source.BERZERKER_GLAIVE_DELTAS,
                excluded_keyword=source.BERZERKER_GLAIVE_EXCLUDED_KEYWORD,
            ),
        ),
    )
