from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Self, TypedDict

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.rules.leading_attack_reroll_source import (
    bind_unit_attack_rerolls,
)
from warhammer40k_core.rules.objective_retention_source import command_end_objective_retention_ir
from warhammer40k_core.rules.objective_rule_patterns import UNIT_OBJECTIVE_INSTEAD_RE
from warhammer40k_core.rules.parsed_tokens import (
    ParsedRuleText,
    ParsedRuleTextPayload,
    RuleTokenError,
    TextSpan,
)
from warhammer40k_core.rules.psychic_ability_identity import bind_psychic_level_at_source_boundary
from warhammer40k_core.rules.rule_ir import (
    RuleEffectKind,
    RuleIR,
    RuleIRPayload,
    RuleTargetKind,
    parameter_payload,
    parameters_from_pairs,
)
from warhammer40k_core.rules.rule_parser import RULE_PARSER_VERSION, parse_rule_ir
from warhammer40k_core.rules.source_data import RuleSourceText, RuleSourceTextPayload

RULE_COMPILER_VERSION = "phase17c-rule-compiler-v2"


class RuleCompilerError(ValueError):
    """Raised when Phase 17C rule compilation violates source-boundary invariants."""


class CompiledRuleSourcePayload(TypedDict):
    source_text: RuleSourceTextPayload
    rule_ir: RuleIRPayload
    compiler_version: str


@dataclass(frozen=True, slots=True)
class CompiledRuleSource:
    source_text: RuleSourceText
    rule_ir: RuleIR
    compiler_version: str = RULE_COMPILER_VERSION

    def __post_init__(self) -> None:
        if type(self.source_text) is not RuleSourceText:
            raise RuleCompilerError("CompiledRuleSource source_text must be RuleSourceText.")
        if type(self.rule_ir) is not RuleIR:
            raise RuleCompilerError("CompiledRuleSource rule_ir must be RuleIR.")
        if self.rule_ir.source_id != self.source_text.source_id:
            raise RuleCompilerError("CompiledRuleSource rule_ir source_id must match source_text.")
        if self.rule_ir.normalized_text != self.source_text.normalized_text:
            raise RuleCompilerError(
                "CompiledRuleSource rule_ir normalized_text must match source_text."
            )
        object.__setattr__(
            self,
            "compiler_version",
            _validate_identifier("compiler_version", self.compiler_version),
        )

    def to_payload(self) -> CompiledRuleSourcePayload:
        return {
            "source_text": self.source_text.to_payload(),
            "rule_ir": self.rule_ir.to_payload(),
            "compiler_version": self.compiler_version,
        }

    @classmethod
    def from_payload(
        cls,
        payload: CompiledRuleSourcePayload,
        *,
        source_keyword_sequence_parts: tuple[str, ...],
    ) -> Self:
        source_text = RuleSourceText.from_payload(payload["source_text"])
        compiled = cls(
            source_text=source_text,
            rule_ir=RuleIR.from_payload(payload["rule_ir"]),
            compiler_version=payload["compiler_version"],
        )
        expected = compile_rule_source_text(
            source_text,
            source_keyword_sequence_parts=source_keyword_sequence_parts,
        )
        if compiled.rule_ir.to_payload() != expected.rule_ir.to_payload():
            raise RuleCompilerError("CompiledRuleSource payload contains stale rule_ir.")
        return compiled


def compile_rule_source_text(
    source_text: RuleSourceText,
    *,
    source_keyword_sequence_parts: tuple[str, ...],
) -> CompiledRuleSource:
    if type(source_text) is not RuleSourceText:
        raise RuleCompilerError("Rule compiler requires RuleSourceText.")
    return CompiledRuleSource(
        source_text=source_text,
        rule_ir=compile_normalized_rule_text(
            source_id=source_text.source_id,
            normalized_text=source_text.normalized_text,
            parsed_tokens=source_text.parsed_tokens,
            source_keyword_sequence_parts=source_keyword_sequence_parts,
        ),
    )


def compile_rule_source_texts(
    source_texts: tuple[RuleSourceText, ...],
    *,
    source_keyword_sequence_parts: tuple[str, ...],
) -> tuple[CompiledRuleSource, ...]:
    if type(source_texts) is not tuple:
        raise RuleCompilerError("Rule compiler source_texts must be a tuple.")
    compiled = tuple(
        compile_rule_source_text(
            source_text,
            source_keyword_sequence_parts=source_keyword_sequence_parts,
        )
        for source_text in source_texts
    )
    seen: set[str] = set()
    for source in compiled:
        if source.source_text.source_id in seen:
            raise RuleCompilerError("Rule compiler source_texts must not duplicate source IDs.")
        seen.add(source.source_text.source_id)
    return tuple(sorted(compiled, key=lambda source: source.source_text.source_id))


def _bind_unit_objective_instead(rule: RuleIR) -> RuleIR:
    match = UNIT_OBJECTIVE_INSTEAD_RE.fullmatch(rule.normalized_text)
    if match is None:
        return rule
    roll = match["roll"].lower()
    first = rule.clauses[0]
    if (
        len(rule.clauses) != 2
        or first.target is None
        or first.target.kind is not RuleTargetKind.THIS_UNIT
        or first.conditions
        or first.duration is not None
        or not first.is_supported
        or len(first.effects) != 1
        or first.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
        or parameter_payload(first.effects[0].parameters)
        != {"roll_type": roll, "reroll_unmodified_value": 1}
    ):
        raise RuleCompilerError("Objective reroll and parsed base permission disagree.")
    full = TextSpan(text=rule.normalized_text, start=0, end=len(rule.normalized_text))
    effect = replace(
        first.effects[0],
        source_span=full,
        parameters=parameters_from_pairs(
            (
                ("roll_type", roll),
                ("reroll_unmodified_value", 1),
                ("mandatory_on_one", True),
                ("full_reroll_if_target_within_objective_range", True),
            )
        ),
    )
    template = (
        "phase17c:conditional-objective-hit-reroll"
        if roll == "hit"
        else "phase17n:conditional-objective-wound-reroll"
    )
    bound = replace(first, source_span=full, template_id=template, trigger=None, effects=(effect,))
    return replace(rule, clauses=(bound,), diagnostics=())


def compile_normalized_rule_text(
    *,
    source_id: str,
    normalized_text: str,
    parsed_tokens: ParsedRuleText,
    source_keyword_sequence_parts: tuple[str, ...],
) -> RuleIR:
    if type(parsed_tokens) is not ParsedRuleText:
        raise RuleCompilerError(
            "compile_normalized_rule_text parsed_tokens must be ParsedRuleText."
        )
    if parsed_tokens.normalized_text != normalized_text:
        raise RuleCompilerError("compile_normalized_rule_text parsed tokens are stale.")
    parsed_rule = parse_rule_ir(
        source_id=source_id,
        parsed_text=parsed_tokens,
        source_keyword_sequence_parts=source_keyword_sequence_parts,
    )
    objective_retention = command_end_objective_retention_ir(
        source_id=parsed_rule.source_id, normalized_text=normalized_text
    )
    return bind_psychic_level_at_source_boundary(
        objective_retention or bind_unit_attack_rerolls(_bind_unit_objective_instead(parsed_rule))
    )


def compile_normalized_rule_text_payload(
    *,
    source_id: str,
    normalized_text: str,
    parsed_tokens: ParsedRuleTextPayload,
    source_keyword_sequence_parts: tuple[str, ...],
) -> RuleIR:
    try:
        parsed = ParsedRuleText.from_payload(parsed_tokens)
    except RuleTokenError as exc:
        raise RuleCompilerError("Parsed rule-text payload is invalid.") from exc
    return compile_normalized_rule_text(
        source_id=source_id,
        normalized_text=normalized_text,
        parsed_tokens=parsed,
        source_keyword_sequence_parts=source_keyword_sequence_parts,
    )


def compiler_identity_payload() -> dict[str, str]:
    return {
        "compiler_version": RULE_COMPILER_VERSION,
        "parser_version": RULE_PARSER_VERSION,
        "ir_schema_version": "phase17c-rule-ir-v1",
    }


_validate_identifier = IdentifierValidator(RuleCompilerError)
