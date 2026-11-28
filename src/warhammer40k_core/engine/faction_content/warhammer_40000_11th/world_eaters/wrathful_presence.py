"""Round-start modes for the source-bound Wrathful Presence datasheet rule."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.battle_round_hooks import (
    SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
    BattleRoundStartResultContext,
)
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
from warhammer40k_core.engine.catalog_scoped_attack_rerolls import is_melee_attack_reroll
from warhammer40k_core.engine.catalog_selectable_ability_mode_runtime import (
    CATALOG_ABILITY_MODE_EFFECT_KIND,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.unit_factory import UnitInstance


MODE_SUBMISSION = "wrathful_presence_mode"


def available_source(state: GameState, *, army: ArmyDefinition) -> UnitInstance | None:
    if active_effect(state, player_id=army.player_id) is not None:
        return None
    for unit in army.units:
        if (
            len(unit.own_models) == 1
            and unit.own_models[0].is_alive
            and any(
                ability.ability_id == source.WRATHFUL_PRESENCE_ABILITY_ID
                and ability.source_id == source.WRATHFUL_PRESENCE_SOURCE_ID
                for ability in unit.datasheet_abilities
            )
        ):
            return unit
    return None


def mode_request(
    state: GameState, *, army: ArmyDefinition, unit: UnitInstance, hook_id: str
) -> DecisionRequest:
    data: dict[str, JsonValue] = {
        "submission_kind": MODE_SUBMISSION,
        "hook_id": hook_id,
        "source_rule_id": source.WRATHFUL_PRESENCE_SOURCE_ID,
        "battle_round": state.battle_round,
        "source_unit_instance_id": unit.unit_instance_id,
        "source_model_instance_id": unit.own_models[0].model_instance_id,
    }
    return DecisionRequest(
        request_id=state.next_decision_request_id(),
        decision_type=SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
        actor_id=army.player_id,
        payload=data,
        options=tuple(
            DecisionOption(
                option_id=mode_id,
                label=mode.label,
                payload={**data, "selected_mode_id": mode_id},
            )
            for mode_id, mode in source.WRATHFUL_PRESENCE_MODES.items()
        ),
    )


def apply_mode(context: BattleRoundStartResultContext, *, army: ArmyDefinition) -> None:
    state = context.state
    context.result.validate_for_request(context.request)
    data = payload_object(context.result.payload)
    unit = available_source(state, army=army)
    if (
        unit is None
        or data.get("source_rule_id") != source.WRATHFUL_PRESENCE_SOURCE_ID
        or data.get("battle_round") != state.battle_round
        or data.get("source_unit_instance_id") != unit.unit_instance_id
        or data.get("source_model_instance_id") != unit.own_models[0].model_instance_id
    ):
        raise GameLifecycleError("Wrathful Presence source or round drifted.")
    mode_id = payload_string(data, "selected_mode_id")
    mode = source.WRATHFUL_PRESENCE_MODES.get(mode_id)
    if mode is None or context.result.selected_option_id != mode_id:
        raise GameLifecycleError("Wrathful Presence mode is no longer available.")
    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=unit.unit_instance_id)
    state.record_persisting_effect(
        PersistingEffect(
            effect_id=f"{context.result.result_id}:wrathful-presence",
            source_rule_id=mode.source_id,
            owner_player_id=army.player_id,
            target_unit_instance_ids=(rules_unit.unit_instance_id,),
            started_battle_round=state.battle_round,
            started_phase=BattlePhaseKind.COMMAND,
            expiration=EffectExpiration.end_battle_round(battle_round=state.battle_round),
            effect_payload={
                **data,
                "effect_kind": CATALOG_ABILITY_MODE_EFFECT_KIND,
                "mode_semantic": mode.semantic,
                "source_rules_unit_instance_id": rules_unit.unit_instance_id,
                "aura_range_inches": mode.aura_range_inches,
            },
        )
    )
    context.decisions.event_log.append(
        "world_eaters_wrathful_presence_selected",
        {**data, "request_id": context.request.request_id, "result_id": context.result.result_id},
    )


def active_effect(state: GameState, *, player_id: str) -> PersistingEffect | None:
    return next(
        (
            effect
            for effect in state.persisting_effects
            if effect.owner_player_id == player_id
            and effect.started_battle_round == state.battle_round
            and isinstance(effect.effect_payload, dict)
            and effect.effect_payload.get("submission_kind") == MODE_SUBMISSION
            and effect.effect_payload.get("source_rule_id") == source.WRATHFUL_PRESENCE_SOURCE_ID
        ),
        None,
    )


def placed_mode_source(state: GameState, *, player_id: str, mode_id: str) -> tuple[str, str] | None:
    effect = active_effect(state, player_id=player_id)
    if effect is None or state.battlefield_state is None:
        return None
    data = payload_object(effect.effect_payload)
    if data.get("selected_mode_id") != mode_id:
        return None
    model_id = payload_string(data, "source_model_instance_id")
    unit_id = payload_string(data, "source_rules_unit_instance_id")
    if state.battlefield_state.model_placement_or_none(model_id) is None:
        return None
    return unit_id, model_id


def driven_reroll(
    context: AttackRerollPermissionContext,
) -> SourceBackedRerollPermissionContext | None:
    kind = context.roll_type.removeprefix("attack_sequence.")
    if (
        not is_melee_attack_reroll(context)
        or kind not in {"hit", "wound"}
        or context.timing_window != context.roll_type
        or context.roll_type != f"attack_sequence.{kind}"
    ):
        return None
    mode = source.WRATHFUL_PRESENCE_MODES[source.DRIVEN_BY_ULTIMATE_RAGE_MODE]
    source_model = placed_mode_source(
        context.state, player_id=context.player_id, mode_id=source.DRIVEN_BY_ULTIMATE_RAGE_MODE
    )
    if source_model is None or mode.aura_range_inches is None:
        return None
    unit_id, model_id = source_model
    attacker = rules_unit_view_by_id(
        state=context.state, unit_instance_id=context.attacking_unit_instance_id
    )
    if (
        attacker.owner_player_id != context.player_id
        or source.WORLD_EATERS_FACTION_KEYWORD not in attacker.faction_keywords
        or not rules_units_within(
            context.state,
            unit_id,
            attacker.unit_instance_id,
            mode.aura_range_inches,
            attacker_model_instance_id=model_id,
        )
    ):
        return None
    return SourceBackedRerollPermissionContext(
        permission=RerollPermission(
            source_id=mode.source_id,
            timing_window=context.timing_window,
            owning_player_id=context.player_id,
            eligible_roll_type=context.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        source_payload={
            "source_unit_instance_id": unit_id,
            "source_model_instance_id": model_id,
            f"conditional_{kind}_reroll": {"reroll_unmodified_values": [1]},
        },
    )
