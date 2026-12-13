"""Bind the offered charge-end trade of Fights First for attack rerolls."""

from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.fights_first import FIGHTS_FIRST_SUPPRESSION_EFFECT_KIND
from warhammer40k_core.engine.move_completion_effects import (
    MoveCompletionEffectGrant,
    optional_move_completion_effect_binding,
)
from warhammer40k_core.engine.move_completion_rule_hooks import MoveCompletionRuleBinding
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.unit_move_completed_hooks import UnitMoveCompletedContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_SOURCE_ID = source.SEDUCTIVE_GAMBIT_SOURCE_ID


def move_completion_binding() -> MoveCompletionRuleBinding:
    return optional_move_completion_effect_binding(
        hook_id=f"{_SOURCE_ID}:charge-completion",
        source_rule_id=_SOURCE_ID,
        owns_trigger=_owns_trigger,
        grant_for=_grant,
    )


def reroll_binding() -> AttackRerollPermissionBinding:
    return AttackRerollPermissionBinding(
        modifier_id=f"{_SOURCE_ID}:attack-rerolls",
        source_id=_SOURCE_ID,
        handler=_attack_reroll,
    )


def registers_for(army: ArmyDefinition) -> bool:
    return source.LEGION_OF_EXCESS in army.detachment_selection.detachment_ids


def _owns_trigger(context: UnitMoveCompletedContext) -> bool:
    if context.movement_action != "charge_move":
        return False
    army = context.state.army_definition_for_player(context.triggering_player_id)
    return army is not None and registers_for(army)


def _grant(context: UnitMoveCompletedContext) -> MoveCompletionEffectGrant | None:
    state = context.state
    active = state.active_player_id
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.triggering_unit_instance_id)
    if (
        active is None
        or unit.owner_player_id != context.triggering_player_id
        or not unit.alive_models()
        or "SLAANESH" not in unit.keywords
        or source.LEGIONES_DAEMONICA not in unit.faction_keywords
    ):
        return None
    return MoveCompletionEffectGrant(
        label="Perform Seductive Gambit",
        expiration=EffectExpiration.end_turn(battle_round=state.battle_round, player_id=active),
        effect_payload={"effect_kind": FIGHTS_FIRST_SUPPRESSION_EFFECT_KIND},
    )


def _attack_reroll(
    context: AttackRerollPermissionContext,
) -> SourceBackedRerollPermissionContext | None:
    if context.roll_type not in {"attack_sequence.hit", "attack_sequence.wound"}:
        return None
    effect = next(
        (
            effect
            for effect in context.state.persisting_effects_for_unit(
                context.attacking_unit_instance_id
            )
            if effect.source_rule_id == _SOURCE_ID and effect.owner_player_id == context.player_id
        ),
        None,
    )
    if effect is None:
        return None
    provenance: dict[str, JsonValue] = {
        "source_unit_instance_id": context.attacking_unit_instance_id,
        "effect_id": effect.effect_id,
    }
    if context.roll_type == "attack_sequence.wound":
        provenance["conditional_wound_reroll"] = {"reroll_unmodified_values": [1]}
    return SourceBackedRerollPermissionContext(
        permission=RerollPermission(
            source_id=_SOURCE_ID,
            timing_window=context.timing_window,
            owning_player_id=context.player_id,
            eligible_roll_type=context.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        source_payload=provenance,
    )
