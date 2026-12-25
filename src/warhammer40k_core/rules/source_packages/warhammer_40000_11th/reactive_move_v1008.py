"""Reviewed December reactive movement Stratagems. Each inherited view uses the parent's card."""

from functools import cache
from hashlib import sha256
from typing import Literal

import msgspec

from warhammer40k_core.core.detachment import StratagemDefinition
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
)
from warhammer40k_core.rules.rule_templates import GRANT_ABILITY_TEMPLATE_ID
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

_DIGEST = "ad40c246de7fd3fc50702d92010abf69270367be92c22b73d7e835e16001e94d"


class ReactiveMove(msgspec.Struct, frozen=True):
    owner: str
    detachment: str
    captures: tuple[tuple[str, str, str, int, int, int], ...]
    page_sha256: str
    parent: str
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
    trigger: Literal["nearby", "fall_back", "shot", "phase_end"]
    distance: Literal["fixed6", "d6", "d3_plus_3"]

    @property
    def event_key(self) -> str:
        return {
            "nearby": "trigger_event_id",
            "fall_back": "fall_back_completion_event_id",
            "shot": "attack_sequence_completed_event_id",
            "phase_end": "trigger_event_id",
        }[self.trigger]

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
            timing_tags=("shooting",) if self.trigger == "shot" else ("movement",),
        )

    def rule(self) -> RuleIR:
        span = TextSpan(text=self.effect, start=0, end=len(self.effect))
        parameters = [
            RuleParameter("ability", "triggered_normal_move"),
            RuleParameter("source_event_id_context_key", self.event_key),
        ]
        if self.distance == "fixed6":
            parameters.append(RuleParameter("fixed_distance_inches", 6))
        elif self.distance == "d6":
            parameters.append(RuleParameter("roll_sides", 6))
        # The paid triggered Normal move resolver rolls D3+3 when no override is given.
        return RuleIR(
            rule_id=f"{self.card.source_id}:rule",
            source_id=self.card.source_id,
            normalized_text=self.effect,
            parser_version="reviewed-v1008-reactive-move-v1",
            clauses=(
                RuleClause(
                    clause_id=self.card.stratagem_id,
                    template_id=GRANT_ABILITY_TEMPLATE_ID,
                    source_span=span,
                    target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                    effects=(
                        RuleEffectSpec(RuleEffectKind.GRANT_ABILITY, span, tuple(parameters)),
                    ),
                ),
            ),
        )


class _Inventory(msgspec.Struct):
    cards: tuple[ReactiveMove, ...]


@cache
def profiles() -> tuple[ReactiveMove, ...]:
    raw = package_artifact_bytes(__name__.rpartition(".")[0], "december_2026/reactive-move.json")
    if sha256(raw).hexdigest() != _DIGEST:
        raise SourcePackageArtifactError("December reactive movement Stratagem source drifted.")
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
            or p.owner not in p.views
            or p.parent != f"faction-app:{p.owner}:detachment:{p.detachment}"
        ):
            raise SourcePackageArtifactError(
                "December reactive movement Stratagem parent or span drifted."
            )
    return cards
