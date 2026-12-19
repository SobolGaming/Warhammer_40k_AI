"""Shared December pack v1.5 page 5 RuleIR for Twilight Flickers coverage and play."""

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

PREFIX = "gw-11e-aeldari-faction-pack-2026-12:twilight-flickers"
PRESAGED = "presaged-rehearsal"
CAPTIVATING = "captivating-performance"
MIRAGE = "phantasmal-mirage"


def presaged_rehearsal() -> RuleIR:
    effect = "Your unit's melee attacks have [Lance]."
    return _weapon_rule(
        PRESAGED,
        effect,
        (RuleParameter("weapon_scope", "melee"), RuleParameter("weapon_ability", "Lance")),
        "phase",
    )


def captivating_performance() -> RuleIR:
    effect = "Select one objective your unit is controlling. That objective is secured."
    return _status_rule(
        CAPTIVATING,
        effect,
        (
            RuleParameter("status", "sticky_objective_control"),
            RuleParameter("objective_selection", "selected_controlled_objective_marker"),
            RuleParameter("sticky_effect_kind", "secured"),
        ),
        "battle",
    )


def phantasmal_mirage() -> RuleIR:
    move = 'Your unit can make a Normal move of up to D6".'
    restriction = "Your unit is not eligible to declare a charge until the end of the turn."
    text = f"{move}\n{restriction}"
    move_span = TextSpan(start=0, end=len(move), text=move)
    restriction_span = TextSpan(start=len(text) - len(restriction), end=len(text), text=restriction)
    return RuleIR(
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


_DESCRIPTORS = {
    f"phase17e:stratagem:aeldari:twilight-flickers:{key}": factory
    for key, factory in (
        (PRESAGED, presaged_rehearsal),
        (CAPTIVATING, captivating_performance),
        (MIRAGE, phantasmal_mirage),
    )
}


def coverage_rule_ir_by_descriptor_id(descriptor_id: str) -> RuleIR | None:
    factory = _DESCRIPTORS.get(descriptor_id)
    return None if factory is None else factory()
