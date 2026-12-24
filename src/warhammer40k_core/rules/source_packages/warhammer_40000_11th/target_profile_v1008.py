"""Reviewed December defensive Stratagems. Each inherited view uses the parent's card."""

import json
from functools import cache
from hashlib import sha256

import msgspec

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.detachment import StratagemDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.rules.mfm_source import MfmSourcePackage
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    APPLY_ON_ATTACK_ALLOCATION_PARAMETER,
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
from warhammer40k_core.rules.rule_templates import CHARACTERISTIC_MODIFIER_TEMPLATE_ID
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

_DIGEST = "2c99ab3aeee6aa9dbf4534741c4e10c8a8dfee4e43ee7d36e679e38bea6e7bde"


class TargetProfile(msgspec.Struct, frozen=True):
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
    faction_keyword: str
    required: tuple[str, ...]
    any_of: tuple[str, ...]
    excluded: tuple[str, ...]
    damage: bool
    ranged: bool
    objective: bool
    terrain: bool
    epic_deed: bool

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
            timing_tags=("shooting",) if self.ranged else ("shooting", "fight"),
        )

    def rule(self) -> RuleIR:
        span = TextSpan(text=self.effect, start=0, end=len(self.effect))
        characteristic = Characteristic.DAMAGE if self.damage else Characteristic.ARMOR_PENETRATION
        parameters = [
            RuleParameter("attack_role", "target"),
            RuleParameter("attacker_scope", "triggering_attacking_unit"),
            RuleParameter("characteristic", characteristic.value),
            RuleParameter("delta", -1 if self.damage else 1),
        ]
        if self.ranged:
            parameters.append(RuleParameter("weapon_scope", "ranged"))
        if self.damage:
            parameters.append(RuleParameter(APPLY_ON_ATTACK_ALLOCATION_PARAMETER, True))
        return RuleIR(
            rule_id=f"{self.card.source_id}:rule",
            source_id=self.card.source_id,
            normalized_text=self.effect,
            parser_version="reviewed-v1008-selected-target-v1",
            clauses=(
                RuleClause(
                    clause_id=self.card.stratagem_id,
                    template_id=CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
                    source_span=span,
                    target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                    effects=(
                        RuleEffectSpec(
                            RuleEffectKind.MODIFY_CHARACTERISTIC, span, tuple(parameters)
                        ),
                    ),
                    duration=RuleDuration(
                        RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                        span,
                        (RuleParameter("endpoint", "attacking_unit_attacks"),),
                    ),
                ),
            ),
        )


class _Inventory(msgspec.Struct):
    cards: tuple[TargetProfile, ...]


@cache
def profiles() -> tuple[TargetProfile, ...]:
    raw = package_artifact_bytes(__name__.rpartition(".")[0], "december_2026/target-profile.json")
    if sha256(raw).hexdigest() != _DIGEST:
        raise SourcePackageArtifactError("December defensive Stratagem source drifted.")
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
            raise SourcePackageArtifactError("December defensive Stratagem parent or span drifted.")
    return cards


@cache
def stock_control() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...], MfmSourcePackage]:
    """Scoped December pricing and stock control, separate from tournament roster admission."""
    raw = package_artifact_bytes(
        __name__.rpartition(".")[0], "december_2026/target-profile-stock.json"
    )
    if (
        sha256(raw).hexdigest()
        != "615901b210d143ea071d22843501c35d50c65bf04debfaf6d4b0e3cd097115b7"
    ):
        raise SourcePackageArtifactError("December stock control drifted.")
    data = json.loads(raw)
    return (
        ArmyCatalog.from_payload(data["stock_catalog"]),
        tuple(ModelGeometryCatalogRecord.from_payload(g) for g in data["geometries"]),
        MfmSourcePackage.from_payload(data["mfm"]),
    )
