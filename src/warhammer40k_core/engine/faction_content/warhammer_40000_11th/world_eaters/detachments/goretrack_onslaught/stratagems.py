"""Native RuleIR bindings for Goretrack Onslaught Stratagems."""

from warhammer40k_core.engine.assault_disembark import assault_disembark_permission_effect
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.paid_transport_disembark import PAID_DISEMBARK_KEY
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    HIT_TARGET_UNIT_CONTEXT_KEY,
    NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    COMPANION_EMBARK_WHOLLY_WITHIN_KEY,
    COMPANION_IS_STRATAGEM_TARGET_KEY,
    COMPANION_REQUIRED_KEYWORDS_BY_TARGET_KEYWORD_KEY,
    DECLARE_FIGHT_END_STRATAGEM_WINDOW,
    EFFECT_SELECTION_KIND_KEY,
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
    TARGET_EXCLUSIVE_WITH_STRATAGEM_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
    companion_unit_id_or_none,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.transport_embark_context import NoMovementEmbarkContext
from warhammer40k_core.engine.transport_source_embark import (
    no_movement_embark_permission_effect,
    request_source_embark,
)
from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as faction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:goretrack_onslaught:stratagems"


ENDLESS_PURSUIT_HANDLER_ID = f"{source.ENDLESS_PURSUIT_SOURCE_ID}:apply"
FULL_THROTTLE_HANDLER_ID = f"{source.FULL_THROTTLE_ASSAULT_SOURCE_ID}:apply"


def runtime_contribution() -> RuntimeContentContribution:
    rule = source.smash_through_rule_ir()
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_handler_bindings=(
            StratagemHandlerBinding(
                handler_id=ENDLESS_PURSUIT_HANDLER_ID,
                handler=_apply_endless_pursuit,
            ),
            StratagemHandlerBinding(
                handler_id=FULL_THROTTLE_HANDLER_ID,
                handler=_apply_full_throttle_assault,
            ),
        ),
        stratagem_records=tuple(
            StratagemCatalogRecord(
                record_id=f"{rule.source_id}:{trigger.value}",
                definition=StratagemDefinition(
                    stratagem_id=source.SMASH_THROUGH_ID,
                    name="Smash Through",
                    source_id=rule.source_id,
                    command_point_cost=1,
                    category=StratagemCategory.STRATEGIC_PLOY,
                    when_descriptor="Your Movement phase.",
                    target_descriptor="A World Eaters Vehicle that has yet to be selected to move.",
                    effect_descriptor=rule.normalized_text,
                    restrictions_descriptor="Goretrack Onslaught Stratagem.",
                    timing=StratagemTimingDescriptor(
                        trigger_kind=trigger, phase=BattlePhase.MOVEMENT
                    ),
                    target_spec=StratagemTargetSpec(
                        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                        target_policy_id=NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
                        required_keywords=("VEHICLE",),
                        required_faction_keywords=(faction.WORLD_EATERS_FACTION_KEYWORD,),
                    ),
                    handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
                    effect_payload=validate_json_value(
                        {"rule_ir": rule.to_payload(), "requires_own_turn": True}
                    ),
                ),
                availability_kind=StratagemAvailabilityKind.DETACHMENT,
                detachment_id=source.DETACHMENT_ID,
            )
            for trigger in (TimingTriggerKind.START_PHASE, TimingTriggerKind.DURING_PHASE)
        )
        + tuple(
            _full_throttle_assault_record(trigger)
            for trigger in (TimingTriggerKind.START_PHASE, TimingTriggerKind.DURING_PHASE)
        )
        + tuple(
            _aggressive_disembarkation_record(trigger)
            for trigger in (TimingTriggerKind.START_PHASE, TimingTriggerKind.DURING_PHASE)
        )
        + (_unrelenting_advance_record(), _endless_pursuit_record(), _fury_unleashed_record()),
    )


def _full_throttle_assault_record(trigger: TimingTriggerKind) -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=f"{source.FULL_THROTTLE_ASSAULT_SOURCE_ID}:{trigger.value}",
        definition=StratagemDefinition(
            stratagem_id=source.FULL_THROTTLE_ASSAULT_ID,
            name="Full-Throttle Assault",
            source_id=source.FULL_THROTTLE_ASSAULT_SOURCE_ID,
            command_point_cost=1,
            category=StratagemCategory.STRATEGIC_PLOY,
            when_descriptor="Your Movement phase.",
            target_descriptor="A World Eaters Rhino yet to be selected to move.",
            effect_descriptor="World Eaters passengers can charge after disembarking from this "
            "Rhino following its Normal move.",
            restrictions_descriptor="Goretrack Onslaught Stratagem.",
            timing=StratagemTimingDescriptor(trigger_kind=trigger, phase=BattlePhase.MOVEMENT),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
                required_keywords=("RHINO",),
                required_faction_keywords=(faction.WORLD_EATERS_FACTION_KEYWORD,),
            ),
            handler_id=FULL_THROTTLE_HANDLER_ID,
            effect_payload={"requires_own_turn": True},
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.DETACHMENT_ID,
    )


def _apply_full_throttle_assault(
    context: StratagemHandlerContext,
) -> StratagemHandlerExecutionResult:
    state, use = context.state, context.use_record
    transport_id = context.target_binding.target_unit_instance_id
    if (
        transport_id is None
        or use.phase is not BattlePhase.MOVEMENT
        or use.active_player_id != use.player_id
    ):
        raise GameLifecycleError("Full-Throttle Assault requires its Movement-phase Rhino.")
    cargo = state.transport_cargo_state_for_transport(transport_id)
    eligible: set[str] = set()
    if cargo is not None:
        if cargo.player_id != use.player_id:
            raise GameLifecycleError("Full-Throttle Assault cargo owner drift.")
        for component_id in cargo.embarked_unit_instance_ids:
            unit = rules_unit_view_by_id(state=state, unit_instance_id=component_id)
            if faction.WORLD_EATERS_FACTION_KEYWORD in unit.faction_keywords and all(
                cargo.contains_unit(component.unit.unit_instance_id)
                for component in unit.living_components
            ):
                eligible.add(unit.unit_instance_id)
    if not eligible:
        return StratagemHandlerExecutionResult.applied(handler_id=FULL_THROTTLE_HANDLER_ID)
    effect = assault_disembark_permission_effect(
        effect_id=f"{use.use_id}:assault-disembark",
        owner_player_id=use.player_id,
        source_rule_id=use.source_id,
        transport_unit_instance_id=transport_id,
        eligible_rules_unit_instance_ids=tuple(sorted(eligible)),
        started_battle_round=use.battle_round,
        started_phase=use.phase,
        expiration=EffectExpiration.end_phase(
            battle_round=use.battle_round, phase=use.phase, player_id=use.player_id
        ),
        requires_transport_normal_move=True,
        grants_rapid_disembark_charge=True,
    )
    state.record_persisting_effect(effect)
    return StratagemHandlerExecutionResult.applied(
        handler_id=FULL_THROTTLE_HANDLER_ID, replay_payload=validate_json_value(effect.to_payload())
    )


def _unrelenting_advance_record() -> StratagemCatalogRecord:
    rule = source.unrelenting_advance_rule_ir()
    return StratagemCatalogRecord(
        record_id=f"{rule.source_id}:after-enemy-shooting",
        definition=StratagemDefinition(
            stratagem_id=source.UNRELENTING_ADVANCE_ID,
            name="Unrelenting Advance",
            source_id=rule.source_id,
            command_point_cost=1,
            category=StratagemCategory.STRATEGIC_PLOY,
            when_descriptor="Just after an enemy unit shoots in its Shooting phase.",
            target_descriptor="One World Eaters Vehicle hit by the attacking unit.",
            effect_descriptor=rule.normalized_text,
            restrictions_descriptor="Exclusive with Fury Unleashed on this unit this phase.",
            timing=StratagemTimingDescriptor(
                trigger_kind=TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT,
                phase=BattlePhase.SHOOTING,
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                required_keywords=("VEHICLE",),
                required_faction_keywords=(faction.WORLD_EATERS_FACTION_KEYWORD,),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(
                {
                    "rule_ir": rule.to_payload(),
                    "requires_opponent_turn": True,
                    "target_forbidden_if_within_engagement_range": True,
                    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [
                        HIT_TARGET_UNIT_CONTEXT_KEY,
                        "attack_sequence_completed_event_id",
                    ],
                    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: HIT_TARGET_UNIT_CONTEXT_KEY,
                    TARGET_EXCLUSIVE_WITH_STRATAGEM_KEY: source.FURY_UNLEASHED_ID,
                }
            ),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.DETACHMENT_ID,
    )


def _endless_pursuit_record() -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=f"{source.ENDLESS_PURSUIT_SOURCE_ID}:fight-end",
        definition=StratagemDefinition(
            stratagem_id=source.ENDLESS_PURSUIT_ID,
            name="Endless Pursuit of Violence",
            source_id=source.ENDLESS_PURSUIT_SOURCE_ID,
            command_point_cost=1,
            category=StratagemCategory.STRATEGIC_PLOY,
            when_descriptor="End of either player's Fight phase.",
            target_descriptor="World Eaters Infantry and a compatible friendly Transport.",
            effect_descriptor="The Infantry unit can embark if wholly within 6 inches.",
            restrictions_descriptor="Goretrack Onslaught Stratagem.",
            timing=StratagemTimingDescriptor(
                trigger_kind=TimingTriggerKind.END_PHASE, phase=BattlePhase.FIGHT
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                required_keywords=("INFANTRY",),
                required_faction_keywords=(faction.WORLD_EATERS_FACTION_KEYWORD,),
            ),
            handler_id=ENDLESS_PURSUIT_HANDLER_ID,
            effect_payload={
                EFFECT_SELECTION_KIND_KEY: SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
                COMPANION_REQUIRED_KEYWORDS_BY_TARGET_KEYWORD_KEY: {"INFANTRY": ["TRANSPORT"]},
                COMPANION_EMBARK_WHOLLY_WITHIN_KEY: source.ENDLESS_PURSUIT_EMBARK_INCHES,
                COMPANION_IS_STRATAGEM_TARGET_KEY: True,
                DECLARE_FIGHT_END_STRATAGEM_WINDOW: True,
            },
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.DETACHMENT_ID,
    )


def _apply_endless_pursuit(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    use = context.use_record
    infantry_id = context.target_binding.target_unit_instance_id
    transport_id = companion_unit_id_or_none(use.effect_selection)
    if (
        infantry_id is None
        or transport_id is None
        or use.active_player_id is None
        or use.phase is not BattlePhase.FIGHT
        or context.eligibility_context.trigger_kind is not TimingTriggerKind.END_PHASE
        or set(use.targeted_unit_instance_ids) != {infantry_id, transport_id}
    ):
        raise GameLifecycleError("Endless Pursuit requires its Fight-end Infantry and Transport.")
    permission = NoMovementEmbarkContext(
        source_rule_id=use.source_id,
        permission_effect_id=f"{use.use_id}:embark",
        occasion_id=use.use_id,
        battle_round=use.battle_round,
        turn_player_id=use.active_player_id,
        phase=use.phase,
        unit_instance_id=infantry_id,
        transport_unit_instance_id=transport_id,
        wholly_within_inches=source.ENDLESS_PURSUIT_EMBARK_INCHES,
    )
    effect = no_movement_embark_permission_effect(
        context=permission, owner_player_id=use.player_id, allow_after_disembark=False
    )
    context.state.record_persisting_effect(effect)
    request = request_source_embark(
        state=context.state, decisions=context.decisions, context=permission
    )
    if request is None:
        raise GameLifecycleError("Endless Pursuit lost its legal pair after payment.")
    return StratagemHandlerExecutionResult.applied(
        handler_id=ENDLESS_PURSUIT_HANDLER_ID,
        replay_payload=validate_json_value(effect.to_payload()),
    )


def _aggressive_disembarkation_record(trigger: TimingTriggerKind) -> StratagemCatalogRecord:
    return _paid_disembark_record(
        rule=source.aggressive_disembarkation_rule_ir(),
        stratagem_id=source.AGGRESSIVE_DISEMBARKATION_ID,
        name="Aggressive Disembarkation",
        phase=BattlePhase.MOVEMENT,
        trigger=trigger,
        when="During your Movement phase.",
        target="A friendly World Eaters Rhino yet to be selected to move.",
        target_policy=NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
        metadata={
            "requires_own_turn": True,
            PAID_DISEMBARK_KEY: {
                "cargo_keyword": faction.WORLD_EATERS_FACTION_KEYWORD,
                "wholly_within_inches": source.AGGRESSIVE_DISEMBARKATION_INCHES,
            },
        },
    )


def _fury_unleashed_record() -> StratagemCatalogRecord:
    return _paid_disembark_record(
        rule=source.fury_unleashed_rule_ir(),
        stratagem_id=source.FURY_UNLEASHED_ID,
        name="Fury Unleashed",
        phase=BattlePhase.SHOOTING,
        trigger=TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT,
        when="Just after an enemy unit shoots in its Shooting phase.",
        target="A surviving friendly World Eaters Rhino hit by that unit.",
        target_policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
        metadata={
            "requires_opponent_turn": True,
            REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [
                HIT_TARGET_UNIT_CONTEXT_KEY,
                "attack_sequence_completed_event_id",
            ],
            TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: HIT_TARGET_UNIT_CONTEXT_KEY,
            TARGET_EXCLUSIVE_WITH_STRATAGEM_KEY: source.UNRELENTING_ADVANCE_ID,
            PAID_DISEMBARK_KEY: {
                "cargo_keyword": "KHORNE BERZERKERS",
                "surge_bonus_inches": source.FURY_UNLEASHED_SURGE_BONUS_INCHES,
            },
        },
    )


def _paid_disembark_record(
    *,
    rule: RuleIR,
    stratagem_id: str,
    name: str,
    phase: BattlePhase,
    trigger: TimingTriggerKind,
    when: str,
    target: str,
    target_policy: str,
    metadata: dict[str, JsonValue],
) -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=f"{rule.source_id}:{trigger.value}",
        definition=StratagemDefinition(
            stratagem_id=stratagem_id,
            name=name,
            source_id=rule.source_id,
            command_point_cost=1,
            category=StratagemCategory.STRATEGIC_PLOY,
            when_descriptor=when,
            target_descriptor=target,
            effect_descriptor=rule.normalized_text,
            restrictions_descriptor="Goretrack Onslaught Stratagem.",
            timing=StratagemTimingDescriptor(trigger_kind=trigger, phase=phase),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=target_policy,
                required_keywords=("RHINO",),
                required_faction_keywords=(faction.WORLD_EATERS_FACTION_KEYWORD,),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value({"rule_ir": rule.to_payload(), **metadata}),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.DETACHMENT_ID,
    )
