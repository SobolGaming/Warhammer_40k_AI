from typing import TYPE_CHECKING

from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
)
from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    EnhancementAllocatedDamageModifier,
)
from warhammer40k_core.engine.catalog_charge_roll_modifiers import (
    enhancement_charge_roll_modifier_binding,
)
from warhammer40k_core.engine.enhancement_weapon_characteristic import (
    enhancement_weapon_characteristic_binding,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.army_rule import (
    BlessingOfKhorne,
    active_blessings_for_player,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_berzerker_warband_enhancements_v995 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:berzerker_warband:enhancements"


def runtime_contribution() -> RuntimeContentContribution:
    battle_lust = source.battle_lust_definition()
    rule = source.battle_lust_rule_ir()
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        ability_records=(
            AbilityCatalogRecord(
                record_id=rule.rule_id,
                definition=AbilityDefinition(
                    ability_id=battle_lust.enhancement_id,
                    name=battle_lust.name,
                    source_id=rule.source_id,
                    when_descriptor="After a Charge roll for the bearer's unit.",
                    effect_descriptor=rule.normalized_text,
                    restrictions_descriptor="Living Enhancement bearer in the charging rules unit.",
                    timing=AbilityTimingDescriptor(trigger_kind=TimingTriggerKind.AFTER_DICE_ROLL),
                    handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
                    replay_payload=validate_json_value(
                        {
                            "rule_ir": rule.to_payload(),
                            "runtime_clause_id": source.BATTLE_LUST_REROLL_CLAUSE_ID,
                        }
                    ),
                ),
                source_kind=AbilitySourceKind.ENHANCEMENT,
                faction_id=source.WORLD_EATERS_FACTION_ID,
                detachment_id=source.BERZERKER_WARBAND_ID,
            ),
        ),
        charge_roll_modifier_bindings=(
            enhancement_charge_roll_modifier_binding(
                enhancement_id=battle_lust.enhancement_id,
                rule_ir=rule,
                army_condition=_unbridled_bloodlust_is_active,
            ),
        ),
        enhancement_allocated_damage_modifiers=(
            EnhancementAllocatedDamageModifier(
                enhancement_id=source.HELM_OF_BRAZEN_IRE_ID,
                source_id=source.HELM_OF_BRAZEN_IRE_SOURCE_ID,
                delta=source.HELM_OF_BRAZEN_IRE_DAMAGE_DELTA,
            ),
        ),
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


def _unbridled_bloodlust_is_active(state: GameState, player_id: str) -> bool:
    return BlessingOfKhorne.UNBRIDLED_BLOODLUST in active_blessings_for_player(
        state, player_id=player_id
    )
