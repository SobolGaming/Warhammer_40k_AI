from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations
from typing import TYPE_CHECKING

from warhammer40k_core.core.datasheet import CatalogAbilitySourceKind
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm, RollModifier
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
    WeaponProfile,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battle_round_hooks import (
    SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
    BattleRoundStartHookBinding,
    BattleRoundStartRequestContext,
    BattleRoundStartResultContext,
)
from warhammer40k_core.engine.damage_allocation import (
    DestructionReactionKind,
    DestructionReactionSource,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    EffectExpirationKind,
    PersistingEffect,
)
from warhammer40k_core.engine.enhancement_bearers import (
    assigned_enhancement_bearer_model_ids,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.event_log import EventLog, JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.common import (
    payload_object as _payload_object,
)
from warhammer40k_core.engine.faction_content.common import (
    payload_string as _payload_string,
)
from warhammer40k_core.engine.faction_content.common import (
    payload_string_tuple as _payload_string_list,
)
from warhammer40k_core.engine.fight_activation_abilities import (
    FIGHT_ACTIVATION_MOVEMENT_DISTANCE_EFFECT_KIND,
    FightActivationAbilityContext,
    FightActivationAbilityHookBinding,
    FightActivationAbilityOption,
)
from warhammer40k_core.engine.generic_rule_effect_payloads import (
    generic_rule_effect_payload_grants_ability,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_effects import (
    rules_unit_effect_applications_from_inventory,
)
from warhammer40k_core.engine.rules_units import (
    RulesUnitView,
    rules_unit_view_by_id,
    rules_unit_views_from_armies,
)
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    ChargeRollModifierBinding,
    ChargeRollModifierContext,
    MovementBudgetModifierBinding,
    MovementBudgetModifierContext,
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_destroyed_hooks import (
    model_restoration_events_for_event_log_interval,
    unit_destruction_completion_events_for_interval,
)
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_vessels_enhancements_2026_09 as enhancement_source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:army_rule:scaffold"
HOOK_ID = "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne"
RAGE_FUELLED_INVIGORATION_HOOK_ID = f"{HOOK_ID}:rage_fuelled_invigoration"
TOTAL_CARNAGE_HOOK_ID = f"{HOOK_ID}:total_carnage"
SOURCE_RULE_ID = "phase17f:phase17e:world-eaters:army-rule"
BLESSINGS_OF_KHORNE_SOURCE_ABILITY_ID = "000008428"
_BLESSINGS_APP_SOURCE = "faction-app:world-eaters:army-rules"
_DISCIPLE_SOURCE = (
    "gw-11e-mfm-2026-12:faction:world-eaters:detachment:khorne-daemonkin:"
    "enhancement:disciple-of-khorne"
)
_DISCIPLE_LEADER_SOURCE = f"{_DISCIPLE_SOURCE}:leader"
WORLD_EATERS_FACTION_ID = "world-eaters"
WORLD_EATERS_FACTION_KEYWORD = "WORLD EATERS"
BLESSINGS_OF_KHORNE_EFFECT_KIND = "world_eaters_blessings_of_khorne"
BLESSINGS_OF_KHORNE_ABILITY_ID = "blessings_of_khorne"
ICON_OF_KHORNE_RULE_UPDATE_SOURCE = (
    "warhammer_40000_11th:world_eaters:faction_pack:rules_updates:icon_of_khorne"
)
UNBRIDLED_BLOODLUST_RULE_UPDATE_SOURCE = (
    "warhammer_40000_11th:world_eaters:faction_pack:rules_updates:unbridled_bloodlust"
)
BLESSINGS_DICE_COUNT = 8
ADDITIONAL_BLESSINGS_ROLLED_EVENT = "world_eaters_additional_blessings_rolled"
PHASE_BLESSING_SELECTED_EVENT = "world_eaters_phase_blessing_selected"
MAX_BLESSINGS_PER_ROLL = 2
TOTAL_CARNAGE_TRIGGER_THRESHOLD = 4
UNBRIDLED_BLOODLUST_CHARGE_MODIFIER_ID = f"{HOOK_ID}:unbridled_bloodlust:charge_roll"


class BlessingOfKhorne(StrEnum):
    UNBRIDLED_BLOODLUST = "unbridled_bloodlust"
    RAGE_FUELLED_INVIGORATION = "rage_fuelled_invigoration"
    TOTAL_CARNAGE = "total_carnage"
    MARTIAL_EXCELLENCE = "martial_excellence"
    WARP_BLADES = "warp_blades"
    DECAPITATING_STRIKES = "decapitating_strikes"


@dataclass(frozen=True, slots=True)
class DiceRecipe:
    count: int
    min_value: int

    def __post_init__(self) -> None:
        if type(self.count) is not int or self.count < 1:
            raise GameLifecycleError("Blessings of Khorne dice recipe count must be positive.")
        if type(self.min_value) is not int or not 1 <= self.min_value <= 6:
            raise GameLifecycleError("Blessings of Khorne dice recipe min_value must be 1-6.")


@dataclass(frozen=True, slots=True)
class BlessingDefinition:
    blessing: BlessingOfKhorne
    label: str
    recipes: tuple[DiceRecipe, ...]
    effect_summary: str

    def __post_init__(self) -> None:
        if type(self.blessing) is not BlessingOfKhorne:
            raise GameLifecycleError("Blessings of Khorne definition blessing drift.")
        if type(self.label) is not str or not self.label.strip():
            raise GameLifecycleError("Blessings of Khorne definition label must be non-empty.")
        if type(self.recipes) is not tuple or not self.recipes:
            raise GameLifecycleError("Blessings of Khorne definition requires recipes.")
        for recipe in self.recipes:
            if type(recipe) is not DiceRecipe:
                raise GameLifecycleError("Blessings of Khorne recipes must be DiceRecipe.")
        if type(self.effect_summary) is not str or not self.effect_summary.strip():
            raise GameLifecycleError("Blessings of Khorne effect summary must be non-empty.")


BLESSING_DEFINITIONS: tuple[BlessingDefinition, ...] = (
    BlessingDefinition(
        blessing=BlessingOfKhorne.UNBRIDLED_BLOODLUST,
        label="Unbridled Bloodlust",
        recipes=(DiceRecipe(count=2, min_value=1),),
        effect_summary="This unit has +1 to charge rolls.",
    ),
    BlessingDefinition(
        blessing=BlessingOfKhorne.RAGE_FUELLED_INVIGORATION,
        label="Rage-fuelled Invigoration",
        recipes=(DiceRecipe(count=2, min_value=2),),
        effect_summary='Pile-in and Consolidation moves can be up to 6".',
    ),
    BlessingDefinition(
        blessing=BlessingOfKhorne.TOTAL_CARNAGE,
        label="Total Carnage",
        recipes=(DiceRecipe(count=2, min_value=3),),
        effect_summary="Destroyed-by-melee models can fight on death on a 4+.",
    ),
    BlessingDefinition(
        blessing=BlessingOfKhorne.MARTIAL_EXCELLENCE,
        label="Martial Excellence",
        recipes=(DiceRecipe(count=2, min_value=4), DiceRecipe(count=3, min_value=1)),
        effect_summary="Melee weapons have Sustained Hits 1.",
    ),
    BlessingDefinition(
        blessing=BlessingOfKhorne.WARP_BLADES,
        label="Warp Blades",
        recipes=(DiceRecipe(count=2, min_value=5), DiceRecipe(count=3, min_value=2)),
        effect_summary="Melee weapons have Lethal Hits.",
    ),
    BlessingDefinition(
        blessing=BlessingOfKhorne.DECAPITATING_STRIKES,
        label="Decapitating Strikes",
        recipes=(DiceRecipe(count=2, min_value=6), DiceRecipe(count=3, min_value=3)),
        effect_summary="Melee attacks that target Infantry have Devastating Wounds.",
    ),
)
_DEFINITIONS_BY_BLESSING = {definition.blessing: definition for definition in BLESSING_DEFINITIONS}


def _leading_move_modifier(context: MovementBudgetModifierContext) -> tuple[ModifierTerm, ...]:
    """Set the formation's Move before other movement and Advance adjustments."""
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_december_v1008 as december,
    )

    if not any(
        context.unit_instance_id == formation.attached_unit_instance_id
        or context.unit_instance_id in formation.component_unit_instance_ids
        for army in context.state.army_definitions
        for formation in army.attached_units
    ):
        return ()
    view = rules_unit_view_by_id(state=context.state, unit_instance_id=context.unit_instance_id)
    if (
        view.is_attached_rules_unit
        and any(c.role == "bodyguard" for c in view.living_components)
        and any(
            c.role == "leader"
            and c.unit.datasheet_id == december.WORLD_EATERS_MOUNTED_LORD_ID
            and december.AGGRESSIVE_ADVANCE in c.unit.datasheet_abilities
            for c in view.living_components
        )
        and any(m.model_instance_id == context.model_instance_id for m in view.alive_models())
    ):
        return (ModifierTerm(ModifierOperation.SET, december.AGGRESSIVE_ADVANCE_MOVE),)
    return ()


def _activation_melee_reach(
    context: FightActivationAbilityContext,
) -> FightActivationAbilityOption | None:
    """Grant proximity for this selection only. The melee resolver checks both ranges."""
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_december_v1008 as december,
    )

    view = rules_unit_view_by_id(state=context.state, unit_instance_id=context.unit_instance_id)
    ability = december.CRUSH_ALL
    if (
        context.state.current_battle_phase is not BattlePhase.FIGHT
        or view.owner_player_id != context.player_id
        or not any(
            c.unit.datasheet_id == december.WORLD_EATERS_MOUNTED_LORD_ID
            and ability in c.unit.datasheet_abilities
            for c in view.living_components
        )
    ):
        return None
    return FightActivationAbilityOption(
        hook_id=ability.ability_id,
        source_id=ability.source_id,
        ability_id=ability.ability_id,
        enhancement_id=ability.ability_id,
        model_proximity_inches=december.CRUSH_DISTANCE_INCHES,
        replay_payload={
            "source_rule_id": ability.source_id,
            "ability_id": ability.ability_id,
            "unit_instance_id": view.unit_instance_id,
            "model_proximity_inches": december.CRUSH_DISTANCE_INCHES,
        },
    )


def runtime_contribution() -> RuntimeContentContribution:
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_december_v1008 as december,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_faction_pack_2026_09 as wrathful_source,
    )

    from . import blessings_reroll, wrathful_presence

    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        battle_round_start_hook_bindings=(
            BattleRoundStartHookBinding(
                hook_id=HOOK_ID,
                source_id=SOURCE_RULE_ID,
                request_handler=blessings_selection_request,
                candidate_handler=round_sequencing_candidates,
                continuation_candidate_handler=blessings_reroll.sequencing_candidates,
                result_handler=apply_blessings_selection_result,
            ),
        ),
        attack_reroll_permission_bindings=(
            AttackRerollPermissionBinding(
                modifier_id=f"{wrathful_source.WRATHFUL_PRESENCE_SOURCE_ID}:driven-reroll",
                source_id=wrathful_source.WRATHFUL_PRESENCE_SOURCE_ID,
                handler=wrathful_presence.driven_reroll,
            ),
        ),
        movement_budget_modifier_bindings=(
            MovementBudgetModifierBinding(
                modifier_id=december.AGGRESSIVE_ADVANCE.ability_id + ":move",
                source_id=december.AGGRESSIVE_ADVANCE.source_id,
                handler=_leading_move_modifier,
            ),
        ),
        charge_roll_modifier_bindings=(
            ChargeRollModifierBinding(
                modifier_id=UNBRIDLED_BLOODLUST_CHARGE_MODIFIER_ID,
                source_id=SOURCE_RULE_ID,
                handler=unbridled_bloodlust_charge_roll_modifier,
            ),
        ),
        fight_activation_ability_hook_bindings=(
            FightActivationAbilityHookBinding(
                hook_id=december.CRUSH_ALL.ability_id,
                source_id=december.CRUSH_ALL.source_id,
                handler=_activation_melee_reach,
            ),
            FightActivationAbilityHookBinding(
                hook_id=RAGE_FUELLED_INVIGORATION_HOOK_ID,
                source_id=SOURCE_RULE_ID,
                handler=rage_fuelled_invigoration_option,
            ),
        ),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=f"{HOOK_ID}:weapon-profile-keywords",
                source_id=SOURCE_RULE_ID,
                handler=blessings_weapon_profile_modifier,
            ),
        ),
    )


def blessings_selection_request(context: BattleRoundStartRequestContext) -> DecisionRequest | None:
    from .round_sequencing import candidates, request_for

    available = candidates(context)
    if not available:
        return None
    player_id = available[0].participant.player_id
    if player_id is None:
        raise GameLifecycleError("Blessings require an owning player.")
    return request_for(context, player_id=player_id)


def apply_blessings_selection_result(context: BattleRoundStartResultContext) -> bool:
    if type(context) is not BattleRoundStartResultContext:
        raise GameLifecycleError("Blessings of Khorne requires result context.")
    if context.request.decision_type != SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE:
        return False
    request_payload = _payload_object(context.request.payload)
    if request_payload.get("hook_id") != HOOK_ID:
        return False
    result = context.result
    if result.actor_id is None:
        raise GameLifecycleError("Blessings of Khorne selection requires an actor.")
    player_id = result.actor_id
    army = _world_eaters_army_for_player(context.state, player_id=player_id)
    if army is None:
        raise GameLifecycleError("Blessings of Khorne actor does not own World Eaters.")
    from . import blessings_reroll, wrathful_presence

    if request_payload.get("submission_kind") == wrathful_presence.MODE_SUBMISSION:
        wrathful_presence.apply_mode(context, army=army)
        return True
    if request_payload.get("submission_kind") == blessings_reroll.SUBMISSION_KIND:
        blessings_reroll.apply_result(context)
        return True
    if blessings_selection_recorded_for_player(context.state, player_id=player_id):
        raise GameLifecycleError("Blessings of Khorne is already recorded for this round.")
    payload = _payload_object(result.payload)
    blessings = tuple(
        _blessing_from_token(token)
        for token in _payload_string_list(payload, key="selected_blessing_ids")
    )
    target_unit_ids = round_selection_unit_ids(context.state, army=army)
    if not target_unit_ids:
        raise GameLifecycleError("Blessings of Khorne selection has no eligible units.")
    effect = PersistingEffect(
        effect_id=(
            f"{HOOK_ID}:{player_id}:round-{context.state.battle_round:02d}:active-blessings"
        ),
        source_rule_id=SOURCE_RULE_ID,
        owner_player_id=player_id,
        target_unit_instance_ids=target_unit_ids,
        started_battle_round=context.state.battle_round,
        started_phase=BattlePhaseKind.COMMAND,
        expiration=EffectExpiration.end_battle_round(battle_round=context.state.battle_round),
        effect_payload=validate_json_value(
            {
                "effect_kind": BLESSINGS_OF_KHORNE_EFFECT_KIND,
                "battle_round": context.state.battle_round,
                "phase": BattlePhase.COMMAND.value,
                "player_id": player_id,
                "faction_id": WORLD_EATERS_FACTION_ID,
                "source_rule_id": SOURCE_RULE_ID,
                "hook_id": HOOK_ID,
                "selected_blessing_ids": [blessing.value for blessing in blessings],
                "selected_blessing_labels": [_DEFINITIONS_BY_BLESSING[b].label for b in blessings],
                "selected_option_id": result.selected_option_id,
                "request_id": context.request.request_id,
                "result_id": result.result_id,
                "dice_values": _payload_int_list(payload, key="dice_values"),
                "consumed_dice_by_blessing_id": _payload_index_mapping(
                    payload,
                    key="consumed_dice_by_blessing_id",
                ),
                "bloodshed_points_spent": _payload_non_negative_int(
                    payload,
                    key="bloodshed_points_spent",
                ),
                "rules_update_sources": _payload_string_list(
                    payload,
                    key="rules_update_sources",
                ),
            }
        ),
    )
    from .reborn_in_blood import OPTION_ID, apply_selection

    if result.selected_option_id == OPTION_ID:
        apply_selection(context, army=army)
    context.state.record_persisting_effect(effect)
    _record_blessing_consumers(state=context.state, army=army, effect=effect, blessings=blessings)
    context.decisions.event_log.append(
        "world_eaters_blessings_of_khorne_selected",
        {
            "game_id": context.state.game_id,
            "battle_round": context.state.battle_round,
            "phase": BattlePhase.COMMAND.value,
            "player_id": player_id,
            "source_rule_id": SOURCE_RULE_ID,
            "hook_id": HOOK_ID,
            "selected_blessing_ids": [blessing.value for blessing in blessings],
            "bloodshed_points_spent": _payload_non_negative_int(
                payload,
                key="bloodshed_points_spent",
            ),
            "persisting_effect": effect.to_payload(),
        },
    )
    return True


def record_additional_blessing(
    state: GameState,
    *,
    player_id: str,
    source_id: str,
    effect_id: str,
    roll_id: str,
    result_id: str,
    selection: JsonValue,
    phase_target_unit_ids: tuple[str, ...] | None = None,
) -> PersistingEffect:
    army = _world_eaters_army_for_player(state, player_id=player_id)
    if army is None or state.current_battle_phase is not BattlePhase.FIGHT:
        raise GameLifecycleError("Additional Blessings require a World Eaters army in Fight.")
    payload = _payload_object(selection)
    blessings = tuple(
        _blessing_from_token(token)
        for token in _payload_string_list(payload, key="selected_blessing_ids")
    )
    if len(blessings) != 1 or blessings[0] in active_blessings_for_player(
        state, player_id=player_id
    ):
        raise GameLifecycleError("Additional Blessings require one new Blessing.")
    if phase_target_unit_ids is None:
        targets = round_selection_unit_ids(state, army=army)
        expiration = EffectExpiration.end_battle_round(battle_round=state.battle_round)
    else:
        active_player_id = state.active_player_id
        if active_player_id is None or not phase_target_unit_ids:
            raise GameLifecycleError("Phase Blessings require recipients and a Fight turn.")
        targets = phase_target_unit_ids
        expiration = EffectExpiration.end_phase(
            battle_round=state.battle_round,
            phase=BattlePhaseKind.FIGHT,
            player_id=active_player_id,
        )
    effect = PersistingEffect(
        effect_id=effect_id,
        source_rule_id=SOURCE_RULE_ID,
        owner_player_id=player_id,
        target_unit_instance_ids=targets,
        started_battle_round=state.battle_round,
        started_phase=BattlePhaseKind.FIGHT,
        expiration=expiration,
        effect_payload={
            **payload,
            "activation_source_id": source_id,
            "roll_id": roll_id,
            "result_id": result_id,
        },
    )
    state.record_persisting_effect(effect)
    _record_blessing_consumers(state=state, army=army, effect=effect, blessings=blessings)
    return effect


def _record_blessing_consumers(
    *,
    state: GameState,
    army: ArmyDefinition,
    effect: PersistingEffect,
    blessings: tuple[BlessingOfKhorne, ...],
) -> None:
    if BlessingOfKhorne.RAGE_FUELLED_INVIGORATION in blessings:
        state.record_persisting_effect(
            PersistingEffect(
                effect_id=f"{effect.effect_id}:rage-fuelled-movement",
                source_rule_id=SOURCE_RULE_ID,
                owner_player_id=army.player_id,
                target_unit_instance_ids=effect.target_unit_instance_ids,
                started_battle_round=effect.started_battle_round,
                started_phase=effect.started_phase,
                expiration=effect.expiration,
                effect_payload={
                    "effect_kind": FIGHT_ACTIVATION_MOVEMENT_DISTANCE_EFFECT_KIND,
                    "source_id": SOURCE_RULE_ID,
                    "pile_in_distance_inches": 6.0,
                    "consolidate_distance_inches": 6.0,
                },
            )
        )
    if (
        effect.started_phase is BattlePhaseKind.COMMAND
        or BlessingOfKhorne.TOTAL_CARNAGE in blessings
    ):
        _record_total_carnage_sources(
            state=state,
            army=army,
            selected_for_army=BlessingOfKhorne.TOTAL_CARNAGE in blessings,
            phase_target_unit_ids=(
                effect.target_unit_instance_ids
                if effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
                else None
            ),
        )


def blessings_selection_options(
    *,
    player_id: str,
    battle_round: int,
    dice_values: tuple[int, ...],
    bloodshed_points: int,
    excluded: tuple[BlessingOfKhorne, ...] = (),
    maximum_blessings: int = MAX_BLESSINGS_PER_ROLL,
) -> tuple[DecisionOption, ...]:
    _validate_identifier("player_id", player_id)
    if type(battle_round) is not int or battle_round <= 0:
        raise GameLifecycleError("Blessings of Khorne options require positive battle_round.")
    values = _validate_dice_values(dice_values)
    if type(bloodshed_points) is not int or bloodshed_points < 0:
        raise GameLifecycleError("Blessings of Khorne bloodshed_points must be non-negative.")
    options = [
        _blessing_option(
            player_id=player_id,
            battle_round=battle_round,
            dice_values=values,
            selected=(),
            consumed={},
            bloodshed_points=bloodshed_points,
        )
    ]
    for definition in BLESSING_DEFINITIONS:
        if definition.blessing in excluded:
            continue
        allocation = _first_matching_allocation(values, definition.blessing, used_indices=())
        if allocation is None:
            continue
        options.append(
            _blessing_option(
                player_id=player_id,
                battle_round=battle_round,
                dice_values=values,
                selected=(definition.blessing,),
                consumed={definition.blessing: allocation},
                bloodshed_points=bloodshed_points,
            )
        )
    if maximum_blessings == 1:
        return tuple(options[1:] or options)
    for first, second in combinations(tuple(BlessingOfKhorne), 2):
        pair_consumed = _first_disjoint_pair_allocation(values, first=first, second=second)
        if pair_consumed is None:
            continue
        options.append(
            _blessing_option(
                player_id=player_id,
                battle_round=battle_round,
                dice_values=values,
                selected=(first, second),
                consumed=pair_consumed,
                bloodshed_points=bloodshed_points,
            )
        )
    return tuple(options)


def active_blessings_for_player(
    state: GameState,
    *,
    player_id: str,
) -> tuple[BlessingOfKhorne, ...]:
    _validate_game_state(state)
    requested_player_id = _validate_identifier("player_id", player_id)
    return _blessings_from_effects(
        tuple(
            effect
            for effect in _active_blessings_effects_for_player(state, player_id=requested_player_id)
            if effect.expiration.expiration_kind is EffectExpirationKind.END_BATTLE_ROUND
        )
    )


def _blessings_from_effects(effects: tuple[PersistingEffect, ...]) -> tuple[BlessingOfKhorne, ...]:
    return tuple(
        dict.fromkeys(
            _blessing_from_token(token)
            for effect in effects
            for token in _payload_string_list(
                _payload_object(effect.effect_payload), key="selected_blessing_ids"
            )
        )
    )


def activated_blessings_this_round(
    state: GameState, *, event_log: EventLog, player_id: str
) -> tuple[BlessingOfKhorne, ...]:
    """Include phase activations that have expired during the current round."""
    expired_or_active = (
        _blessing_from_token(token)
        for event in event_log.records
        if event.event_type == PHASE_BLESSING_SELECTED_EVENT
        and (data := _payload_object(event.payload)).get("player_id") == player_id
        and data.get("battle_round") == state.battle_round
        for token in _payload_string_list(data, key="selected_blessing_ids")
    )
    return tuple(
        dict.fromkeys(
            (*active_blessings_for_player(state, player_id=player_id), *expired_or_active)
        )
    )


def blessings_selection_recorded_for_player(
    state: GameState,
    *,
    player_id: str,
) -> bool:
    _validate_game_state(state)
    return any(
        effect.started_phase is BattlePhaseKind.COMMAND
        for effect in _active_blessings_effects_for_player(state, player_id=player_id)
    )


def _active_blessings_effects_for_player(
    state: GameState,
    *,
    player_id: str,
) -> tuple[PersistingEffect, ...]:
    requested_player_id = _validate_identifier("player_id", player_id)
    matching: list[PersistingEffect] = []
    for effect in state.persisting_effects:
        if effect.owner_player_id != requested_player_id:
            continue
        if effect.source_rule_id != SOURCE_RULE_ID:
            continue
        payload = _payload_object(effect.effect_payload)
        if payload.get("effect_kind") != BLESSINGS_OF_KHORNE_EFFECT_KIND:
            continue
        if payload.get("battle_round") != state.battle_round:
            continue
        matching.append(effect)
    if sum(effect.started_phase is BattlePhaseKind.COMMAND for effect in matching) > 1:
        raise GameLifecycleError(
            "Blessings of Khorne lookup found multiple active effects from round start."
        )
    return tuple(matching)


def unit_has_active_blessing(
    state: GameState,
    *,
    unit_instance_id: str,
    blessing: BlessingOfKhorne,
) -> bool:
    _validate_game_state(state)
    requested_blessing = _blessing_from_token(blessing)
    return requested_blessing in active_blessings_for_unit(state, unit_instance_id=unit_instance_id)


def unbridled_bloodlust_charge_roll_modifier(
    context: ChargeRollModifierContext,
) -> tuple[RollModifier, ...]:
    if type(context) is not ChargeRollModifierContext:
        raise GameLifecycleError("Unbridled Bloodlust charge modifier requires context.")
    if not unit_has_active_blessing(
        context.state,
        unit_instance_id=context.unit_instance_id,
        blessing=BlessingOfKhorne.UNBRIDLED_BLOODLUST,
    ):
        return context.current_roll_modifiers
    modifier_id = f"{UNBRIDLED_BLOODLUST_CHARGE_MODIFIER_ID}:{context.unit_instance_id}"
    if any(modifier.modifier_id == modifier_id for modifier in context.current_roll_modifiers):
        return context.current_roll_modifiers
    return (
        *context.current_roll_modifiers,
        RollModifier(
            modifier_id=modifier_id,
            source_id=SOURCE_RULE_ID,
            operand=1,
        ),
    )


def rage_fuelled_invigoration_option(
    context: FightActivationAbilityContext,
) -> FightActivationAbilityOption | None:
    if type(context) is not FightActivationAbilityContext:
        raise GameLifecycleError("Rage-fuelled Invigoration requires fight activation context.")
    if not unit_has_active_blessing(
        context.state,
        unit_instance_id=context.unit_instance_id,
        blessing=BlessingOfKhorne.RAGE_FUELLED_INVIGORATION,
    ):
        return None
    return FightActivationAbilityOption(
        hook_id=RAGE_FUELLED_INVIGORATION_HOOK_ID,
        source_id=SOURCE_RULE_ID,
        ability_id=BlessingOfKhorne.RAGE_FUELLED_INVIGORATION.value,
        enhancement_id=BLESSINGS_OF_KHORNE_ABILITY_ID,
        effect_kind=FIGHT_ACTIVATION_MOVEMENT_DISTANCE_EFFECT_KIND,
        pile_in_distance_inches=6.0,
        consolidate_distance_inches=6.0,
        replay_payload={
            "effect_kind": BLESSINGS_OF_KHORNE_EFFECT_KIND,
            "blessing_id": BlessingOfKhorne.RAGE_FUELLED_INVIGORATION.value,
            "unit_instance_id": context.unit_instance_id,
            "pile_in_distance_inches": 6.0,
            "consolidate_distance_inches": 6.0,
        },
        decision_effect_payload={
            "effect_kind": BLESSINGS_OF_KHORNE_EFFECT_KIND,
            "blessing_id": BlessingOfKhorne.RAGE_FUELLED_INVIGORATION.value,
            "source_rule_id": SOURCE_RULE_ID,
        },
    )


def blessings_weapon_profile_modifier(
    context: WeaponProfileModifierContext,
) -> WeaponProfile:
    if type(context) is not WeaponProfileModifierContext:
        raise GameLifecycleError("Blessings weapon profile modifier requires context.")
    if context.source_phase is not BattlePhase.FIGHT:
        return context.weapon_profile
    if context.weapon_profile.range_profile.kind is not RangeProfileKind.MELEE:
        return context.weapon_profile
    blessings = set(
        active_blessings_for_unit(
            context.state,
            unit_instance_id=context.attacking_unit_instance_id,
        )
    )
    if not blessings:
        return context.weapon_profile
    profile = context.weapon_profile
    if BlessingOfKhorne.MARTIAL_EXCELLENCE in blessings:
        profile = _profile_with_keyword_and_ability(
            profile,
            keyword=WeaponKeyword.SUSTAINED_HITS,
            ability=AbilityDescriptor.sustained_hits(1),
        )
    if BlessingOfKhorne.WARP_BLADES in blessings:
        profile = _profile_with_keyword_and_ability(
            profile,
            keyword=WeaponKeyword.LETHAL_HITS,
            ability=AbilityDescriptor.lethal_hits(),
        )
    if BlessingOfKhorne.DECAPITATING_STRIKES in blessings and _target_unit_has_keyword(
        context.state,
        unit_instance_id=context.target_unit_instance_id,
        keyword="INFANTRY",
    ):
        profile = _profile_with_keyword_and_ability(
            profile,
            keyword=WeaponKeyword.DEVASTATING_WOUNDS,
            ability=AbilityDescriptor.devastating_wounds(),
        )
    return profile


def active_blessings_for_unit(
    state: GameState,
    *,
    unit_instance_id: str,
) -> tuple[BlessingOfKhorne, ...]:
    _validate_game_state(state)
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    army = _world_eaters_army_for_player(state, player_id=unit.owner_player_id)
    if not rules_unit_has_blessings(unit, army):
        return ()
    overlays = _archslaughterer_grants(state, player_id=unit.owner_player_id)
    if overlays and rules_unit_effect_applications_from_inventory(
        armies=tuple(state.army_definitions), effects=overlays, rules_unit=unit
    ):
        return tuple(BlessingOfKhorne)
    matching = _active_blessings_effects_for_player(state, player_id=unit.owner_player_id)
    round_effects = tuple(
        effect
        for effect in matching
        if effect.expiration.expiration_kind is EffectExpirationKind.END_BATTLE_ROUND
    )
    phase_effects = tuple(
        effect
        for effect in matching
        if effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
    )
    applications = (
        rules_unit_effect_applications_from_inventory(
            armies=tuple(state.army_definitions), effects=phase_effects, rules_unit=unit
        )
        if phase_effects
        else ()
    )
    return _blessings_from_effects((*round_effects, *(item.effect for item in applications)))


def _archslaughterer_grants(state: GameState, *, player_id: str) -> tuple[PersistingEffect, ...]:
    return tuple(
        effect
        for effect in state.persisting_effects
        if effect.owner_player_id == player_id
        and effect.source_rule_id == enhancement_source.ARCHSLAUGHTERER_SOURCE_ID
        and generic_rule_effect_payload_grants_ability(
            _payload_object(effect.effect_payload),
            ability=enhancement_source.ARCHSLAUGHTERER_BLESSING_GRANT,
        )
    )


def bloodshed_points_available(
    state: GameState,
    *,
    event_log: EventLog,
    player_id: str,
) -> int:
    _validate_game_state(state)
    if type(event_log) is not EventLog:
        raise GameLifecycleError("Bloodshed point calculation requires EventLog.")
    requested_player_id = _validate_identifier("player_id", player_id)
    if _world_eaters_army_for_player(state, player_id=requested_player_id) is None:
        return 0
    if state.battlefield_state is None:
        return 0
    start_index = _last_blessings_selection_event_index(
        state,
        event_log=event_log,
        player_id=requested_player_id,
    )
    interval_events = _model_destroyed_events_after_index(
        state,
        event_log=event_log,
        start_index=start_index,
    )
    completion_events = _unit_destruction_completion_events(
        state,
        event_log=event_log,
        start_index=start_index,
        interval_events=interval_events,
    )
    points = 0
    for completion in completion_events:
        payload = completion.payload
        attribution = ModelDestructionAttribution.from_model_destroyed_payload(payload)
        if attribution.destroying_player_id != requested_player_id:
            continue
        attacking_unit_id = attribution.source_rules_unit_instance_id
        if attacking_unit_id is None:
            continue
        target_unit_id = _payload_string(payload, key="target_unit_instance_id")
        if _unit_owner_player_id(state, unit_instance_id=target_unit_id) == requested_player_id:
            continue
        if any(
            _unit_contains_icon_of_khorne_at_event(
                state=state,
                unit=component,
                completion_event_order=completion.event_order,
                interval_events=interval_events,
            )
            for component in (
                item.unit
                for item in rules_unit_view_by_id(
                    state=state, unit_instance_id=attacking_unit_id
                ).components
            )
        ):
            points += 1
    return points


def _record_total_carnage_sources(
    *,
    state: GameState,
    army: ArmyDefinition,
    selected_for_army: bool,
    phase_target_unit_ids: tuple[str, ...] | None = None,
) -> None:
    bearers = assigned_enhancement_bearer_model_ids(
        army, enhancement_id=enhancement_source.ARCHSLAUGHTERER_ID
    )
    overlays = _archslaughterer_grants(state, player_id=army.player_id)
    if not selected_for_army and not bearers and not overlays:
        return
    eligible_ids = set(eligible_blessings_unit_ids_for_army(army))
    for unit in rules_unit_views_from_armies(armies=(army,)):
        if unit.unit_instance_id not in eligible_ids or (
            phase_target_unit_ids is not None and unit.unit_instance_id not in phase_target_unit_ids
        ):
            continue
        # A bodyguard can return after this round's Blessings have been selected.
        models = unit.own_models
        archslaughterer_unit = any(
            model.is_alive and model.model_instance_id in bearers for model in models
        ) or (
            bool(overlays)
            and bool(
                rules_unit_effect_applications_from_inventory(
                    armies=(army,), effects=overlays, rules_unit=unit
                )
            )
        )
        if not selected_for_army and not archslaughterer_unit:
            continue
        for model in models:
            existing = tuple(
                source
                for source in state.destruction_reaction_sources_by_model_id.get(
                    model.model_instance_id, ()
                )
                if not source.source_id.startswith(TOTAL_CARNAGE_HOOK_ID)
            )
            source = DestructionReactionSource(
                source_id=(
                    f"{TOTAL_CARNAGE_HOOK_ID}:{army.player_id}:"
                    f"round-{state.battle_round:02d}:{model.model_instance_id}"
                ),
                reaction_kind=DestructionReactionKind.FIGHT_ON_DEATH,
                source_rule_id=SOURCE_RULE_ID,
                optional=True,
                payload={
                    "effect_kind": BLESSINGS_OF_KHORNE_EFFECT_KIND,
                    "blessing_id": BlessingOfKhorne.TOTAL_CARNAGE.value,
                    "trigger_roll_threshold": TOTAL_CARNAGE_TRIGGER_THRESHOLD,
                    "trigger_roll_type": "world_eaters_total_carnage",
                    "requires_destroyed_by_melee_attack": True,
                    "requires_not_fought_this_phase": True,
                    "battle_round": state.battle_round,
                    "player_id": army.player_id,
                    "unit_instance_id": unit.unit_instance_id,
                    "model_instance_id": model.model_instance_id,
                    "requires_active_persisting_effect": {
                        "effect_kind": BLESSINGS_OF_KHORNE_EFFECT_KIND,
                        "source_rule_id": SOURCE_RULE_ID,
                        "owner_player_id": army.player_id,
                        "target_unit_instance_id": unit.unit_instance_id,
                        "battle_round": state.battle_round,
                        "selected_blessing_id": BlessingOfKhorne.TOTAL_CARNAGE.value,
                        **(
                            {
                                "alternative_granted_ability": {
                                    "source_rule_id": enhancement_source.ARCHSLAUGHTERER_SOURCE_ID,
                                    "ability": enhancement_source.ARCHSLAUGHTERER_BLESSING_GRANT,
                                }
                            }
                            if archslaughterer_unit
                            else {}
                        ),
                    },
                },
            )
            state.record_model_destruction_reaction_sources(
                model_instance_id=model.model_instance_id,
                sources=(*existing, source),
            )


def _profile_with_keyword_and_ability(
    profile: WeaponProfile,
    *,
    keyword: WeaponKeyword,
    ability: AbilityDescriptor,
) -> WeaponProfile:
    if type(profile) is not WeaponProfile:
        raise GameLifecycleError("Blessings weapon profile modifier requires WeaponProfile.")
    return grant_weapon_ability(
        profile,
        keyword=keyword,
        ability=ability,
        source_id=SOURCE_RULE_ID,
        source_instance_id=SOURCE_RULE_ID,
    )


def _blessing_option(
    *,
    player_id: str,
    battle_round: int,
    dice_values: tuple[int, ...],
    selected: tuple[BlessingOfKhorne, ...],
    consumed: dict[BlessingOfKhorne, tuple[int, ...]],
    bloodshed_points: int,
) -> DecisionOption:
    option_suffix = "none" if not selected else "+".join(blessing.value for blessing in selected)
    labels = (
        "No Blessing"
        if not selected
        else ", ".join(_DEFINITIONS_BY_BLESSING[blessing].label for blessing in selected)
    )
    consumed_payload = {
        blessing.value: list(indices)
        for blessing, indices in sorted(consumed.items(), key=lambda item: item[0].value)
    }
    rules_update_sources = [UNBRIDLED_BLOODLUST_RULE_UPDATE_SOURCE]
    if bloodshed_points:
        rules_update_sources.append(ICON_OF_KHORNE_RULE_UPDATE_SOURCE)
    return DecisionOption(
        option_id=f"world_eaters:blessings:{option_suffix}",
        label=labels,
        payload=validate_json_value(
            {
                "submission_kind": "select_world_eaters_blessings",
                "player_id": player_id,
                "battle_round": battle_round,
                "faction_id": WORLD_EATERS_FACTION_ID,
                "source_rule_id": SOURCE_RULE_ID,
                "hook_id": HOOK_ID,
                "effect_kind": BLESSINGS_OF_KHORNE_EFFECT_KIND,
                "selected_blessing_ids": [blessing.value for blessing in selected],
                "selected_blessing_labels": [
                    _DEFINITIONS_BY_BLESSING[blessing].label for blessing in selected
                ],
                "dice_values": list(dice_values),
                "consumed_dice_by_blessing_id": consumed_payload,
                "bloodshed_points_spent": bloodshed_points,
                "rules_update_sources": rules_update_sources,
            }
        ),
    )


def _first_disjoint_pair_allocation(
    dice_values: tuple[int, ...],
    *,
    first: BlessingOfKhorne,
    second: BlessingOfKhorne,
) -> dict[BlessingOfKhorne, tuple[int, ...]] | None:
    first_allocations = _matching_allocations(dice_values, first)
    for first_allocation in first_allocations:
        second_allocation = _first_matching_allocation(
            dice_values,
            second,
            used_indices=first_allocation,
        )
        if second_allocation is None:
            continue
        return {first: first_allocation, second: second_allocation}
    return None


def _first_matching_allocation(
    dice_values: tuple[int, ...],
    blessing: BlessingOfKhorne,
    *,
    used_indices: tuple[int, ...],
) -> tuple[int, ...] | None:
    used = set(used_indices)
    for allocation in _matching_allocations(dice_values, blessing):
        if set(allocation).isdisjoint(used):
            return allocation
    return None


def _matching_allocations(
    dice_values: tuple[int, ...],
    blessing: BlessingOfKhorne,
) -> tuple[tuple[int, ...], ...]:
    definition = _DEFINITIONS_BY_BLESSING[_blessing_from_token(blessing)]
    allocations: list[tuple[int, ...]] = []
    for recipe in definition.recipes:
        for indices in combinations(range(len(dice_values)), recipe.count):
            values = tuple(dice_values[index] for index in indices)
            if min(values) < recipe.min_value:
                continue
            if len(set(values)) != 1:
                continue
            allocations.append(indices)
    return tuple(sorted(set(allocations), key=lambda item: (len(item), item)))


def round_selection_unit_ids(state: GameState, *, army: ArmyDefinition) -> tuple[str, ...]:
    """Keep the round roll available when only a destroyed return source remains."""
    from .reborn_in_blood import destroyed_source_unit

    living = eligible_blessings_unit_ids_for_army(army)
    if living:
        return living
    source = destroyed_source_unit(state=state, army=army)
    return () if source is None else (source.unit_instance_id,)


def eligible_blessings_unit_ids_for_army(army: ArmyDefinition) -> tuple[str, ...]:
    if type(army) is not ArmyDefinition:
        raise GameLifecycleError("Blessings of Khorne requires an ArmyDefinition.")
    return tuple(
        unit.unit_instance_id
        for unit in rules_unit_views_from_armies(armies=(army,))
        if rules_unit_has_blessings(unit, army)
    )


def rules_unit_has_blessings(view: RulesUnitView, army: ArmyDefinition | None) -> bool:
    """Resolve a rules view against the owning army before applying a Leader grant."""
    for component in view.rules_present_components:
        unit = component.unit
        if (
            len(unit.own_models) == 1
            and _DISCIPLE_SOURCE in unit.own_models[0].keyword_assignment.source_ids
        ):
            if (
                army is None
                or view.owner_player_id != army.player_id
                or not _disciple_has_blessings(unit, army)
            ):
                continue
            # The bearer retains its own ability. Only the authenticated Leader
            # link can carry that ability to a bodyguard (December FAQ, p. 9).
            if not view.is_attached_rules_unit:
                return True
            formation = view.attached_unit
            if (
                component.role == "leader"
                and formation is not None
                and unit.unit_instance_id in formation.leader_unit_instance_ids
                and _DISCIPLE_LEADER_SOURCE in formation.attachment_source_ids
            ):
                return True
            continue
        if _unit_has_blessings_of_khorne(unit):
            return True
    return False


def _disciple_has_blessings(unit: UnitInstance, army: ArmyDefinition) -> bool:
    selection = army.detachment_selection
    if (
        selection.faction_id != WORLD_EATERS_FACTION_ID
        or "khorne-daemonkin" not in selection.detachment_ids
        or "disciple-of-khorne" not in selection.enhancement_ids
    ):
        return False
    if not any(
        ability.ability_id == BLESSINGS_OF_KHORNE_SOURCE_ABILITY_ID
        and ability.source_id == _BLESSINGS_APP_SOURCE
        and ability.source_kind is CatalogAbilitySourceKind.FACTION
        for ability in unit.datasheet_abilities
    ):
        return False
    # The single-model component must still own the selected roster model.
    # A retained casualty may remain rules-present after its death.
    (bearer,) = unit.own_models
    return bearer.is_alive and any(
        assignment.source_id == _DISCIPLE_SOURCE
        and assignment.enhancement_id == "disciple-of-khorne"
        and assignment.model_profile_id == bearer.model_profile_id
        and assignment.model_index == 1
        and enhancement_bearer_unit(army, assignment=assignment) == unit
        for assignment in army.enhancement_assignments
    )


def _unit_has_blessings_of_khorne(unit: UnitInstance) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Blessings of Khorne requires a UnitInstance.")
    if _unit_has_keyword_token(unit.faction_keywords, WORLD_EATERS_FACTION_KEYWORD):
        return True
    return any(ability.source_id == SOURCE_RULE_ID for ability in unit.datasheet_abilities)


def _target_unit_has_keyword(state: GameState, *, unit_instance_id: str, keyword: str) -> bool:
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    return _unit_has_keyword_token((*unit.keywords, *unit.faction_keywords), keyword)


def _unit_has_keyword_token(values: tuple[str, ...], expected: str) -> bool:
    if type(values) is not tuple:
        raise GameLifecycleError("Blessings of Khorne keyword values must be a tuple.")
    return _validate_identifier("keyword", expected) in values


def world_eaters_armies(state: GameState) -> tuple[ArmyDefinition, ...]:
    _validate_game_state(state)
    return tuple(
        army
        for army in state.army_definitions
        if army.detachment_selection.faction_id == WORLD_EATERS_FACTION_ID
    )


def _world_eaters_army_for_player(
    state: GameState,
    *,
    player_id: str,
) -> ArmyDefinition | None:
    requested_player_id = _validate_identifier("player_id", player_id)
    for army in world_eaters_armies(state):
        if army.player_id == requested_player_id:
            return army
    return None


def _unit_owner_player_id(state: GameState, *, unit_instance_id: str) -> str:
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    physical_matches = tuple(
        army.player_id
        for army in state.army_definitions
        for unit in army.units
        if unit.unit_instance_id == requested_unit_id
    )
    historical_matches = tuple(
        record.player_id
        for record in state.starting_attached_unit_records
        if record.attached_unit_instance_id == requested_unit_id
    )
    matches = (*physical_matches, *historical_matches)
    if len(matches) != 1:
        raise GameLifecycleError("Blessings of Khorne unit owner lookup failed.")
    return matches[0]


@dataclass(frozen=True, slots=True)
class _DestroyedModelEvent:
    event_order: int
    event_id: str
    payload: dict[str, JsonValue]


def _last_blessings_selection_event_index(
    state: GameState,
    *,
    event_log: EventLog,
    player_id: str,
) -> int:
    last_index = -1
    for index, record in enumerate(event_log.records):
        if record.event_type not in (
            "world_eaters_blessings_of_khorne_selected",
            ADDITIONAL_BLESSINGS_ROLLED_EVENT,
        ):
            continue
        payload = record.payload
        if not isinstance(payload, dict):
            continue
        if payload.get("game_id") != state.game_id:
            continue
        if payload.get("player_id") != player_id:
            continue
        last_index = index
    return last_index


def _model_destroyed_events_after_index(
    state: GameState,
    *,
    event_log: EventLog,
    start_index: int,
) -> tuple[_DestroyedModelEvent, ...]:
    events: list[_DestroyedModelEvent] = []
    for index, record in enumerate(event_log.records):
        if index <= start_index:
            continue
        if record.event_type != "model_destroyed":
            continue
        payload = record.payload
        if not isinstance(payload, dict):
            continue
        if payload.get("game_id") != state.game_id:
            continue
        events.append(
            _DestroyedModelEvent(
                event_order=index,
                event_id=record.event_id,
                payload=payload,
            )
        )
    return tuple(events)


def _unit_destruction_completion_events(
    state: GameState,
    *,
    event_log: EventLog,
    start_index: int,
    interval_events: tuple[_DestroyedModelEvent, ...],
) -> tuple[_DestroyedModelEvent, ...]:
    return tuple(
        _DestroyedModelEvent(
            event_order=event_order,
            event_id=event_id,
            payload=payload,
        )
        for event_order, event_id, payload in unit_destruction_completion_events_for_interval(
            state=state,
            model_destroyed_events=tuple(
                (event.event_order, event.event_id, event.payload) for event in interval_events
            ),
            model_restoration_events=model_restoration_events_for_event_log_interval(
                state=state,
                event_log=event_log,
                start_order_exclusive=start_index,
            ),
        )
    )


def _unit_contains_icon_of_khorne_at_event(
    *,
    state: GameState,
    unit: UnitInstance,
    completion_event_order: int,
    interval_events: tuple[_DestroyedModelEvent, ...],
) -> bool:
    icon_bearers = tuple(
        model
        for model in unit.own_models
        if any(_is_icon_of_khorne_wargear_id(wargear_id) for wargear_id in model.wargear_ids)
    )
    return any(
        _model_was_live_at_event(
            state=state,
            model=model,
            completion_event_order=completion_event_order,
            interval_events=interval_events,
        )
        for model in icon_bearers
    )


def _model_was_live_at_event(
    *,
    state: GameState,
    model: ModelInstance,
    completion_event_order: int,
    interval_events: tuple[_DestroyedModelEvent, ...],
) -> bool:
    if state.battlefield_state is None:
        return model.is_alive
    removed_model_ids = set(state.battlefield_state.removed_model_ids)
    if model.model_instance_id not in removed_model_ids and model.is_alive:
        return True
    for event in interval_events:
        if _payload_string(event.payload, key="model_instance_id") != model.model_instance_id:
            continue
        return event.event_order > completion_event_order
    return False


def _is_icon_of_khorne_wargear_id(wargear_id: str) -> bool:
    return _validate_identifier("wargear_id", wargear_id).endswith("icon-of-khorne")


def _validate_dice_values(values: tuple[int, ...]) -> tuple[int, ...]:
    if type(values) is not tuple:
        raise GameLifecycleError("Blessings of Khorne dice values must be a tuple.")
    if len(values) < BLESSINGS_DICE_COUNT:
        raise GameLifecycleError("Blessings of Khorne requires at least eight dice.")
    validated: list[int] = []
    for value in values:
        if type(value) is not int or not 1 <= value <= 6:
            raise GameLifecycleError("Blessings of Khorne dice values must be D6 results.")
        validated.append(value)
    return tuple(validated)


def _payload_int_list(payload: dict[str, JsonValue], *, key: str) -> tuple[int, ...]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise GameLifecycleError(f"Blessings of Khorne payload {key} must be a list.")
    integers: list[int] = []
    for item in value:
        if type(item) is not int:
            raise GameLifecycleError(f"Blessings of Khorne payload {key} must contain ints.")
        integers.append(item)
    return tuple(integers)


def _payload_index_mapping(
    payload: dict[str, JsonValue],
    *,
    key: str,
) -> dict[str, list[int]]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise GameLifecycleError(f"Blessings of Khorne payload {key} must be an object.")
    mapping: dict[str, list[int]] = {}
    for raw_blessing_id, raw_indices in value.items():
        if type(raw_blessing_id) is not str:
            raise GameLifecycleError(f"Blessings of Khorne payload {key} keys must be strings.")
        if not isinstance(raw_indices, list):
            raise GameLifecycleError(f"Blessings of Khorne payload {key} values must be lists.")
        indices: list[int] = []
        for raw_index in raw_indices:
            if type(raw_index) is not int or raw_index < 0:
                raise GameLifecycleError(
                    f"Blessings of Khorne payload {key} indices must be non-negative ints."
                )
            indices.append(raw_index)
        mapping[raw_blessing_id] = indices
    return mapping


def _payload_non_negative_int(payload: dict[str, JsonValue], *, key: str) -> int:
    value = payload.get(key)
    if type(value) is not int or value < 0:
        raise GameLifecycleError(f"Blessings of Khorne payload {key} must be non-negative int.")
    return value


def _blessing_from_token(token: object) -> BlessingOfKhorne:
    if type(token) is BlessingOfKhorne:
        return token
    if type(token) is not str:
        raise GameLifecycleError("Blessings of Khorne token must be a string.")
    try:
        return BlessingOfKhorne(token)
    except ValueError as exc:
        raise GameLifecycleError(f"Unsupported Blessing of Khorne: {token}.") from exc


def _validate_game_state(state: object) -> None:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Blessings of Khorne requires GameState.")


_validate_identifier = IdentifierValidator(GameLifecycleError)


def round_sequencing_candidates(
    context: BattleRoundStartRequestContext,
) -> tuple[TimingRuleCandidate, ...]:
    from .round_sequencing import candidates

    return candidates(context)
