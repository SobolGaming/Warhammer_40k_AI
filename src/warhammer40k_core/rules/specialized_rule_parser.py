from __future__ import annotations

from warhammer40k_core.rules.leading_protection_parser import compile_leading_protection
from warhammer40k_core.rules.nested_attack_reroll_parser import compile_nested_attack_reroll_clauses
from warhammer40k_core.rules.post_shoot_charge_target_parser import (
    compile_post_shoot_charge_target_clauses,
)
from warhammer40k_core.rules.post_shoot_movement_status_parser import (
    compile_post_shoot_movement_status_clauses,
)
from warhammer40k_core.rules.rule_ir import RuleClause
from warhammer40k_core.rules.rule_parser_selected_target_extensions import (
    compile_fortification_engagement_clauses,
)
from warhammer40k_core.rules.selected_to_fight_risk_parser import (
    compile_selected_to_fight_risk_clauses,
)
from warhammer40k_core.rules.unit_split_parser import compile_prebattle_split_clauses


def compile_specialized_rule_clauses(
    *,
    source_id: str,
    normalized_text: str,
) -> tuple[RuleClause, ...] | None:
    protection = compile_leading_protection(source_id=source_id, normalized_text=normalized_text)
    if protection is not None:
        return protection
    nested = compile_nested_attack_reroll_clauses(
        source_id=source_id, normalized_text=normalized_text
    )
    if nested is not None:
        return nested
    split = compile_prebattle_split_clauses(source_id=source_id, normalized_text=normalized_text)
    if split is not None:
        return split
    compiled = compile_post_shoot_charge_target_clauses(
        source_id=source_id,
        normalized_text=normalized_text,
    )
    if compiled is not None:
        return compiled
    movement_status = compile_post_shoot_movement_status_clauses(
        source_id=source_id, normalized_text=normalized_text
    )
    if movement_status is not None:
        return movement_status
    fortification = compile_fortification_engagement_clauses(
        source_id=source_id, normalized_text=normalized_text
    )
    if fortification is not None:
        return fortification
    return compile_selected_to_fight_risk_clauses(
        source_id=source_id,
        normalized_text=normalized_text,
    )
