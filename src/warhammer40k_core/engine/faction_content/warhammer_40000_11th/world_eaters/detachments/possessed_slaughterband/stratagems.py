"""Native RuleIR bindings for Possessed Slaughterband Stratagems."""

from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    AllocatedAttackDamageModifierBinding,
    AllocatedAttackDamageModifierContext,
)
from warhammer40k_core.engine.arrival_placement_conditions import ArrivalPlacementCondition
from warhammer40k_core.engine.attack_gathering_dependencies import AttackGatheringDependency
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.generic_rule_effect_payloads import (
    generic_rule_effect_payload_grants_ability,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.reserve_arrival_hooks import (
    ReserveArrivalDistanceContext,
    ReserveArrivalDistanceGrant,
    ReserveArrivalDistanceHookBinding,
)
from warhammer40k_core.engine.rules_unit_effects import rules_unit_persisting_effects
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems import (
    DEEP_STRIKE_ARRIVING_TARGET_POLICY_ID,
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
    SELECTED_TARGET_UNIT_CONTEXT_KEY,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    COMMAND_ENGAGEMENT_TARGETS_CONTEXT_KEY,
    FORCES_ENGAGED_ENEMY_BATTLE_SHOCK_KEY,
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as faction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_slaughterband_v995 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:possessed_slaughterband:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    resistance = source.daemonic_resistance_rule_ir()
    warp_stalkers = source.warp_stalkers_rule_ir()
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        allocated_attack_damage_modifier_bindings=(
            AllocatedAttackDamageModifierBinding(
                modifier_id=f"{source.DAEMONIC_STRENGTH_SOURCE_ID}:allocated-damage",
                source_id=source.DAEMONIC_STRENGTH_SOURCE_ID,
                handler=_daemonic_strength_damage,
                gathering_dependency=AttackGatheringDependency.TARGET_ONLY,
            ),
        ),
        reserve_arrival_distance_hook_bindings=(
            ReserveArrivalDistanceHookBinding(
                hook_id=source.RAPID_MANIFESTATION_SOURCE_ID,
                source_id=source.RAPID_MANIFESTATION_SOURCE_ID,
                handler=_rapid_manifestation_distance,
            ),
        ),
        stratagem_records=(
            _record(
                rule=source.horrifying_violence_rule_ir(),
                stratagem_id=source.HORRIFYING_VIOLENCE_ID,
                name="Horrifying Violence",
                cost=1,
                category=StratagemCategory.STRATEGIC_PLOY,
                trigger=TimingTriggerKind.DURING_PHASE,
                phase=BattlePhase.COMMAND,
                when="During your opponent's Command phase.",
                target="One friendly World Eaters Possessed unit.",
                target_policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                metadata={
                    "requires_opponent_turn": True,
                    FORCES_ENGAGED_ENEMY_BATTLE_SHOCK_KEY: True,
                    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [COMMAND_ENGAGEMENT_TARGETS_CONTEXT_KEY],
                },
            ),
            _record(
                rule=source.daemonic_strength_rule_ir(),
                stratagem_id=source.DAEMONIC_STRENGTH_ID,
                name="Daemonic Strength",
                cost=1,
                category=StratagemCategory.BATTLE_TACTIC,
                trigger=TimingTriggerKind.DURING_PHASE,
                phase=BattlePhase.FIGHT,
                when="During the Fight phase.",
                target="A World Eaters Possessed unit yet to be selected to fight.",
                target_policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                metadata={TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY: True},
            ),
            _record(
                rule=source.immortal_fury_rule_ir(),
                stratagem_id=source.IMMORTAL_FURY_ID,
                name="Immortal Fury",
                cost=2,
                category=StratagemCategory.BATTLE_TACTIC,
                trigger=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
                phase=BattlePhase.FIGHT,
                when="After an enemy selects its targets in the Fight phase.",
                target="A World Eaters Possessed unit selected as a target.",
                target_policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                metadata={
                    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [SELECTED_TARGET_UNIT_CONTEXT_KEY],
                    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: SELECTED_TARGET_UNIT_CONTEXT_KEY,
                },
            ),
            _record(
                rule=source.rapid_manifestation_rule_ir(),
                stratagem_id=source.RAPID_MANIFESTATION_ID,
                name="Rapid Manifestation",
                cost=1,
                category=StratagemCategory.STRATEGIC_PLOY,
                trigger=TimingTriggerKind.DURING_PHASE,
                phase=BattlePhase.MOVEMENT,
                when="Your Movement phase.",
                target="One Exalted Eightbound unit arriving using Deep Strike.",
                target_policy=DEEP_STRIKE_ARRIVING_TARGET_POLICY_ID,
                metadata={"requires_own_turn": True},
                required_keyword="EXALTED EIGHTBOUND",
            ),
            *(
                _record(
                    rule=resistance,
                    stratagem_id=source.DAEMONIC_RESISTANCE_ID,
                    name="Daemonic Resistance",
                    cost=2,
                    category=StratagemCategory.BATTLE_TACTIC,
                    trigger=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
                    phase=phase,
                    when="After an enemy selects its targets.",
                    target="A World Eaters Possessed unit targeted by one of the attacks.",
                    target_policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                    metadata={
                        REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [SELECTED_TARGET_UNIT_CONTEXT_KEY],
                        TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: SELECTED_TARGET_UNIT_CONTEXT_KEY,
                        "requires_opponent_turn": phase is BattlePhase.SHOOTING,
                    },
                )
                for phase in (BattlePhase.SHOOTING, BattlePhase.FIGHT)
            ),
            *(
                _record(
                    rule=warp_stalkers,
                    stratagem_id=source.WARP_STALKERS_ID,
                    name="Warp Stalkers",
                    cost=1,
                    category=StratagemCategory.STRATEGIC_PLOY,
                    trigger=trigger,
                    phase=phase,
                    when="Your Movement or Charge phase.",
                    target="A World Eaters Possessed unit yet to be selected to move or charge.",
                    target_policy=NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
                    metadata={"requires_own_turn": True},
                )
                for phase, trigger in (
                    (BattlePhase.MOVEMENT, TimingTriggerKind.START_PHASE),
                    (BattlePhase.MOVEMENT, TimingTriggerKind.DURING_PHASE),
                    (BattlePhase.CHARGE, TimingTriggerKind.DURING_PHASE),
                )
            ),
        ),
    )


def _record(
    *,
    rule: RuleIR,
    stratagem_id: str,
    name: str,
    cost: int,
    category: StratagemCategory,
    trigger: TimingTriggerKind,
    phase: BattlePhase,
    when: str,
    target: str,
    target_policy: str,
    metadata: dict[str, JsonValue],
    required_keyword: str = "POSSESSED",
) -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=f"{rule.source_id}:{phase.value}:{trigger.value}",
        definition=StratagemDefinition(
            stratagem_id=stratagem_id,
            name=name,
            source_id=rule.source_id,
            command_point_cost=cost,
            category=category,
            when_descriptor=when,
            target_descriptor=target,
            effect_descriptor=rule.normalized_text,
            restrictions_descriptor="Possessed Slaughterband Stratagem.",
            timing=StratagemTimingDescriptor(trigger_kind=trigger, phase=phase),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=target_policy,
                required_keywords=(required_keyword,),
                required_faction_keywords=(faction.WORLD_EATERS_FACTION_KEYWORD,),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value({"rule_ir": rule.to_payload(), **metadata}),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.DETACHMENT_ID,
    )


def _rapid_manifestation_distance(
    context: ReserveArrivalDistanceContext,
) -> tuple[ReserveArrivalDistanceGrant, ...]:
    if context.placement_kind is not BattlefieldPlacementKind.DEEP_STRIKE:
        return ()
    return tuple(
        ReserveArrivalDistanceGrant(
            hook_id=source.RAPID_MANIFESTATION_SOURCE_ID,
            source_id=source.RAPID_MANIFESTATION_SOURCE_ID,
            enemy_horizontal_distance_inches=source.RAPID_MANIFESTATION_DISTANCE,
            placement_conditions=(ArrivalPlacementCondition.unconditional(),),
            replay_payload={"effect_id": effect.effect_id},
        )
        for effect in context.state.persisting_effects_for_unit(
            context.reserve_state.unit_instance_id
        )
        if effect.source_rule_id == source.RAPID_MANIFESTATION_SOURCE_ID
        and effect.owner_player_id == context.reserve_state.player_id
        and isinstance(effect.effect_payload, dict)
        and generic_rule_effect_payload_grants_ability(
            effect.effect_payload, ability=source.RAPID_MANIFESTATION_ARRIVAL_ABILITY
        )
    )


def _daemonic_strength_damage(context: AllocatedAttackDamageModifierContext) -> int:
    if context.source_phase is not BattlePhase.FIGHT:
        return 0
    state = context.state
    source_unit = rules_unit_view_by_id(
        state=state, unit_instance_id=context.attacking_unit_instance_id
    )
    if not any(
        effect.source_rule_id == source.DAEMONIC_STRENGTH_SOURCE_ID
        and effect.owner_player_id == source_unit.owner_player_id
        and isinstance(effect.effect_payload, dict)
        and generic_rule_effect_payload_grants_ability(
            effect.effect_payload, ability=source.DAEMONIC_STRENGTH_ABILITY
        )
        for _, effect in rules_unit_persisting_effects(state, source_unit.unit_instance_id)
    ):
        return 0
    allocated_model = model_by_id(
        state=state, model_instance_id=context.allocated_model_instance_id
    )
    heavy_target = bool(
        {"MONSTER", "VEHICLE"}.intersection(allocated_model.keyword_assignment.keywords)
    )
    if "EXALTED EIGHTBOUND" in source_unit.keywords:
        return int(heavy_target)
    return int("EIGHTBOUND" in source_unit.keywords and not heavy_target)
