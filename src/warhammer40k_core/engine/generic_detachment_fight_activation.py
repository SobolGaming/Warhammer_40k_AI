"""Bind generic detachment abilities to their native Fight activation window."""

from __future__ import annotations

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.fight_activation_abilities import (
    FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND,
    FightActivationAbilityContext,
    FightActivationAbilityHandler,
    FightActivationAbilityHookBinding,
    FightActivationAbilityOption,
)
from warhammer40k_core.engine.fight_activation_target_history import (
    FORBIDDEN_MELEE_TARGETS_KEY,
    TRACK_FRIENDLY_FIGHT_ATTACKS_KEY,
    friendly_fight_phase_attack_target_ids,
)
from warhammer40k_core.engine.generic_rule_ability_registry import GenericRuleAbilitySource
from warhammer40k_core.engine.generic_rule_effect_payloads import (
    generic_rule_effect_payload_grants_ability,
)
from warhammer40k_core.engine.generic_rule_lifecycle_ability_sources import (
    army_for_player,
    army_uses_detachment_record,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleIR, parameter_payload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_execution_2026_27 import (
    Phase17FExecutionRecord,
)


def detachment_fight_activation_bindings(
    *, record: Phase17FExecutionRecord, rule_ir: RuleIR
) -> tuple[FightActivationAbilityHookBinding, ...]:
    source = GenericRuleAbilitySource(record=record, rule_ir=rule_ir)
    bindings: list[FightActivationAbilityHookBinding] = []
    for clause in rule_ir.clauses:
        for effect in clause.effects:
            if effect.kind is not RuleEffectKind.GRANT_ABILITY:
                continue
            parameters = parameter_payload(effect.parameters)
            if parameters.get("activation_timing") != "unit_selected_to_fight":
                continue
            if parameters.get("requires_charge_move_this_turn") is not True:
                continue
            turn_start = parameters.get("forbidden_target_engaged_at_turn_start") is True
            prior_attacks = (
                parameters.get("forbidden_target_attacked_by_another_unit_this_phase") is True
            )
            ability = parameters.get("ability")
            if not isinstance(ability, str) or not (turn_start or prior_attacks):
                continue
            hook_id = f"{fight_activation_hook_id(record)}:{ability}"
            bindings.append(
                FightActivationAbilityHookBinding(
                    hook_id=hook_id,
                    source_id=rule_ir.source_id,
                    handler=_detachment_fight_activation_handler(
                        source=source,
                        hook_id=hook_id,
                        ability=ability,
                        exclude_turn_start=turn_start,
                        exclude_prior_attacks=prior_attacks,
                    ),
                )
            )
    return tuple(bindings)


def _detachment_fight_activation_handler(
    *,
    source: GenericRuleAbilitySource,
    hook_id: str,
    ability: str,
    exclude_turn_start: bool,
    exclude_prior_attacks: bool,
) -> FightActivationAbilityHandler:
    from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
        rules_unit_charged_this_turn,
    )
    from warhammer40k_core.engine.rules_unit_effects import rules_unit_effect_applications
    from warhammer40k_core.engine.turn_start_engagement import (
        turn_start_enemy_unit_ids_for_friendly_unit,
    )

    def handler(context: FightActivationAbilityContext) -> FightActivationAbilityOption | None:
        if not army_uses_detachment_record(
            army=army_for_player(state=context.state, player_id=context.player_id),
            record=source.record,
        ):
            return None
        if not rules_unit_charged_this_turn(
            state=context.state, unit_instance_id=context.unit_instance_id
        ):
            return None
        if not any(
            application.effect.source_rule_id == source.rule_ir.source_id
            and isinstance(payload := application.effect.effect_payload, dict)
            and generic_rule_effect_payload_grants_ability(payload, ability=ability)
            for application in rules_unit_effect_applications(
                context.state, context.unit_instance_id
            )
        ):
            return None
        forbidden: set[str] = set()
        if exclude_turn_start:
            forbidden.update(
                turn_start_enemy_unit_ids_for_friendly_unit(
                    context.state,
                    player_id=context.active_player_id,
                    battle_round=context.battle_round,
                    friendly_unit_instance_id=context.unit_instance_id,
                    invert_player_side=context.player_id != context.active_player_id,
                )
            )
        if exclude_prior_attacks:
            forbidden.update(
                friendly_fight_phase_attack_target_ids(
                    state=context.state,
                    player_id=context.player_id,
                    unit_instance_id=context.unit_instance_id,
                    newest_first=reversed(context.events),
                )
            )
        replay_payload: dict[str, object] = {FORBIDDEN_MELEE_TARGETS_KEY: sorted(forbidden)}
        if exclude_prior_attacks:
            replay_payload[TRACK_FRIENDLY_FIGHT_ATTACKS_KEY] = True
        return FightActivationAbilityOption(
            hook_id=hook_id,
            source_id=source.rule_ir.source_id,
            ability_id=ability,
            enhancement_id=source.rule_ir.rule_id,
            effect_kind=FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND,
            replay_payload=validate_json_value(replay_payload),
        )

    return handler


def fight_activation_hook_id(record: Phase17FExecutionRecord) -> str:
    return _validate_identifier(
        "generic fight activation hook_id",
        f"{record.execution_id}:fight-activation-ability",
    )


_validate_identifier = IdentifierValidator(GameLifecycleError)
