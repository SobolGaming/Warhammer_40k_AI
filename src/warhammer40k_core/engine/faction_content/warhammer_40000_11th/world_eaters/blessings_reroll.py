"""Select Blessings dice before exposing any replacements."""

from __future__ import annotations

from dataclasses import dataclass

from warhammer40k_core.core.dice import (
    DiceRollSpec,
    DiceRollState,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.engine.battle_round_hooks import (
    SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
    BattleRoundStartRequestContext,
    BattleRoundStartResultContext,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_model
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_favoured_of_khorne_v995 as favoured,
)

from .wrathful_presence import placed_mode_source

SUBMISSION_KIND = "blessings_pool_reroll"
BLESSINGS_ROLL_TYPE = "world_eaters_blessings_of_khorne"
_PREPARED = "world_eaters_blessings_reroll_prepared"
_FINISH = "finish"


@dataclass(frozen=True, slots=True)
class BlessingsRerollSource:
    source_rule_id: str
    maximum_dice: int


def _reroll_source(state: GameState, *, player_id: str) -> BlessingsRerollSource | None:
    army = state.army_definition_for_player(player_id)
    board = state.battlefield_state
    if army is None or board is None:
        return None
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
    if has_favour and has_favoured_bearer:
        raise GameLifecycleError(
            "Combined Favoured of Khorne and Blood God's Favour rerolls are unsupported."
        )
    if has_favoured_bearer:
        return BlessingsRerollSource(favoured.SOURCE_ID, favoured.MAX_REROLL_DICE)
    if has_favour:
        return BlessingsRerollSource(
            source.WRATHFUL_PRESENCE_MODES[source.BLOOD_GODS_FAVOUR_MODE].source_id,
            source.BLOOD_GODS_FAVOUR_MAX_REROLL_DICE,
        )
    return None


def round_start_roll(
    context: BattleRoundStartRequestContext, *, roll_spec: DiceRollSpec
) -> DiceRollState:
    decisions = context.decisions
    rng = DiceRollManager(context.state.private_rng_seed, event_log=decisions.event_log)
    player_id = roll_spec.actor_id
    if player_id is None:
        raise GameLifecycleError("Blessings roll requires an owning player.")
    reroll_source = _reroll_source(context.state, player_id=player_id)
    if reroll_source is None:
        return rng.roll(roll_spec)
    # Resume the single native round-start producer. Selection and resolution
    # below follow the returned roll ID independently of this producer.
    for event in reversed(decisions.event_log.records):
        if event.event_type != _PREPARED:
            continue
        data = payload_object(event.payload)
        if (
            data.get("player_id") != player_id
            or data.get("battle_round") != context.state.battle_round
        ):
            continue
        roll = latest_roll_state(decisions=decisions, roll_id=payload_string(data, "roll_id"))
        if (
            roll.original_result.spec != roll_spec
            or data.get("source_rule_id") != reroll_source.source_rule_id
        ):
            raise GameLifecycleError("Blessings reroll pool no longer matches the native roll.")
        return roll
    roll = rng.roll(roll_spec)
    decisions.event_log.append(
        _PREPARED,
        {
            "battle_round": context.state.battle_round,
            "player_id": player_id,
            "roll_id": roll.original_result.roll_id,
            "source_rule_id": reroll_source.source_rule_id,
        },
    )
    return roll


def request(
    context: BattleRoundStartRequestContext, *, roll_state: DiceRollState, hook_id: str
) -> DecisionRequest | None:
    spec = roll_state.original_result.spec
    player_id = spec.actor_id
    if player_id is None or spec.roll_type != BLESSINGS_ROLL_TYPE:
        return None
    reroll_source = _reroll_source(context.state, player_id=player_id)
    if reroll_source is None:
        return None
    roll_id = roll_state.original_result.roll_id
    finish, selected = _selection(context, roll_id=roll_id, reroll_source=reroll_source)
    if finish:
        return None
    data: dict[str, JsonValue] = {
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
        request_id=context.state.next_decision_request_id(),
        decision_type=SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
        actor_id=player_id,
        payload=data,
        options=tuple(options),
    )


def apply_result(context: BattleRoundStartResultContext) -> None:
    context.result.validate_for_request(context.request)
    data = payload_object(context.result.payload)
    roll_id = payload_string(data, "roll_id")
    if context.result.selected_option_id != _FINISH:
        return
    request_context = BattleRoundStartRequestContext(
        state=context.state, decisions=context.decisions
    )
    roll = latest_roll_state(decisions=context.decisions, roll_id=roll_id)
    spec = roll.original_result.spec
    player_id = spec.actor_id
    if (
        player_id is None
        or player_id != context.result.actor_id
        or spec.roll_type != BLESSINGS_ROLL_TYPE
    ):
        raise GameLifecycleError("Blessings reroll no longer matches its native roll.")
    reroll_source = _reroll_source(context.state, player_id=player_id)
    if reroll_source is None or data.get("source_rule_id") != reroll_source.source_rule_id:
        raise GameLifecycleError("Blessings reroll source is no longer eligible.")
    _finished, indices = _selection(request_context, roll_id=roll_id, reroll_source=reroll_source)
    if not indices:
        return
    rng = DiceRollManager(context.state.private_rng_seed, event_log=context.decisions.event_log)
    native = rng.build_reroll_request(
        roll,
        request_id=context.request.request_id,
        permission=RerollPermission(
            source_id=reroll_source.source_rule_id,
            timing_window="battle_round_start",
            owning_player_id=player_id,
            eligible_roll_type=roll.original_result.spec.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.COMPONENT_SELECTION,
            allowed_component_selections=(indices,),
        ),
    )
    (choice,) = tuple(option for option in native.options if option.option_id != "decline")
    result = DecisionResult.for_request(
        result_id=context.result.result_id,
        request=native,
        selected_option_id=choice.option_id,
    )
    rng.resolve_reroll(roll, request=native, result=result, record_decision=False)


def _selection(
    context: BattleRoundStartRequestContext, *, roll_id: str, reroll_source: BlessingsRerollSource
) -> tuple[bool, tuple[int, ...]]:
    selected: list[int] = []
    for record in context.decisions.records:
        payload = record.result.payload
        if (
            not isinstance(payload, dict)
            or payload.get("submission_kind") != SUBMISSION_KIND
            or payload.get("roll_id") != roll_id
        ):
            continue
        if payload.get("source_rule_id") != reroll_source.source_rule_id:
            raise GameLifecycleError("Blessings reroll history has a different source.")
        if record.result.selected_option_id == _FINISH:
            return True, tuple(sorted(selected))
        index = payload.get("added_index")
        if type(index) is not int or index in selected:
            raise GameLifecycleError("Blessings reroll repeats or omits a die index.")
        selected.append(index)
        if len(selected) > reroll_source.maximum_dice:
            raise GameLifecycleError("Blessings reroll exceeds its source's dice limit.")
    return False, tuple(sorted(selected))
