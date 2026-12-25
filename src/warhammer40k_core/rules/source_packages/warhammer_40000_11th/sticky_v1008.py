"""Reviewed Movement phase Secured Stratagems from the December v1008 captures."""

from functools import cache
from hashlib import sha256
from typing import Literal

import msgspec

from warhammer40k_core.core.detachment import StratagemDefinition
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
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

_DIGEST = "ece8cb0ca415383cafcf0c9903e7c04076e4c2f409fc8c28004f3fcc0b678da5"


class StickyProfile(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    key: str
    owner: str
    label: str
    detachment: str
    parent: str
    page_sha256: str
    span: tuple[int, int]
    sha256: str
    name: str
    heading: str
    target: str
    when: str
    effect: str
    cost: int
    faction: tuple[str, ...]
    required: tuple[str, ...]
    any_of: tuple[str, ...]
    excluded: tuple[str, ...]
    start: bool
    cargo: bool
    # View, occurrence, capture file, digest, card index and half-open node range.
    captures: tuple[tuple[str, str, str, str, int, int, int], ...]

    @property
    def views(self) -> tuple[str, ...]:
        return tuple(c[0] for c in self.captures)

    @property
    def card(self) -> StratagemDefinition:
        return StratagemDefinition(
            stratagem_id=f"v1008:{self.owner}:{self.detachment}:{self.sha256}",
            source_id=f"{self.parent}:v1008:stratagem:{self.sha256}",
            name=self.name,
            command_point_cost=self.cost,
            timing_tags=("movement",),
        )

    def rule(self) -> RuleIR:
        span = TextSpan(text=self.effect, start=0, end=len(self.effect))
        effect = RuleEffectSpec(
            RuleEffectKind.SET_CONTEXTUAL_STATUS,
            span,
            (
                RuleParameter("status", "sticky_objective_control"),
                RuleParameter("objective_selection", "selected_controlled_objective_marker"),
                RuleParameter("sticky_effect_kind", "secured"),
            ),
        )
        return RuleIR(
            rule_id=f"{self.card.source_id}:rule",
            source_id=self.card.source_id,
            normalized_text=self.effect,
            parser_version="reviewed-v1008-secured-v1",
            clauses=(
                RuleClause(
                    clause_id=self.card.stratagem_id,
                    source_span=span,
                    target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                    effects=(effect,),
                    # Core 14.03 also ends Secured on opposing control at phase end.
                    duration=RuleDuration(
                        RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                        span,
                        (RuleParameter("endpoint", "battle"),),
                    ),
                ),
            ),
        )


class _Inventory(msgspec.Struct, forbid_unknown_fields=True):
    version: Literal["v1008"]
    cards: tuple[StickyProfile, ...]


@cache
def profiles() -> tuple[StickyProfile, ...]:
    raw = package_artifact_bytes(__name__.rpartition(".")[0], "december_2026/sticky.json")
    if sha256(raw).hexdigest() != _DIGEST:
        raise SourcePackageArtifactError("December Secured Stratagem inventory drifted.")
    cards = msgspec.json.decode(raw, type=_Inventory).cards
    for p in cards:
        source = "\n\n".join(
            (
                f"{p.name}\n{p.heading}\nTARGET",
                p.target,
                "WHEN",
                p.when,
                "EFFECT",
                p.effect,
                str(p.cost),
            )
        ).encode()
        if (
            sha256(source).hexdigest() != p.sha256
            or len(source) != p.span[1] - p.span[0]
            or len(p.views) != len(set(p.views))
            or (p.owner, p.key) not in {(c[0], c[1]) for c in p.captures}
            or p.parent != f"faction-app:{p.owner}:detachment:{p.detachment}"
        ):
            raise SourcePackageArtifactError("December Secured Stratagem parent or span drifted.")
    return cards
