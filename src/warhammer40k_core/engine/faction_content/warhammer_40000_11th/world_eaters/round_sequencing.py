from __future__ import annotations

from functools import partial

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battle_round_hooks import (
    SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
    BattleRoundStartRequestContext,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

from . import army_rule as _rules
from . import blessings_reroll, reborn_in_blood, wrathful_presence


def candidates(context: BattleRoundStartRequestContext) -> tuple[TimingRuleCandidate, ...]:
    if type(context) is not BattleRoundStartRequestContext:
        raise GameLifecycleError("Blessings of Khorne requires request context.")
    return tuple(
        TimingRuleCandidate(
            participant=SequencingParticipant(
                participant_id=f"{_rules.HOOK_ID}:{army.player_id}",
                player_id=army.player_id,
                source_rule_id=_rules.SOURCE_RULE_ID,
                requirement=SequencingRequirement.MANDATORY,
            ),
            activate=partial(request_for, context, player_id=army.player_id),
        )
        for army in _rules.world_eaters_armies(context.state)
        if wrathful_presence.available_source(context.state, army=army) is not None
        or (
            not _rules.blessings_selection_recorded_for_player(
                context.state, player_id=army.player_id
            )
            and _rules.round_selection_unit_ids(context.state, army=army)
        )
    )


def request_for(
    context: BattleRoundStartRequestContext, *, player_id: str
) -> DecisionRequest | None:
    if type(context) is not BattleRoundStartRequestContext:
        raise GameLifecycleError("Blessings of Khorne requires request context.")
    for army in _rules.world_eaters_armies(context.state):
        if army.player_id != player_id:
            continue
        wrathful_source = wrathful_presence.available_source(context.state, army=army)
        if wrathful_source is not None:
            return wrathful_presence.mode_request(
                context.state, army=army, unit=wrathful_source, hook_id=_rules.HOOK_ID
            )
        if _rules.blessings_selection_recorded_for_player(context.state, player_id=army.player_id):
            continue
        target_unit_ids = _rules.round_selection_unit_ids(context.state, army=army)
        if not target_unit_ids:
            continue
        bloodshed_points = _rules.bloodshed_points_available(
            context.state, event_log=context.decisions.event_log, player_id=army.player_id
        )
        idols = _placed_idol_models(context.state, army=army)
        # Preserve the Bloodshed slots before adding round-start-only dice.
        dice_count = _rules.BLESSINGS_DICE_COUNT + bloodshed_points + len(idols)
        roll_spec = DiceRollSpec(
            expression=DiceExpression(quantity=dice_count, sides=6),
            reason="Blessings of Khorne roll",
            roll_type=blessings_reroll.BLESSINGS_ROLL_TYPE,
            actor_id=army.player_id,
        )
        roll_state = blessings_reroll.round_start_roll(context, roll_spec=roll_spec)
        reroll_request = blessings_reroll.request(
            context, roll_state=roll_state, hook_id=_rules.HOOK_ID
        )
        if reroll_request is not None:
            return reroll_request
        dice_values = tuple(roll_state.current_values)
        options = _rules.blessings_selection_options(
            player_id=army.player_id,
            battle_round=context.state.battle_round,
            dice_values=dice_values,
            bloodshed_points=bloodshed_points,
        )
        reborn = reborn_in_blood.selection_option(
            state=context.state, army=army, dice_values=dice_values, no_blessing=options[0]
        )
        if reborn is not None:
            options = (*options, reborn)
        return DecisionRequest(
            request_id=context.state.next_decision_request_id(),
            decision_type=SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
            actor_id=army.player_id,
            payload=validate_json_value(
                {
                    "game_id": context.state.game_id,
                    "battle_round": context.state.battle_round,
                    "phase": BattlePhase.COMMAND.value,
                    "faction_id": _rules.WORLD_EATERS_FACTION_ID,
                    "source_rule_id": _rules.SOURCE_RULE_ID,
                    "hook_id": _rules.HOOK_ID,
                    "effect_kind": _rules.BLESSINGS_OF_KHORNE_EFFECT_KIND,
                    "roll_state": roll_state.to_payload(),
                    "dice_values": list(dice_values),
                    "base_dice_count": _rules.BLESSINGS_DICE_COUNT,
                    "bloodshed_points_spent": bloodshed_points,
                    "target_unit_instance_ids": list(target_unit_ids),
                    **({"idol_source_model_ids": list(idols)} if idols else {}),
                    "rules_update_sources": [_rules.UNBRIDLED_BLOODLUST_RULE_UPDATE_SOURCE]
                    if bloodshed_points == 0
                    else [
                        _rules.UNBRIDLED_BLOODLUST_RULE_UPDATE_SOURCE,
                        _rules.ICON_OF_KHORNE_RULE_UPDATE_SOURCE,
                    ],
                }
            ),
            options=options,
        )
    return None


def _placed_idol_models(state: GameState, *, army: ArmyDefinition) -> tuple[str, ...]:
    battlefield = state.battlefield_state
    if battlefield is None:
        return ()
    return tuple(
        sorted(
            model.model_instance_id
            for unit in army.units
            if any(
                ability.ability_id == source.IDOL_OF_BLESSED_BLOOD_ABILITY_ID
                for ability in unit.datasheet_abilities
            )
            for model in unit.own_models
            if model.is_alive
            and battlefield.model_placement_or_none(model.model_instance_id) is not None
        )
    )
