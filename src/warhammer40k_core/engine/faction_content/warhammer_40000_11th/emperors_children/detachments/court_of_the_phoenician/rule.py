from __future__ import annotations

from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.generic_rule_effect_payloads import (
    generic_rule_effect_payload_grants_ability,
)
from warhammer40k_core.engine.optional_stratagem_discounts import (
    optional_stratagem_discount_request,
    recorded_stratagem_discount_choice,
    validate_optional_stratagem_discount_result,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
    StratagemCostChoiceRequestContext,
    StratagemCostChoiceResultContext,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierContext
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_court_of_the_phoenician_ir_support_2026_27 as court_ir,
)

CONTRIBUTION_ID = (
    "warhammer_40000_11th:emperors_children:detachment:court_of_the_phoenician:rule:rule_ir"
)
MASTER_OF_THE_PAGEANT_COST_MODIFIER_ID = (
    "warhammer_40000_11th:emperors_children:detachment:"
    "court_of_the_phoenician:master_of_the_pageant:cp_cost_reduction"
)
MASTER_OF_THE_PAGEANT_COST_CHOICE_HOOK_ID = f"{MASTER_OF_THE_PAGEANT_COST_MODIFIER_ID}:choice"
COURT_OF_THE_PHOENICIAN_RULE_SOURCE_ID = (
    "gw-11e-phase17e-faction-coverage-2026-27:phase17e:"
    "emperors-children:court-of-the-phoenician:rule:source-text"
)
MASTER_OF_THE_PAGEANT_ABILITY = "stratagem_cp_cost_reduction"
MASTER_OF_THE_PAGEANT_STRATAGEM_IDS = frozenset({"000010655003", "000010655004"})


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(contribution_id=CONTRIBUTION_ID)


def master_of_the_pageant_command_point_cost_modifier(
    context: StratagemCostModifierContext,
) -> ModifierTerm | None:
    if type(context) is not StratagemCostModifierContext:
        raise GameLifecycleError("Master of the Pageant requires cost modifier context.")
    if not _master_of_the_pageant_is_eligible(context):
        return None
    if not context.preview_optional_discounts and not recorded_stratagem_discount_choice(
        decisions=context.decisions,
        hook_id=MASTER_OF_THE_PAGEANT_COST_CHOICE_HOOK_ID,
        source_result_id=context.source_decision_result_id,
    ):
        return None
    return ModifierTerm(ModifierOperation.SUBTRACT, 1)


def master_of_the_pageant_cost_choice_request(
    context: StratagemCostChoiceRequestContext,
) -> DecisionRequest | None:
    if not _master_of_the_pageant_is_eligible(context):
        return None
    return optional_stratagem_discount_request(
        context=context,
        hook_id=MASTER_OF_THE_PAGEANT_COST_CHOICE_HOOK_ID,
        source_id=COURT_OF_THE_PHOENICIAN_RULE_SOURCE_ID,
    )


def apply_master_of_the_pageant_cost_choice(
    context: StratagemCostChoiceResultContext,
) -> bool:
    handled = validate_optional_stratagem_discount_result(
        context=context,
        hook_id=MASTER_OF_THE_PAGEANT_COST_CHOICE_HOOK_ID,
        source_id=COURT_OF_THE_PHOENICIAN_RULE_SOURCE_ID,
    )
    if handled and not _master_of_the_pageant_is_eligible(context):
        raise GameLifecycleError("Master of the Pageant is no longer eligible.")
    return handled


def _master_of_the_pageant_is_eligible(
    context: StratagemCostModifierContext
    | StratagemCostChoiceRequestContext
    | StratagemCostChoiceResultContext,
) -> bool:
    if context.definition.stratagem_id not in MASTER_OF_THE_PAGEANT_STRATAGEM_IDS:
        return False
    if context.target_binding is None or context.target_binding.target_unit_instance_id is None:
        return False
    target_unit = _unit_by_id(
        state=context.state,
        unit_instance_id=context.target_binding.target_unit_instance_id,
    )
    if not _unit_has_keyword(target_unit, court_ir.FULGRIM_KEYWORD):
        return False
    if not _player_has_master_of_the_pageant_effect(
        context=context,
        player_id=context.eligibility_context.player_id,
    ):
        return False
    return not _master_of_the_pageant_used_this_battle_round(
        context=context,
        player_id=context.eligibility_context.player_id,
    )


def _player_has_master_of_the_pageant_effect(
    *,
    context: StratagemCostModifierContext
    | StratagemCostChoiceRequestContext
    | StratagemCostChoiceResultContext,
    player_id: str,
) -> bool:
    for effect in context.state.persisting_effects:
        if effect.owner_player_id != player_id:
            continue
        if effect.source_rule_id != COURT_OF_THE_PHOENICIAN_RULE_SOURCE_ID:
            continue
        payload = effect.effect_payload
        if not isinstance(payload, dict):
            raise GameLifecycleError("Master of the Pageant effect payload must be an object.")
        if generic_rule_effect_payload_grants_ability(
            payload,
            ability=MASTER_OF_THE_PAGEANT_ABILITY,
        ):
            return True
    return False


def _master_of_the_pageant_used_this_battle_round(
    *,
    context: StratagemCostModifierContext
    | StratagemCostChoiceRequestContext
    | StratagemCostChoiceResultContext,
    player_id: str,
) -> bool:
    for record in context.state.stratagem_use_records_for_player(player_id):
        if record.battle_round != context.state.battle_round:
            continue
        if MASTER_OF_THE_PAGEANT_COST_MODIFIER_ID in record.command_point_modifier_ids:
            return True
    return False


def _unit_by_id(*, state: object, unit_instance_id: str) -> UnitInstance:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Master of the Pageant unit lookup requires GameState.")
    for army in state.army_definitions:
        for unit in army.units:
            if unit.unit_instance_id == unit_instance_id:
                return unit
    raise GameLifecycleError("Master of the Pageant target unit is unknown.")


def _unit_has_keyword(unit: UnitInstance, keyword: str) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Master of the Pageant keyword lookup requires UnitInstance.")
    return keyword in (*unit.keywords, *unit.faction_keywords)
