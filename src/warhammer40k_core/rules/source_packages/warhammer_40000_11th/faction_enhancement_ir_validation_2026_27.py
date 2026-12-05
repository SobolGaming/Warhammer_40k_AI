"""Validate enhancement IR against a registered effect and template family."""

from __future__ import annotations

from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleIR
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_generic_ir_static_payloads_2026_27 as static_payloads,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import faction_subrules_2026_27


class Phase17FGenericIrSupportError(ValueError):
    """Raised when Phase 17F generic IR support metadata is inconsistent."""


def validate_supported_effect_family_ir(
    *,
    rule_ir: RuleIR,
    source_row: faction_subrules_2026_27.SourceEnhancementRow,
    expected_template_ids: frozenset[str],
    effect_kind: RuleEffectKind,
    effect_family_name: str,
    expected_effect_count: int,
) -> None:
    if not rule_ir.is_supported:
        raise Phase17FGenericIrSupportError(
            "Generic enhancement support row must deserialize to supported RuleIR."
        )
    template_ids = frozenset(
        clause.template_id for clause in rule_ir.clauses if clause.template_id is not None
    )
    if template_ids != expected_template_ids:
        raise Phase17FGenericIrSupportError(
            "Generic enhancement support row must use only its registered template family."
        )
    effect_count = 0
    for clause in rule_ir.clauses:
        if clause.unsupported_reason is not None or clause.diagnostics:
            raise Phase17FGenericIrSupportError(
                "Generic enhancement support row includes unsupported clause diagnostics."
            )
        for effect in clause.effects:
            if effect.kind is effect_kind:
                effect_count += 1
    if effect_count != expected_effect_count:
        raise Phase17FGenericIrSupportError(
            f"Generic enhancement support row has an unexpected {effect_family_name} effect count."
        )
    expected_source_id = (
        f"{static_payloads.SOURCE_PACKAGE_ID}:phase17e:{source_row.source_row_id}:source-text"
    )
    if rule_ir.source_id != expected_source_id:
        raise Phase17FGenericIrSupportError(
            "Generic enhancement support row produced an unexpected source ID."
        )
