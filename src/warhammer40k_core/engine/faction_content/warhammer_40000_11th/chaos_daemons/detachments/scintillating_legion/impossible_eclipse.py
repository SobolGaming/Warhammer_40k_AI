"""Apply the Eclipse only within the phase of its accepted Stratagem use."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.faction_resource_transfer import (
    FactionResourceTransfer,
    prepare_faction_resource_transfer,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagem_effect_modes import (
    EFFECT_MODE_SELECTION_KIND,
    StratagemEffectMode,
    selected_effect_mode,
)
from warhammer40k_core.engine.stratagems_generic_metadata import DECLARE_ANY_PHASE_STRATAGEM_WINDOW
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    StratagemCatalogRecord,
    StratagemUseRecord,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.game_state import GameState

_HANDLER_ID = f"{source.IMPOSSIBLE_ECLIPSE_SOURCE_ID}:select-shadow-regions"
NO_MANS_LAND = "no_mans_land"
OPPONENT_DEPLOYMENT = "opponent_deployment_zone"
_BOTH = "both"
_MODES = (
    StratagemEffectMode(NO_MANS_LAND, "No Man's Land"),
    StratagemEffectMode(OPPONENT_DEPLOYMENT, "Opponent's deployment zone"),
    StratagemEffectMode(_BOTH, "Spend 1 Flux to select both", source.FLUX_RESOURCE_KIND, 1),
)


def stratagem_record() -> StratagemCatalogRecord:
    (record,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.SCINTILLATING_LEGION
        and row.definition.stratagem_id == source.IMPOSSIBLE_ECLIPSE_STRATAGEM_ID
    )
    definition = record.definition
    if (
        definition.command_point_cost != 1
        or definition.timing.phase is not None
        or definition.timing.trigger_kind is not TimingTriggerKind.START_PHASE
    ):
        raise GameLifecycleError("Impossible Eclipse source timing or cost drift.")
    return replace(
        record,
        definition=replace(
            definition,
            source_id=source.IMPOSSIBLE_ECLIPSE_SOURCE_ID,
            timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
            handler_id=_HANDLER_ID,
            target_spec=replace(
                definition.target_spec,
                target_policy_id=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
                required_keywords=("MONSTER", "TZEENTCH"),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            effect_payload={
                DECLARE_ANY_PHASE_STRATAGEM_WINDOW: True,
                "effect_selection_kind": EFFECT_MODE_SELECTION_KIND,
                "effect_modes": [mode.metadata() for mode in _MODES],
            },
        ),
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(handler_id=_HANDLER_ID, handler=_apply, validator=_validate)


def _transfer_for(context: StratagemHandlerContext) -> FactionResourceTransfer | None:
    use = context.use_record
    mode = selected_effect_mode(context.definition.effect_payload, use.effect_selection)
    if mode not in _MODES or len(use.targeted_unit_instance_ids) != 1:
        raise GameLifecycleError("Impossible Eclipse requires a legal mode and one Monster.")
    if mode == _MODES[-1]:
        return prepare_faction_resource_transfer(
            state=context.state,
            payer_id=use.player_id,
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=1,
            source_id=use.use_id,
        )
    return None


def _validate(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    try:
        _transfer_for(context)
    except GameLifecycleError as exc:
        return StratagemHandlerExecutionResult.invalid(handler_id=_HANDLER_ID, reason=str(exc))
    return StratagemHandlerExecutionResult.applied(handler_id=_HANDLER_ID)


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    transfer = _transfer_for(context)
    if transfer is not None:
        context.state.faction_resource_ledgers = list(transfer.updated_ledgers)
        context.decisions.event_log.append(
            "stratagem_faction_resource_transferred",
            {
                "use_id": context.use_record.use_id,
                "source_rule_id": source.IMPOSSIBLE_ECLIPSE_SOURCE_ID,
                "spend": validate_json_value(transfer.spend.to_payload()),
                "gain": validate_json_value(transfer.gain.to_payload()),
            },
        )
    return StratagemHandlerExecutionResult.applied(
        handler_id=_HANDLER_ID,
        replay_payload=validate_json_value(
            {"shadow_regions": sorted(_regions_for_use(context.use_record))}
        ),
    )


def _regions_for_use(use: StratagemUseRecord) -> frozenset[str]:
    mode = selected_effect_mode(use.effect_payload, use.effect_selection)
    if mode is None or mode not in _MODES:
        raise GameLifecycleError("Accepted Impossible Eclipse lacks its source mode.")
    if mode.mode_id == _BOTH:
        return frozenset({NO_MANS_LAND, OPPONENT_DEPLOYMENT})
    return frozenset({mode.mode_id})


def _matching_uses(
    records: tuple[StratagemUseRecord, ...],
    *,
    player_id: str,
    battle_round: int,
    active_player_id: str | None,
    phase: BattlePhase | None,
) -> tuple[StratagemUseRecord, ...]:
    return tuple(
        use
        for use in records
        if use.player_id == player_id
        and use.stratagem_id == source.IMPOSSIBLE_ECLIPSE_STRATAGEM_ID
        and use.source_id == source.IMPOSSIBLE_ECLIPSE_SOURCE_ID
        and use.handler_id == _HANDLER_ID
        and use.timing_window_id is not None
        and use.effects_resolved
        and use.battle_round == battle_round
        and use.active_player_id == active_player_id
        and use.phase is phase
    )


def live_regions(state: GameState, player_id: str) -> frozenset[str]:
    return frozenset(
        region
        for use in _matching_uses(
            state.stratagem_use_records_for_player(player_id),
            player_id=player_id,
            battle_round=state.battle_round,
            active_player_id=state.active_player_id,
            phase=state.current_battle_phase,
        )
        for region in _regions_for_use(use)
    )


def historical_regions(
    context: HistoricalBattleShockAuthorityContext,
    player_id: str,
) -> frozenset[str]:
    prior_uses = tuple(
        event.payload
        for event in context.event_records[: context.boundary_event_index]
        if event.event_type == "stratagem_used"
    )
    return frozenset(
        region
        for use in _matching_uses(
            context.stratagem_use_records,
            player_id=player_id,
            battle_round=context.request.battle_round,
            active_player_id=context.active_player_id,
            phase=context.phase,
        )
        if use.to_payload() in prior_uses
        for region in _regions_for_use(use)
    )
