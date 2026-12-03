"""Select Blessings dice before exposing any replacements."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial

from warhammer40k_core.core.dice import (
    DiceRollSpec,
    DiceRollState,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.engine.active_player import effective_active_player_id
from warhammer40k_core.engine.battle_round_hooks import (
    SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
    BattleRoundStartRequestContext,
    BattleRoundStartResultContext,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_model
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.sequencing import (
    SequencingConflictContext,
    SequencingParticipant,
    SequencingRequirement,
)
from warhammer40k_core.engine.timing_rule_candidates import (
    TimingRuleCandidate,
    resolve_timing_rule_candidates,
)
from warhammer40k_core.engine.timing_windows import (
    TimingTriggerKind,
    TimingWindow,
    TimingWindowDescriptor,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_favoured_of_khorne_v995 as favoured,
)

from .wrathful_presence import placed_mode_source

SUBMISSION_KIND = "blessings_pool_reroll"
ORDER_SUBMISSION_KIND = "select_blessings_reroll_source"
BLESSINGS_ROLL_TYPE = "world_eaters_blessings_of_khorne"
_PREPARED = "world_eaters_blessings_reroll_prepared"
_FINISH = "finish"


@dataclass(frozen=True, slots=True)
class BlessingsRerollSource:
    source_rule_id: str
    maximum_dice: int
    label: str


def reroll_sources(state: GameState, *, player_id: str) -> tuple[BlessingsRerollSource, ...]:
    army = state.army_definition_for_player(player_id)
    board = state.battlefield_state
    if army is None or board is None:
        return ()
    has_favour = (
        placed_mode_source(state, player_id=player_id, mode_id=source.BLOOD_GODS_FAVOUR_MODE)
        is not None
    )
    has_favoured_bearer = False
    if favoured.BERZERKER_WARBAND_ID in army.detachment_selection.detachment_ids:
        for assignment in army.enhancement_assignments:
            if assignment.enhancement_id != favoured.ENHANCEMENT_ID:
                continue
            bearer = enhancement_bearer_model(army, assignment=assignment)
            if (
                bearer.is_alive
                and board.model_placement_or_none(bearer.model_instance_id) is not None
            ):
                has_favoured_bearer = True
                break
    sources: list[BlessingsRerollSource] = []
    if has_favour:
        mode = source.WRATHFUL_PRESENCE_MODES[source.BLOOD_GODS_FAVOUR_MODE]
        sources.append(
            BlessingsRerollSource(
                mode.source_id, source.BLOOD_GODS_FAVOUR_MAX_REROLL_DICE, mode.label
            )
        )
    if has_favoured_bearer:
        sources.append(
            BlessingsRerollSource(
                favoured.SOURCE_ID, favoured.MAX_REROLL_DICE, "Favoured of Khorne"
            )
        )
    return tuple(sources)


def round_start_roll(
    context: BattleRoundStartRequestContext, *, roll_spec: DiceRollSpec
) -> DiceRollState:
    decisions = context.decisions
    rng = DiceRollManager(context.state.private_rng_seed, event_log=decisions.event_log)
    player_id = roll_spec.actor_id
    if player_id is None:
        raise GameLifecycleError("Blessings roll requires an owning player.")
    sources = reroll_sources(context.state, player_id=player_id)
    # Resume the round-start producer. Source choices and completion use the
    # resulting roll ID, including when more than one source is available.
    prepared = _prepared_roll(context, player_id=player_id, sources=sources)
    if prepared is not None:
        if prepared.original_result.spec != roll_spec:
            raise GameLifecycleError("Blessings reroll pool no longer matches the native roll.")
        return prepared
    if not sources:
        return rng.roll(roll_spec)
    roll = rng.roll(roll_spec)
    decisions.event_log.append(
        _PREPARED,
        {
            "battle_round": context.state.battle_round,
            "player_id": player_id,
            "roll_id": roll.original_result.roll_id,
            "source_rule_ids": [item.source_rule_id for item in sources],
        },
    )
    return roll


def _prepared_roll(
    context: BattleRoundStartRequestContext,
    *,
    player_id: str,
    sources: tuple[BlessingsRerollSource, ...],
) -> DiceRollState | None:
    for event in reversed(context.decisions.event_log.records):
        if event.event_type != _PREPARED:
            continue
        data = payload_object(event.payload)
        if (
            data.get("player_id") == player_id
            and data.get("battle_round") == context.state.battle_round
        ):
            if data.get("source_rule_ids") != [item.source_rule_id for item in sources]:
                raise GameLifecycleError("Prepared Blessings reroll source authority drifted.")
            return latest_roll_state(
                decisions=context.decisions, roll_id=payload_string(data, "roll_id")
            )
    return None


def request(
    context: BattleRoundStartRequestContext, *, roll_state: DiceRollState, hook_id: str
) -> DecisionRequest | None:
    from .army_rule import SOURCE_RULE_ID

    spec = roll_state.original_result.spec
    player_id = spec.actor_id
    if player_id is None or spec.roll_type != BLESSINGS_ROLL_TYPE:
        return None
    sources = reroll_sources(context.state, player_id=player_id)
    if not sources:
        return None
    if len(sources) == 1:
        return _source_request(
            context, roll_state=roll_state, hook_id=hook_id, reroll_source=sources[0]
        )
    timing = _timing_context(context, roll_state=roll_state, source_rule_id=SOURCE_RULE_ID)
    outcome = resolve_timing_rule_candidates(
        decisions=context.decisions,
        context=timing,
        discover=partial(
            _candidates, context, roll_state=roll_state, sources=sources, hook_id=hook_id
        ),
        next_request_id=context.state.next_decision_request_id,
    )
    if outcome is not None and not isinstance(outcome, DecisionRequest):
        raise GameLifecycleError("Blessings reroll continuation requires a decision.")
    return outcome


def _timing_context(
    context: BattleRoundStartRequestContext, *, roll_state: DiceRollState, source_rule_id: str
) -> SequencingConflictContext:
    state = context.state
    roll_id = roll_state.original_result.roll_id
    identifier = f"blessings-reroll:{state.game_id}:{roll_id}"
    trigger = TimingTriggerKind.START_BATTLE_ROUND
    active = effective_active_player_id(state, trigger_kind=trigger)
    return SequencingConflictContext(
        conflict_id=identifier,
        game_id=state.game_id,
        player_ids=state.player_ids,
        active_player_id=active,
        timing_window=TimingWindow(
            window_id=identifier,
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=active,
            descriptor=TimingWindowDescriptor(
                descriptor_id=f"{identifier}:descriptor",
                source_rule_id=source_rule_id,
                trigger_kind=trigger,
                source_step="blessings_roll_rerolls",
                metadata={"roll_id": roll_id},
            ),
        ),
    )


def sequencing_candidates(
    context: BattleRoundStartRequestContext, timing: SequencingConflictContext
) -> tuple[TimingRuleCandidate, ...]:
    from .army_rule import HOOK_ID, SOURCE_RULE_ID

    roll_id = payload_string(payload_object(timing.timing_window.descriptor.metadata), "roll_id")
    roll = latest_roll_state(decisions=context.decisions, roll_id=roll_id)
    spec = roll.original_result.spec
    player_id = spec.actor_id
    if player_id is None or spec.roll_type != BLESSINGS_ROLL_TYPE:
        raise GameLifecycleError("Blessings sequencing requires an owned Blessings roll.")
    sources = reroll_sources(context.state, player_id=player_id)
    if _prepared_roll(
        context, player_id=player_id, sources=sources
    ) != roll or timing != _timing_context(context, roll_state=roll, source_rule_id=SOURCE_RULE_ID):
        raise GameLifecycleError("Blessings sequencing does not match the prepared roll.")
    return _candidates(context, roll_state=roll, sources=sources, hook_id=HOOK_ID)


def _candidates(
    context: BattleRoundStartRequestContext,
    *,
    roll_state: DiceRollState,
    sources: tuple[BlessingsRerollSource, ...],
    hook_id: str,
) -> tuple[TimingRuleCandidate, ...]:
    roll_id = roll_state.original_result.roll_id
    # Apply Core 01.03.01 and 01.03.02 to the two optional effects sharing this owner and trigger.
    # This is the default sequencing rule, with no pair-specific ruling established.
    return tuple(
        TimingRuleCandidate(
            participant=SequencingParticipant(
                participant_id=f"{roll_id}:{item.source_rule_id}",
                player_id=roll_state.original_result.spec.actor_id,
                source_rule_id=item.source_rule_id,
                requirement=SequencingRequirement.OPTIONAL,
                label=item.label,
            ),
            activate=partial(
                _source_request, context, roll_state=roll_state, hook_id=hook_id, reroll_source=item
            ),
        )
        for item in sources
    )


def _source_request(
    context: BattleRoundStartRequestContext,
    *,
    roll_state: DiceRollState,
    hook_id: str,
    reroll_source: BlessingsRerollSource,
) -> DecisionRequest | None:
    template = component_request(
        decisions=context.decisions,
        roll_state=roll_state,
        hook_id=hook_id,
        reroll_source=reroll_source,
        decision_type=SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
        request_id="blessings-reroll:template",
    )
    return (
        None
        if template is None
        else replace(template, request_id=context.state.next_decision_request_id())
    )


def additional_roll_request(
    *,
    state: GameState,
    decisions: DecisionController,
    roll_state: DiceRollState,
    hook_id: str,
    decision_type: str,
    request_id: str,
    binding: dict[str, JsonValue],
    order_binding: dict[str, JsonValue],
) -> DecisionRequest | None:
    """Offer the remaining reroll sources on an additional Blessings roll."""
    player_id = roll_state.original_result.spec.actor_id
    if player_id is None:
        raise GameLifecycleError("Additional Blessings require an owning player.")
    sources = reroll_sources(state, player_id=player_id)
    requests = {
        item.source_rule_id: template
        for item in sources
        if (
            template := component_request(
                decisions=decisions,
                roll_state=roll_state,
                hook_id=hook_id,
                reroll_source=item,
                decision_type=decision_type,
                request_id=request_id,
                binding=binding,
            )
        )
        is not None
    }
    if len(requests) <= 1:
        return next(iter(requests.values()), None)
    roll_id = roll_state.original_result.roll_id
    chosen = next(
        (
            payload_string(result, "reroll_source_id")
            for decision in reversed(decisions.records)
            if isinstance(result := decision.result.payload, dict)
            and result.get("roll_id") == roll_id
            and result.get("submission_kind") == ORDER_SUBMISSION_KIND
        ),
        None,
    )
    if chosen is not None:
        if chosen not in requests:
            raise GameLifecycleError("Additional Blessings reroll source order drifted.")
        return requests[chosen]
    order_data: dict[str, JsonValue] = {
        **order_binding,
        "roll_id": roll_id,
        "submission_kind": ORDER_SUBMISSION_KIND,
    }
    return DecisionRequest(
        request_id=request_id,
        decision_type=decision_type,
        actor_id=player_id,
        payload=order_data,
        options=tuple(
            DecisionOption(
                option_id=item.source_rule_id,
                label=item.label,
                payload={**order_data, "reroll_source_id": item.source_rule_id},
            )
            for item in sources
            if item.source_rule_id in requests
        ),
    )


def component_request(
    *,
    decisions: DecisionController,
    roll_state: DiceRollState,
    hook_id: str,
    reroll_source: BlessingsRerollSource,
    decision_type: str,
    request_id: str,
    binding: dict[str, JsonValue] | None = None,
) -> DecisionRequest | None:
    spec = roll_state.original_result.spec
    player_id = spec.actor_id
    if player_id is None or spec.roll_type != BLESSINGS_ROLL_TYPE:
        return None
    roll_id = roll_state.original_result.roll_id
    finish, selected = _selection(decisions, roll_id=roll_id, reroll_source=reroll_source)
    if finish:
        return None
    data: dict[str, JsonValue] = {
        **(binding or {}),
        "hook_id": hook_id,
        "submission_kind": SUBMISSION_KIND,
        "roll_id": roll_id,
        "source_rule_id": reroll_source.source_rule_id,
        "current_values": list(roll_state.current_values),
        "selected_indices": list(selected),
        "maximum_reroll_dice": reroll_source.maximum_dice,
    }
    options = [
        DecisionOption(
            option_id=_FINISH,
            label="Reroll selected dice" if selected else "Keep all dice",
            payload={**data, "selection_complete": True},
        )
    ]
    if len(selected) < reroll_source.maximum_dice:
        # Core 01.05.02 applies across all sources for this physical pool.
        already_rerolled = roll_state.rerolled_indices()
        options.extend(
            DecisionOption(
                option_id=f"add-die-{index}",
                label=f"Select die {index + 1} (rolled {value})",
                payload={**data, "added_index": index},
            )
            for index, value in enumerate(roll_state.current_values)
            if index not in selected and index not in already_rerolled
        )
    return DecisionRequest(
        request_id=request_id,
        decision_type=decision_type,
        actor_id=player_id,
        payload=data,
        options=tuple(options),
    )


def apply_result(context: BattleRoundStartResultContext) -> None:
    apply_component_result(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        timing_window="battle_round_start",
    )


def apply_component_result(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
    timing_window: str,
) -> None:
    result.validate_for_request(request)
    data = payload_object(result.payload)
    roll_id = payload_string(data, "roll_id")
    if result.selected_option_id != _FINISH:
        return
    roll = latest_roll_state(decisions=decisions, roll_id=roll_id)
    spec = roll.original_result.spec
    player_id = spec.actor_id
    if player_id is None or player_id != result.actor_id or spec.roll_type != BLESSINGS_ROLL_TYPE:
        raise GameLifecycleError("Blessings reroll no longer matches its native roll.")
    reroll_source = next(
        (
            item
            for item in reroll_sources(state, player_id=player_id)
            if data.get("source_rule_id") == item.source_rule_id
        ),
        None,
    )
    if reroll_source is None:
        raise GameLifecycleError("Blessings reroll source is no longer eligible.")
    finished, indices = _selection(decisions, roll_id=roll_id, reroll_source=reroll_source)
    if not finished:
        raise GameLifecycleError("Blessings reroll finish lacks its decision record.")
    if not indices:
        return
    rng = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    native = rng.build_reroll_request(
        roll,
        request_id=request.request_id,
        permission=RerollPermission(
            source_id=reroll_source.source_rule_id,
            timing_window=timing_window,
            owning_player_id=player_id,
            eligible_roll_type=roll.original_result.spec.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.COMPONENT_SELECTION,
            allowed_component_selections=(indices,),
        ),
    )
    (choice,) = tuple(option for option in native.options if option.option_id != "decline")
    result = DecisionResult.for_request(
        result_id=result.result_id,
        request=native,
        selected_option_id=choice.option_id,
    )
    rng.resolve_reroll(roll, request=native, result=result, record_decision=False)


def _selection(
    decisions: DecisionController, *, roll_id: str, reroll_source: BlessingsRerollSource
) -> tuple[bool, tuple[int, ...]]:
    selected: list[int] = []
    for record in decisions.records:
        payload = record.result.payload
        if (
            not isinstance(payload, dict)
            or payload.get("submission_kind") != SUBMISSION_KIND
            or payload.get("roll_id") != roll_id
            or payload.get("source_rule_id") != reroll_source.source_rule_id
        ):
            continue
        if record.result.selected_option_id == _FINISH:
            return True, tuple(sorted(selected))
        index = payload.get("added_index")
        if type(index) is not int or index in selected:
            raise GameLifecycleError("Blessings reroll repeats or omits a die index.")
        selected.append(index)
        if len(selected) > reroll_source.maximum_dice:
            raise GameLifecycleError("Blessings reroll exceeds its source's dice limit.")
    return False, tuple(sorted(selected))
