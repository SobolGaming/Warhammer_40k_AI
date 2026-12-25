"""December v1008 Stratagems granting weapon abilities to the selected rules unit."""

from functools import cache
from hashlib import sha256

import msgspec

from warhammer40k_core.core.detachment import StratagemDefinition
from warhammer40k_core.core.weapon_profiles import WeaponKeyword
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
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

_DIGEST = "c211281ff013a9f7bb294149e7d5b59872aa55acc4b20041b5f14d3159c5a8e6"


class WeaponGrant(msgspec.Struct, frozen=True):
    key: str
    label: str
    owner: str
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
    required: tuple[str, ...]
    any_of: tuple[str, ...]
    faction: tuple[str, ...]
    phases: tuple[str, ...]
    keyword: WeaponKeyword
    charged: bool
    # View, occurrence, raw batch, digest, card index and half-open node range.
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
            timing_tags=self.phases,
        )

    def rule(self, phase: str) -> RuleIR:
        if phase not in self.phases:
            raise SourcePackageArtifactError("Weapon grant has no such activation window.")
        span = TextSpan(text=self.effect, start=0, end=len(self.effect))
        parameters = [
            RuleParameter("attack_role", "attacker"),
            RuleParameter("weapon_scope", "ranged" if phase == "shooting" else "melee"),
            RuleParameter("weapon_ability", self.keyword.value),
        ]
        if self.keyword is WeaponKeyword.SUSTAINED_HITS:
            parameters.append(RuleParameter("weapon_ability_value", 1))
        # Core 01.02.02 supplies end of phase for a unit effect without an explicit duration.
        return RuleIR(
            rule_id=f"{self.card.source_id}:{phase}",
            source_id=self.card.source_id,
            normalized_text=self.effect,
            parser_version="reviewed-v1008-weapon-grant-v1",
            clauses=(
                RuleClause(
                    clause_id=f"{self.card.stratagem_id}:{phase}",
                    source_span=span,
                    target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                    effects=(
                        RuleEffectSpec(
                            RuleEffectKind.GRANT_WEAPON_ABILITY, span, tuple(parameters)
                        ),
                    ),
                ),
            ),
        )


class _Inventory(msgspec.Struct):
    cards: tuple[WeaponGrant, ...]


@cache
def grants() -> tuple[WeaponGrant, ...]:
    raw = package_artifact_bytes(__name__.rpartition(".")[0], "december_2026/weapon-grants.json")
    if sha256(raw).hexdigest() != _DIGEST:
        raise SourcePackageArtifactError("December weapon grant inventory drifted.")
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
            or (p.owner, p.key) not in {(c[0], c[1]) for c in p.captures}
            or p.parent
            not in (
                f"faction-app:{p.owner}:detachment:{p.detachment}",
                f"faction-app:{p.owner}:detachment:{p.detachment}:v1008:{p.page_sha256}",
            )
        ):
            raise SourcePackageArtifactError("December weapon grant parent or span drifted.")
    return cards
