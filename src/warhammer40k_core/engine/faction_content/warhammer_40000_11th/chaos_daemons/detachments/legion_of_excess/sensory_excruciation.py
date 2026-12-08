"""Bind Sensory Excruciation to its accepted Command use and Shadow snapshot."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.engine.battle_shock import BattleShockTestReason
from warhammer40k_core.engine.battle_shock_batch import (
    BattleShockBatch,
    BattleShockBatchSourceContext,
    observe_batch,
)
from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookBinding
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import placed_alive_rules_unit_views
from warhammer40k_core.engine.stratagem_use_history_authority import (
    validate_stratagem_use_history,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ...army_rule import historical_unit_within_shadow_of_chaos, unit_within_shadow_of_chaos

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

_SOURCE_ID = source.SENSORY_EXCRUCIATION_SOURCE_ID
_HOOK_ID = f"{_SOURCE_ID}:shadow-battle-shock"
_HANDLER_ID = f"{_SOURCE_ID}:batch"
_PENALTY = -1


def stratagem_record() -> StratagemCatalogRecord:
    (record,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.LEGION_OF_EXCESS
        and row.definition.stratagem_id == source.SENSORY_EXCRUCIATION_STRATAGEM_ID
    )
    definition = record.definition
    if (
        definition.name != "SENSORY EXCRUCIATION"
        or definition.command_point_cost != 1
        or definition.timing.phase is not BattlePhase.COMMAND
        or definition.timing.trigger_kind is not TimingTriggerKind.START_PHASE
    ):
        raise GameLifecycleError("Sensory Excruciation source timing or cost drifted.")
    return replace(
        record,
        definition=replace(
            definition,
            source_id=_SOURCE_ID,
            handler_id=_HANDLER_ID,
            timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
            target_spec=replace(
                definition.target_spec,
                target_policy_id=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
                required_keywords=("SLAANESH", "MONSTER"),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            effect_payload={"requires_own_turn": True},
        ),
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(handler_id=_HANDLER_ID, handler=_apply)


def battle_shock_binding() -> BattleShockHookBinding:
    return BattleShockHookBinding(
        hook_id=_HOOK_ID, source_id=_SOURCE_ID, batch_source_validator=_validate_source
    )


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    use = context.use_record
    state = context.state
    if use.phase is not BattlePhase.COMMAND or use.active_player_id != use.player_id:
        raise GameLifecycleError("Sensory Excruciation requires its owner's Command phase.")
    target_ids = _live_targets(state=state, player_id=use.player_id)
    if target_ids:
        observe_batch(
            context.decisions,
            BattleShockBatch(
                game_id=state.game_id,
                battle_round=use.battle_round,
                active_player_id=use.player_id,
                player_id=use.player_id,
                phase=use.phase,
                hook_id=_HOOK_ID,
                source_id=_SOURCE_ID,
                occurrence_id=use.use_id,
                reason=BattleShockTestReason.FORCED_BY_STRATAGEM,
                target_unit_ids=target_ids,
                phase_start_shocked_ids=tuple(sorted(state.battle_shocked_unit_ids)),
                below_half_strength_penalty=_PENALTY,
            ),
        )
    return StratagemHandlerExecutionResult.applied(
        handler_id=_HANDLER_ID,
        replay_payload=validate_json_value({"units_within_shadow": list(target_ids)}),
    )


def _validate_source(context: BattleShockBatchSourceContext) -> None:
    state, batch = context.state, context.batch
    matching = tuple(
        use for use in state.stratagem_use_records if use.use_id == batch.occurrence_id
    )
    if len(matching) != 1:
        raise GameLifecycleError("Sensory Excruciation lacks its accepted use.")
    (use,) = matching
    history = validate_stratagem_use_history(
        state=state,
        event_records=context.event_records,
        decision_records=context.decision_records,
        use_record=use,
        mutation_index=context.activation_event_index,
    )
    if (
        history.catalog_record != stratagem_record()
        or use.source_id != _SOURCE_ID
        or use.handler_id != _HANDLER_ID
        or use.battle_round != batch.battle_round
        or not use.effects_resolved
        or use.phase is not BattlePhase.COMMAND
        or batch.phase is not BattlePhase.COMMAND
        or batch.reason is not BattleShockTestReason.FORCED_BY_STRATAGEM
        or batch.below_half_strength_penalty != _PENALTY
        or use.player_id != use.active_player_id
        or batch.player_id != use.player_id
        or batch.active_player_id != use.player_id
    ):
        raise GameLifecycleError("Sensory Excruciation use occurrence drifted.")
    historical = context.historical
    if historical is None:
        targets = _live_targets(state=state, player_id=use.player_id)
        shocked = tuple(sorted(state.battle_shocked_unit_ids))
    else:
        daemon_army = historical.army_for_player(use.player_id)
        targets = tuple(
            sorted(
                unit.unit_instance_id
                for unit in historical.all_rules_units()
                if historical.geometry_models(unit.unit_instance_id)
                and historical_unit_within_shadow_of_chaos(
                    context=historical, daemon_army=daemon_army, target=unit
                )
                is True
            )
        )
        shocked = historical.battle_shocked_unit_ids
    if batch.target_unit_ids != targets or batch.phase_start_shocked_ids != shocked:
        raise GameLifecycleError("Sensory Excruciation Shadow snapshot drifted.")


def _live_targets(*, state: GameState, player_id: str) -> tuple[str, ...]:
    return tuple(
        sorted(
            unit.unit_instance_id
            for unit in placed_alive_rules_unit_views(state=state)
            if unit_within_shadow_of_chaos(
                state=state, player_id=player_id, unit_instance_id=unit.unit_instance_id
            )
        )
    )
