from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.fight_activation_weapon_choice import (
    fight_activation_weapon_choice_binding,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:vessels_of_wrath:rule"


def runtime_contribution() -> RuntimeContentContribution:
    rule = source.wrath_of_khorne_rule_ir()
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        fight_unit_selected_grant_hook_bindings=tuple(
            fight_activation_weapon_choice_binding(
                faction_id=source.WORLD_EATERS_FACTION_ID,
                detachment_id=source.VESSELS_OF_WRATH_ID,
                rule_ir=rule,
                clause=clause,
                label=label,
                required_datasheet_source_id=source.SOURCE_PACKAGE_ID,
                requires=source.WRATH_OF_KHORNE_REQUIRED_KEYWORDS,
                excludes=source.WRATH_OF_KHORNE_EXCLUDED_KEYWORDS,
            )
            for clause, label in zip(
                rule.clauses,
                ("Wrath of Khorne: Cleave 1", "Wrath of Khorne: Improve AP by 1"),
                strict=True,
            )
        ),
    )
