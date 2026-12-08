"""Plague of Woes activation and follow-up authority."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battle_shock import (
    BattleShockResult,
    BattleShockResultPayload,
    BattleShockTestReason,
)
from warhammer40k_core.engine.battle_shock_batch import batch_for_resolved_test
from warhammer40k_core.engine.battle_shock_rule_choices import (
    SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
)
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
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import placed_alive_rules_unit_views
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.stratagems_requests import BEFORE_COMMAND_ABILITIES_WINDOW_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.event_log import EventRecord, JsonValue
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView
    from warhammer40k_core.engine.starting_attached_units import StartingAttachedUnitRecord
    from warhammer40k_core.engine.stratagems_model import StratagemUseRecord
    from warhammer40k_core.geometry.volume import Model as GeometryModel

HANDLER_ID = f"{source.PLAGUE_OF_WOES_SOURCE_ID}:miasma-follow-up"
FOLLOW_UP_RANGE_INCHES = 9.0


def stratagem_record() -> StratagemCatalogRecord:
    (record,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.PLAGUE_LEGION
        and row.definition.stratagem_id == source.PLAGUE_OF_WOES_STRATAGEM_ID
    )
    definition = record.definition
    if (
        definition.command_point_cost != 1
        or definition.timing.phase is not BattlePhase.COMMAND
        or definition.timing.trigger_kind is not TimingTriggerKind.START_PHASE
    ):
        raise GameLifecycleError("Plague of Woes source timing or cost drift.")
    return replace(
        record,
        definition=replace(
            definition,
            source_id=source.PLAGUE_OF_WOES_SOURCE_ID,
            timing=replace(
                definition.timing,
                trigger_kind=TimingTriggerKind.DURING_PHASE,
                timing_window_id=BEFORE_COMMAND_ABILITIES_WINDOW_ID,
            ),
            handler_id=HANDLER_ID,
            target_spec=replace(
                definition.target_spec,
                target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                required_keywords=("NURGLE",),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            effect_payload={"requires_opponent_turn": True},
        ),
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(handler_id=HANDLER_ID, handler=_apply)


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    (unit_id,) = context.use_record.targeted_unit_instance_ids
    return StratagemHandlerExecutionResult.applied(
        handler_id=HANDLER_ID,
        replay_payload={"follow_up_source_unit_instance_id": unit_id},
    )


@dataclass(frozen=True, slots=True)
class _FollowUpCause:
    use_id: str
    source_unit_id: str
    miasma_result_id: str
    miasma_target_id: str


@dataclass(frozen=True, slots=True)
class FollowUp:
    cause: _FollowUpCause
    targets: tuple[str, ...]

    def payload(self) -> dict[str, JsonValue]:
        return {
            "stratagem_use_id": self.cause.use_id,
            "source_unit_instance_id": self.cause.source_unit_id,
            "prior_miasma_result_id": self.cause.miasma_result_id,
        }


def _cause(
    *,
    events: tuple[EventRecord, ...],
    uses: Iterable[StratagemUseRecord],
    player_id: str,
    active_player_id: str | None,
    battle_round: int,
) -> _FollowUpCause | None:
    for use in uses:
        if (
            use.source_id != source.PLAGUE_OF_WOES_SOURCE_ID
            or use.handler_id != HANDLER_ID
            or use.player_id != player_id
            or use.active_player_id != active_player_id
            or use.active_player_id == player_id
            or use.battle_round != battle_round
            or use.phase is not BattlePhase.COMMAND
            or use.timing_window_id != BEFORE_COMMAND_ABILITIES_WINDOW_ID
            or not use.effects_resolved
        ):
            continue
        use_payload = validate_json_value(use.to_payload())
        use_index = next(
            (
                i
                for i, event in enumerate(events)
                if event.event_type == "stratagem_used" and event.payload == use_payload
            ),
            None,
        )
        if use_index is None:
            continue
        (source_unit_id,) = use.targeted_unit_instance_ids
        requested: set[str] = set()
        for index, event in enumerate(events[use_index + 1 :], start=use_index + 1):
            row = event.payload
            if not isinstance(row, dict):
                continue
            if event.event_type == "decision_requested":
                if (
                    row.get("decision_type") == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
                    and isinstance(payload := row.get("payload"), dict)
                    and payload.get("source_rule_id") == source.MELANCHOLIC_MIASMA_SOURCE_ID
                    and row.get("actor_id") == player_id
                    and isinstance(request_id := row.get("request_id"), str)
                ):
                    requested.add(request_id)
                continue
            if event.event_type != "battle_shock_test_resolved":
                continue
            result_row = row.get("battle_shock_result")
            if not isinstance(result_row, dict):
                continue
            result = BattleShockResult.from_payload(cast(BattleShockResultPayload, result_row))
            original = result.request
            batch = batch_for_resolved_test(events[: index + 1], result)
            if (
                batch is not None
                and batch.source_id == source.MELANCHOLIC_MIASMA_SOURCE_ID
                and batch.player_id == player_id
                and batch.active_player_id == active_player_id
                and batch.phase is BattlePhase.COMMAND
                and batch.occurrence_id in requested
                and original.reason is BattleShockTestReason.FORCED_BY_ARMY_RULE
                and original.battle_round == battle_round
                and original.player_id != player_id
                and batch.target_unit_ids == (original.unit_instance_id,)
            ):
                return _FollowUpCause(
                    use_id=use.use_id,
                    source_unit_id=source_unit_id,
                    miasma_result_id=result.result_id,
                    miasma_target_id=original.unit_instance_id,
                )
    return None


def _eligible_follow_up(
    *,
    cause: _FollowUpCause,
    player_id: str,
    units: tuple[RulesUnitView, ...],
    starting_attachments: Iterable[StartingAttachedUnitRecord],
    geometry: Callable[[str], tuple[GeometryModel, ...]],
) -> FollowUp | None:
    if not any(
        unit.unit_instance_id == cause.source_unit_id and unit.owner_player_id == player_id
        for unit in units
    ):
        return None
    models = geometry(cause.source_unit_id)
    if not models:
        return None
    excluded = {cause.miasma_target_id}
    for attachment in starting_attachments:
        if attachment.attached_unit_instance_id == cause.miasma_target_id:
            excluded.update(attachment.component_unit_instance_ids)
    eligible = tuple(
        unit.unit_instance_id
        for unit in units
        if unit.owner_player_id != player_id
        and unit.unit_instance_id not in excluded
        and any(
            DistanceMeasurementContext.from_models(model, foe).closest_distance_inches()
            <= FOLLOW_UP_RANGE_INCHES
            for foe in geometry(unit.unit_instance_id)
            for model in models
        )
    )
    return FollowUp(cause=cause, targets=eligible) if eligible else None


def live_follow_up(
    *, state: GameState, events: tuple[EventRecord, ...], player_id: str
) -> FollowUp | None:
    cause = _cause(
        events=events,
        uses=state.stratagem_use_records,
        player_id=player_id,
        active_player_id=state.active_player_id,
        battle_round=state.battle_round,
    )
    if cause is None:
        return None
    return _eligible_follow_up(
        cause=cause,
        player_id=player_id,
        units=placed_alive_rules_unit_views(state=state),
        starting_attachments=state.starting_attached_unit_records,
        geometry=lambda unit_id: placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=unit_id
        ),
    )


def historical_follow_up(
    *, context: HistoricalBattleShockAuthorityContext, player_id: str
) -> FollowUp | None:
    cause = _cause(
        events=context.event_records[: context.boundary_event_index],
        uses=context.stratagem_use_records,
        player_id=player_id,
        active_player_id=context.active_player_id,
        battle_round=context.request.battle_round,
    )
    if cause is None:
        return None
    return _eligible_follow_up(
        cause=cause,
        player_id=player_id,
        units=context.all_rules_units(),
        starting_attachments=context.starting_attached_unit_records,
        geometry=context.geometry_models,
    )
