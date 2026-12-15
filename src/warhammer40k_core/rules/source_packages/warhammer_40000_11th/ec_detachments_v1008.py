"""Opt-in December detachment overlay. Reviewed v1008 clauses, MFM v1.7 pricing.

Both rendered pages are pinned independently of the original Chrome AX observations.
GW's 9 December v1.4 pack pp. 2-3 corroborates these gameplay effects.
Its HOST clause is absent from the app card. No pairing policy is inferred.
"""

import hashlib
from dataclasses import dataclass, replace
from functools import cache

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.detachment import (
    DetachmentDefinition,
    EnhancementDefinition,
    EnhancementSubtype,
    StratagemDefinition,
)
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import faction_source_package_from_audit
from warhammer40k_core.rules.source_evidence import RuleSourcePackage
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as december

FACTION = "emperors-children"
BRUTES = "elegant-brutes"
HOST = "frenzied-host"
PREFIX = "40k-app-v1008:emperors-children"
RULES = {BRUTES: "eager-to-kill", HOST: "frantic-focus"}


@dataclass(frozen=True, slots=True)
class Card:
    detachment: str
    name: str
    target: str
    when: str
    effect: str
    command_point_cost: int = 1

    @property
    def key(self) -> str:
        return self.name.lower().replace(" ", "-")

    @property
    def source_id(self) -> str:
        return f"{PREFIX}:{self.detachment}:{self.key}"


CARDS = (
    Card(
        BRUTES,
        "DELIGHT IN AGONY",
        "That EMPEROR\u2019S CHILDREN TERMINATOR unit.",
        "Your opponent\u2019s Shooting phase or the Fight phase, when an enemy "
        "unit targets a friendly EMPEROR\u2019S CHILDREN TERMINATOR unit.",
        "Attacks that target your unit with a S greater than your unit\u2019s T "
        "have -1 to wound rolls.",
    ),
    Card(
        BRUTES,
        "WARP PLUNGE",
        "One friendly unengaged EMPEROR\u2019S CHILDREN TERMINATOR unit.",
        "End of your opponent\u2019s Fight phase.",
        "Place your unit in strategic reserves.",
    ),
    Card(
        BRUTES,
        "PSYCHEDELIC SOULFLAME",
        "That EMPEROR\u2019S CHILDREN TERMINATOR unit",
        "Your Shooting phase or the Fight phase, when a friendly EMPEROR\u2019S "
        "CHILDREN TERMINATOR unit is selected to attack.",
        "Your unit\u2019s attacks have +2 S.",
    ),
    Card(
        HOST,
        "ABSOLUTE SENSORY OVERLOAD",
        "That EMPEROR\u2019S CHILDREN BATTLELINE unit.",
        "Your Shooting phase, when a friendly EMPEROR\u2019S CHILDREN "
        "BATTLELINE unit is selected to shoot.",
        "Those ranged attacks do not prevent your unit from being hidden.",
    ),
    Card(
        HOST,
        "AGONISED CACOPHONY",
        "One friendly EMPEROR\u2019S CHILDREN BATTLELINE unit.",
        "Start of your Shooting phase.",
        'Select one visible enemy unit within 12" of your unit. That enemy '
        'unit has +6" detection range.',
    ),
    Card(
        HOST,
        "POSSESSIVE MANIA",
        "That EMPEROR\u2019S CHILDREN BATTLELINE unit.",
        "Your opponent\u2019s Shooting phase or the Fight phase, when an enemy "
        "unit targets a friendly EMPEROR\u2019S CHILDREN BATTLELINE unit within "
        "range of an objective.",
        "Attacks that target your unit have -1 AP until that enemy unit has attacked.",
    ),
)
_BEARER = {
    "cacophonic-accompaniment": "LORD KAKOPHONIST",
    "frenzied-ferocity": "TERMINATOR SQUAD",
    "euphoric-crown": "LORD EXULTANT",
    "howling-plate": "LORD EXULTANT",
}


_AUDIT_SHA256 = "ad45d25e1f791d82d73431b35d516276be3a38bd1fbc188ee53a0f62e12ae72c"
_PACKAGE_NAME = "reviewed-december-v1008-ec-detachments"


def _validated_capture(raw: bytes) -> FactionSourceAudit:
    if hashlib.sha256(raw).hexdigest() != _AUDIT_SHA256:
        raise FactionSourceError("December EC detachment observation bytes drifted.")
    return validate_faction_source_audit_bytes(raw)


@cache
def source_audit() -> FactionSourceAudit:
    return _validated_capture(
        package_artifact_bytes(__name__.rpartition(".")[0], "december_2026/ec-detachments.json")
    )


@cache
def faction_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(source_audit(), package_name=_PACKAGE_NAME)


def detachment_catalog(base: ArmyCatalog) -> ArmyCatalog:
    faction_package()
    faction = december.source_package().faction_by_id(FACTION)
    rows = tuple(d for d in faction.detachments if d.detachment_id in (BRUTES, HOST))
    detachments = tuple(
        DetachmentDefinition(
            detachment_id=d.detachment_id,
            canonical_detachment_id=d.detachment_id,
            faction_id=FACTION,
            name=d.name,
            source_ids=(d.source_id, f"faction-app:{FACTION}:detachment:{d.detachment_id}"),
            rule_source_ids=(f"{PREFIX}:{d.detachment_id}:{RULES[d.detachment_id]}",),
            stratagem_ids=tuple(c.key for c in CARDS if c.detachment == d.detachment_id),
            detachment_point_cost=d.detachment_point_cost,
            force_disposition_ids=d.allowed_force_disposition_ids,
            enhancement_ids=tuple(e.enhancement_id for e in d.enhancements),
        )
        for d in rows
    )
    enhancements = tuple(
        EnhancementDefinition(
            enhancement_id=e.enhancement_id,
            name=e.name,
            points=e.points,
            source_id=e.source_id,
            subtypes=(EnhancementSubtype.UPGRADE,) if e.is_upgrade else (),
            target_required_faction_keywords=("EMPEROR'S CHILDREN",),
            target_required_keywords=() if e.is_upgrade else (_BEARER[e.enhancement_id],),
            target_unit_keywords_any=(_BEARER[e.enhancement_id],) if e.is_upgrade else (),
        )
        for d in rows
        for e in d.enhancements
    )
    return replace(
        base,
        catalog_id="december-ec-v1008",
        detachments=(*base.detachments, *detachments),
        enhancements=(*base.enhancements, *enhancements),
        stratagems=(
            *base.stratagems,
            *(
                StratagemDefinition(
                    stratagem_id=c.key, name=c.name, source_id=c.source_id, command_point_cost=1
                )
                for c in CARDS
            ),
        ),
    )
