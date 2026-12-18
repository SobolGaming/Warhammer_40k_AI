"""Twilight Flickers stratagems. December pack v1.5, page 5."""

from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems_generic_metadata import (
    CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
    EFFECT_SELECTION_KIND_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CONTROLLED_OBJECTIVE_UNIT_TARGET_POLICY_ID,
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    JUST_SHOT_UNIT_TARGET_POLICY_ID,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
)

from .rule import DETACHMENT_ID, HARLEQUINS

CONTRIBUTION_ID = "warhammer_40000_11th:aeldari:twilight_flickers:stratagems"
PREFIX = "gw-11e-aeldari-faction-pack-2026-12:twilight-flickers"
PRESAGED = "presaged-rehearsal"
CAPTIVATING = "captivating-performance"
MIRAGE = "phantasmal-mirage"
TROUPE = "TROUPE"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            _presaged_rehearsal(),
            _captivating_performance(),
            _phantasmal_mirage(),
        ),
    )


def _presaged_rehearsal() -> StratagemCatalogRecord:
    effect = "Your unit's melee attacks have [Lance]."
    return _record(
        key=PRESAGED,
        name="Presaged Rehearsal",
        category=StratagemCategory.BATTLE_TACTIC,
        when="Fight phase, when a friendly Troupe unit is selected to fight.",
        target="That Troupe unit.",
        effect=effect,
        phase=BattlePhase.FIGHT,
        trigger=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT,
        policy=SELECTED_TO_FIGHT_TARGET_POLICY_ID,
        keywords=(TROUPE,),
        faction_keywords=(),
        metadata={},
        rule=_weapon_rule(
            PRESAGED,
            effect,
            (RuleParameter("weapon_scope", "melee"), RuleParameter("weapon_ability", "Lance")),
            "phase",
        ),
    )


def _captivating_performance() -> StratagemCatalogRecord:
    effect = "Select one objective your unit is controlling. That objective is secured."
    return _record(
        key=CAPTIVATING,
        name="Captivating Performance",
        category=StratagemCategory.STRATEGIC_PLOY,
        when="End of your Movement phase.",
        target="One friendly Troupe unit.",
        effect=effect,
        phase=BattlePhase.MOVEMENT,
        trigger=TimingTriggerKind.END_PHASE,
        policy=CONTROLLED_OBJECTIVE_UNIT_TARGET_POLICY_ID,
        keywords=(TROUPE,),
        faction_keywords=(),
        metadata={
            "requires_own_turn": True,
            EFFECT_SELECTION_KIND_KEY: CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
        },
        rule=_status_rule(
            CAPTIVATING,
            effect,
            (
                RuleParameter("status", "sticky_objective_control"),
                RuleParameter("objective_selection", "selected_controlled_objective_marker"),
                RuleParameter("sticky_effect_kind", "secured"),
            ),
            "battle",
        ),
    )


def _phantasmal_mirage() -> StratagemCatalogRecord:
    move = 'Your unit can make a Normal move of up to D6".'
    restriction = "Your unit is not eligible to declare a charge until the end of the turn."
    text = f"{move}\n{restriction}"
    move_span = TextSpan(start=0, end=len(move), text=move)
    restriction_span = TextSpan(start=len(text) - len(restriction), end=len(text), text=restriction)
    rule = RuleIR(
        rule_id=f"{PREFIX}:{MIRAGE}",
        source_id=f"{PREFIX}:{MIRAGE}",
        normalized_text=text,
        parser_version="december-pack-v1.5",
        clauses=(
            RuleClause(
                clause_id=f"{MIRAGE}-move",
                source_span=move_span,
                target=RuleTargetSpec(kind=RuleTargetKind.THIS_UNIT, source_span=move_span),
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.GRANT_ABILITY,
                        source_span=move_span,
                        parameters=(
                            RuleParameter("ability", "triggered_normal_move"),
                            RuleParameter("movement_kind", "triggered"),
                            RuleParameter("movement_mode", "normal"),
                            RuleParameter("roll_quantity", 1),
                            RuleParameter("roll_sides", 6),
                            RuleParameter("distance_bonus", 0),
                            RuleParameter("allow_battle_shocked", False),
                            RuleParameter("allow_within_engagement_range", False),
                            RuleParameter("optional", True),
                            RuleParameter("one_per_phase", False),
                            RuleParameter("replay_effect_kind", "phantasmal_mirage_move"),
                        ),
                    ),
                ),
            ),
            RuleClause(
                clause_id=f"{MIRAGE}-charge",
                source_span=restriction_span,
                target=RuleTargetSpec(kind=RuleTargetKind.THIS_UNIT, source_span=restriction_span),
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
                        source_span=restriction_span,
                        parameters=(
                            RuleParameter("status", "unit_action_restriction"),
                            RuleParameter("effect_kind", "phantasmal_mirage_charge_forbidden"),
                            RuleParameter("charge_forbidden", True),
                            RuleParameter("embark_transport_forbidden", False),
                        ),
                    ),
                ),
                duration=_until(restriction_span, "turn"),
            ),
        ),
    )
    return _record(
        key=MIRAGE,
        name="Phantasmal Mirage",
        category=StratagemCategory.STRATEGIC_PLOY,
        when="Your Shooting phase, when a friendly Harlequins Vehicle unit has shot.",
        target="That Harlequins Vehicle unit.",
        effect=text,
        phase=BattlePhase.SHOOTING,
        trigger=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
        policy=JUST_SHOT_UNIT_TARGET_POLICY_ID,
        keywords=("VEHICLE",),
        faction_keywords=(HARLEQUINS,),
        metadata={"requires_own_turn": True},
        rule=rule,
    )


def _weapon_rule(
    key: str,
    effect: str,
    parameters: tuple[RuleParameter, ...],
    endpoint: str,
) -> RuleIR:
    span = TextSpan(start=0, end=len(effect), text=effect)
    return RuleIR(
        rule_id=f"{PREFIX}:{key}",
        source_id=f"{PREFIX}:{key}",
        normalized_text=effect,
        parser_version="december-pack-v1.5",
        clauses=(
            RuleClause(
                clause_id=f"{key}-effect",
                source_span=span,
                target=RuleTargetSpec(kind=RuleTargetKind.THIS_UNIT, source_span=span),
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.GRANT_WEAPON_ABILITY,
                        source_span=span,
                        parameters=(RuleParameter("attack_role", "attacker"), *parameters),
                    ),
                ),
                duration=_until(span, endpoint),
            ),
        ),
    )


def _status_rule(
    key: str,
    effect: str,
    parameters: tuple[RuleParameter, ...],
    endpoint: str,
) -> RuleIR:
    span = TextSpan(start=0, end=len(effect), text=effect)
    return RuleIR(
        rule_id=f"{PREFIX}:{key}",
        source_id=f"{PREFIX}:{key}",
        normalized_text=effect,
        parser_version="december-pack-v1.5",
        clauses=(
            RuleClause(
                clause_id=f"{key}-effect",
                source_span=span,
                target=RuleTargetSpec(kind=RuleTargetKind.THIS_UNIT, source_span=span),
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
                        source_span=span,
                        parameters=parameters,
                    ),
                ),
                duration=_until(span, endpoint),
            ),
        ),
    )


def _until(span: TextSpan, endpoint: str) -> RuleDuration:
    return RuleDuration(
        kind=RuleDurationKind.UNTIL_TIMING_ENDPOINT,
        source_span=span,
        parameters=(RuleParameter("endpoint", endpoint),),
    )


def _record(
    *,
    key: str,
    name: str,
    category: StratagemCategory,
    when: str,
    target: str,
    effect: str,
    phase: BattlePhase,
    trigger: TimingTriggerKind,
    policy: str,
    keywords: tuple[str, ...],
    faction_keywords: tuple[str, ...],
    metadata: dict[str, JsonValue],
    rule: RuleIR,
) -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=f"{PREFIX}:{key}:{phase.value}",
        definition=StratagemDefinition(
            stratagem_id=key,
            name=name,
            source_id=f"{PREFIX}:{key}",
            command_point_cost=1,
            category=category,
            when_descriptor=when,
            target_descriptor=target,
            effect_descriptor=effect,
            restrictions_descriptor=target,
            timing=StratagemTimingDescriptor(trigger_kind=trigger, phase=phase),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=policy,
                required_keywords=keywords,
                required_faction_keywords=faction_keywords,
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload={
                **metadata,
                "rule_ir": validate_json_value(rule.to_payload()),
            },
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=DETACHMENT_ID,
    )
