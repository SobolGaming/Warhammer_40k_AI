from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.paid_hit_failure_window import (
    PAID_HIT_FAILURE_RESOURCE_KEY,
    begin_paid_hit_failure,
    validate_paid_hit_failure_source,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems_model import SELECTED_TARGET_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_stratagems import bind_record, retained_records, terrain_transit_records
from . import delirium_unmade, ficklefire, impossible_eclipse, pyrogenesis

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:scintillating_legion:stratagems"
_FLICKERING_HANDLER = f"{CONTRIBUTION_ID}:flickering-reality"


def runtime_contribution() -> RuntimeContentContribution:
    rule = source.flickering_reality_hit_failure()
    # The retained bridge has Charge timing. The pinned official page 126 has Fight timing.
    (retained,) = retained_records(rule, (BattlePhase.CHARGE,))
    defense = bind_record(
        retained,
        rule,
        trigger=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
        target_policy=SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
        metadata={PAID_HIT_FAILURE_RESOURCE_KEY: source.FLUX_RESOURCE_KIND},
    )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            *terrain_transit_records(source.FATEBORNE_NIGHTMARES),
            *pyrogenesis.records(),
            delirium_unmade.stratagem_record(),
            ficklefire.stratagem_record(),
            impossible_eclipse.stratagem_record(),
            replace(
                defense,
                definition=replace(
                    defense.definition,
                    timing=replace(defense.definition.timing, phase=BattlePhase.FIGHT),
                    when_descriptor="Fight phase, after an enemy unit selects its targets.",
                    handler_id=_FLICKERING_HANDLER,
                ),
            ),
        ),
        weapon_profile_modifier_bindings=(pyrogenesis.profile_binding(),),
        attack_sequence_completed_hook_bindings=(ficklefire.completion_binding(),),
        mortal_wound_feel_no_pain_hook_bindings=(ficklefire.continuation_binding(),),
        stratagem_handler_bindings=(
            pyrogenesis.handler_binding(),
            ficklefire.handler_binding(),
            impossible_eclipse.handler_binding(),
            StratagemHandlerBinding(
                handler_id=_FLICKERING_HANDLER,
                handler=_flickering_reality,
                validator=_validate_flickering_reality,
            ),
        ),
    )


def _validate_flickering_reality(
    context: StratagemHandlerContext,
) -> StratagemHandlerExecutionResult:
    try:
        validate_paid_hit_failure_source(
            state=context.state, decisions=context.decisions, use=context.use_record
        )
    except GameLifecycleError as exc:
        return StratagemHandlerExecutionResult.invalid(
            handler_id=_FLICKERING_HANDLER, reason=str(exc)
        )
    return StratagemHandlerExecutionResult.applied(handler_id=_FLICKERING_HANDLER)


def _flickering_reality(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    begin_paid_hit_failure(state=context.state, decisions=context.decisions, use=context.use_record)
    return StratagemHandlerExecutionResult.applied(handler_id=_FLICKERING_HANDLER)
