"""The selected Core Command-abilities boundary, distinct from start/end rules."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEvent,
    RuntimeContentEventIndex,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.runtime_timing_sequencing import resolve_runtime_timing_window
from warhammer40k_core.engine.timing_windows import (
    TimingTriggerKind,
    TimingWindow,
    TimingWindowDescriptor,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from warhammer40k_core.engine.abilities import AbilityCatalogIndex
    from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookRegistry
    from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
    from warhammer40k_core.engine.stratagems import StratagemCatalogIndex


COMMAND_ABILITIES_SOURCE_RULE_ID = "rule:08:08.04:1"
COMMAND_ABILITIES_SOURCE_STEP = "command_abilities"


def command_abilities_window(state: GameState) -> TimingWindow:
    command = state.command_step_state
    active = state.active_player_id
    if (
        state.current_battle_phase is not BattlePhase.COMMAND
        or active is None
        or command is None
        or command.battle_round != state.battle_round
        or command.active_player_id != active
        or not command.command_points_granted
        or not command.battle_shock_step_resolved
    ):
        raise GameLifecycleError("Command abilities require completed Core CP and Battle-shock.")
    identifier = (
        f"timing-window:{state.game_id}:round-{state.battle_round:02d}:"
        f"turn:{active}:phase:command:abilities"
    )
    return TimingWindow(
        window_id=identifier,
        game_id=state.game_id,
        battle_round=state.battle_round,
        active_player_id=active,
        phase=BattlePhase.COMMAND,
        descriptor=TimingWindowDescriptor(
            descriptor_id=f"{identifier}:descriptor",
            trigger_kind=TimingTriggerKind.DURING_PHASE,
            source_rule_id=COMMAND_ABILITIES_SOURCE_RULE_ID,
            phase=BattlePhase.COMMAND,
            source_step=COMMAND_ABILITIES_SOURCE_STEP,
        ),
    )


def is_command_abilities_event(event: RuntimeContentEvent, state: GameState) -> bool:
    """Recognize the canonical owner and occurrence for a faction timing provider."""
    command = state.command_step_state
    if (
        event.trigger_kind is not TimingTriggerKind.DURING_PHASE
        or event.phase is not BattlePhase.COMMAND
        or state.current_battle_phase is not BattlePhase.COMMAND
        or command is None
        or not command.command_points_granted
        or not command.battle_shock_step_resolved
    ):
        return False
    window = command_abilities_window(state)
    return (
        event.game_id == state.game_id
        and event.battle_round == state.battle_round
        and event.active_player_id == state.active_player_id
        and event.event_id == f"{window.window_id}:runtime:{event.player_id}"
        and event.event_payload
        == validate_json_value({"timing_window": window.to_payload(), "resolution_order": []})
    )


def resolve_command_abilities(
    *,
    state: GameState,
    decisions: DecisionController,
    index: RuntimeContentEventIndex,
    stratagem_index: StratagemCatalogIndex,
    cost_modifiers: StratagemCostModifierRegistry,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    battle_shock_hooks: BattleShockHookRegistry,
    runtime_modifier_registry: RuntimeModifierRegistry,
    ruleset_descriptor: RulesetDescriptor | None,
    army_catalog: ArmyCatalog | None,
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.battle_shock_test_service import BattleShockTestRuntime
    from warhammer40k_core.engine.command_engagement_stratagems import (
        advance_command_engagement_stratagems,
    )
    from warhammer40k_core.engine.stratagems_requests import (
        request_before_command_abilities_stratagem,
    )

    before_abilities = request_before_command_abilities_stratagem(
        state=state,
        decisions=decisions,
        stratagem_index=stratagem_index,
        cost_modifiers=cost_modifiers,
    )
    if before_abilities is not None:
        return before_abilities
    engagement_stratagem = advance_command_engagement_stratagems(
        state=state,
        decisions=decisions,
        index=stratagem_index,
        cost_modifiers=cost_modifiers,
        battle_shock_runtime=BattleShockTestRuntime(
            ability_indexes_by_player_id=ability_indexes_by_player_id,
            runtime_modifier_registry=runtime_modifier_registry,
            battle_shock_hook_registry=battle_shock_hooks,
        ),
    )
    if engagement_stratagem is not None:
        return engagement_stratagem
    return resolve_runtime_timing_window(
        state=state,
        decisions=decisions,
        window=command_abilities_window(state),
        index=index,
        runtime_modifier_registry=runtime_modifier_registry,
        ruleset_descriptor=ruleset_descriptor,
        army_catalog=army_catalog,
    )
