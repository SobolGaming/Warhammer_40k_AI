"""December Beast Handler's optional Heroic Intervention use."""

from dataclasses import replace
from functools import cache

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.optional_stratagem_discounts import (
    optional_stratagem_discount_request,
    recorded_stratagem_discount_choice,
    validate_optional_stratagem_discount_result,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_views_for_state
from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
    StratagemCostChoiceHookBinding,
    StratagemCostChoiceRequestContext,
    StratagemCostChoiceResultContext,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import (
    StratagemCostModifierBinding,
    StratagemCostModifierContext,
)
from warhammer40k_core.engine.stratagems import (
    CORE_HEROIC_INTERVENTION_HANDLER_ID,
    StratagemDefinition,
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemUseRecord,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008,
)

DATASHEET = "000001466"
_PROFILE = f"{DATASHEET}:horticulous-slimux"
_ABILITY = f"{DATASHEET}:beast-handler"
_SHEET = "40k-app:v1008:chaos-daemons:horticulous-slimux"
_SOURCE = f"{_SHEET}:{_ABILITY}"
_HOOK = f"{_ABILITY}:heroic-intervention"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=_SOURCE,
        stratagem_cost_modifier_bindings=(
            StratagemCostModifierBinding(_HOOK, _SOURCE, _cost, repeat_target=_repeat),
        ),
        stratagem_cost_choice_hook_bindings=(
            StratagemCostChoiceHookBinding(
                _HOOK, _SOURCE, _request, _accept, optional_discount_modifier_id=_HOOK
            ),
        ),
    )


@cache
def _descriptor() -> DatasheetAbilityDescriptor:
    catalog, _ = chaos_daemons_admission_v1008.expanded_catalog()
    (descriptor,) = (
        row
        for row in catalog.datasheet_by_id(DATASHEET).abilities
        if row.ability_id == _ABILITY and row.source_id == _SOURCE
    )
    return descriptor


def _phase_uses(
    state: GameState, context: StratagemEligibilityContext
) -> tuple[StratagemUseRecord, ...]:
    return tuple(
        use
        for use in state.stratagem_use_records_for_player(context.player_id)
        if use.handler_id == CORE_HEROIC_INTERVENTION_HANDLER_ID
        and use.battle_round == context.battle_round
        and use.phase is context.phase
        and use.active_player_id == context.active_player_id
    )


def _available(
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target: StratagemTargetBinding | None,
) -> bool:
    if (
        definition.handler_id != CORE_HEROIC_INTERVENTION_HANDLER_ID
        or context.phase is not BattlePhase.CHARGE
        or context.player_id == context.active_player_id
    ):
        return False
    # This Epic Hero is unique per army. The paid use and an unaccepted
    # preview do not spend its once-per-battle ability.
    if any(
        _SOURCE in use.command_point_modifier_source_ids
        for use in state.stratagem_use_records_for_player(context.player_id)
    ):
        return False
    for view in rules_unit_views_for_state(state=state):
        if view.owner_player_id != context.player_id or (
            target is not None and view.unit_instance_id != target.target_unit_instance_id
        ):
            continue
        for component in view.rules_present_components:
            unit = component.unit
            if unit.datasheet_id != DATASHEET or _SHEET not in unit.datasheet_source_ids:
                continue
            if tuple(a for a in unit.datasheet_abilities if a.ability_id == _ABILITY) != (
                _descriptor(),
            ):
                raise GameLifecycleError("Beast Handler descriptor drift.")
            active = active_ability_model_ids_for_unit(state=state, unit=unit)
            if any(
                model.model_profile_id == _PROFILE and model.model_instance_id in active
                for model in unit.own_models
            ):
                return True
    return False


def _repeat(
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target: StratagemTargetBinding | None,
) -> bool:
    if definition.handler_id != CORE_HEROIC_INTERVENTION_HANDLER_ID:
        return False
    uses = _phase_uses(state, context)
    if len(uses) != 1:
        return False
    (prior,) = uses
    if (
        target is not None
        and target.target_unit_instance_id == prior.target_binding.target_unit_instance_id
    ):
        return False
    # An accepted discount does not consume another unit's ordinary use,
    # even if the source model has since left the battlefield.
    return _SOURCE in prior.command_point_modifier_source_ids or _available(
        state, definition, context, target
    )


def _cost(context: StratagemCostModifierContext) -> ModifierTerm | None:
    if context.target_binding is None or not _available(
        context.state, context.definition, context.eligibility_context, context.target_binding
    ):
        return None
    if not context.preview_optional_discounts and not recorded_stratagem_discount_choice(
        decisions=context.decisions,
        hook_id=_HOOK,
        source_request_id=context.source_decision_request_id,
        source_result_id=context.source_decision_result_id,
    ):
        return None
    return ModifierTerm(ModifierOperation.SUBTRACT, 1)


def _request(context: StratagemCostChoiceRequestContext) -> DecisionRequest | None:
    if not _available(
        context.state, context.definition, context.eligibility_context, context.target_binding
    ):
        return None
    # After an ordinary use there is no legal undiscounted second use.
    if _phase_uses(context.state, context.eligibility_context):
        context = replace(context, discount_decline_is_affordable=lambda: False)
    return optional_stratagem_discount_request(context=context, hook_id=_HOOK, source_id=_SOURCE)


def _accept(context: StratagemCostChoiceResultContext) -> bool:
    if not validate_optional_stratagem_discount_result(
        context=context, hook_id=_HOOK, source_id=_SOURCE
    ):
        return False
    if not _available(
        context.state, context.definition, context.eligibility_context, context.target_binding
    ) or (
        _phase_uses(context.state, context.eligibility_context)
        and context.result.selected_option_id != "use_discount"
    ):
        raise GameLifecycleError("Beast Handler use no longer eligible.")
    return True
