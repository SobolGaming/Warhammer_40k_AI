"""December EC observations. Carnival retains its Legions of Excess source identity."""

import hashlib
from dataclasses import replace
from functools import cache

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.detachment import (
    DetachmentDefinition,
    EnhancementDefinition,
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
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.ec_detachments_v1008 import (
    FACTION,
    PREFIX,
    Card,
)

_AUDIT_SHA256 = "24866731bb9754c2d35325a18a240a8deb8071b51e2f77414e3ffc281cba6348"
_PACKAGE_NAME = "reviewed-december-v1008-ec-additional-detachments"


def _validated_capture(raw: bytes) -> FactionSourceAudit:
    if hashlib.sha256(raw).hexdigest() != _AUDIT_SHA256:
        raise FactionSourceError("December EC detachment observation bytes drifted.")
    return validate_faction_source_audit_bytes(raw)


@cache
def source_audit() -> FactionSourceAudit:
    return _validated_capture(
        package_artifact_bytes(
            __name__.rpartition(".")[0], "december_2026/ec-additional-detachments.json"
        )
    )


@cache
def faction_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(source_audit(), package_name=_PACKAGE_NAME)


PEERLESS = "peerless-bladesmen"
RAPID = "rapid-evisceration"
DEFT_PARRY = Card(
    PEERLESS,
    "DEFT PARRY",
    "One EMPEROR\u2019S CHILDREN unit from your army that was selected as "
    "the target of one or more of the attacking unit\u2019s attacks.",
    "Fight phase just after an enemy unit has selected its targets.",
    "Until the end of the phase, each time an attack targets your unit, "
    "subtract 1 from the Hit roll.",
)
CRUEL_BLADESMAN = Card(
    PEERLESS,
    "CRUEL BLADESMAN",
    "One EMPEROR\u2019S CHILDREN unit from your army that made a Charge move this turn "
    "and has not been selected to fight this phase.",
    "Fight phase.",
    "Until the end of the phase, improve the Armour Penetration characteristic of melee "
    "weapons equipped by models in your unit by 1.",
)
PEERLESS_CARDS = (CRUEL_BLADESMAN, DEFT_PARRY)
RULES = {PEERLESS: "exquisite-swordsmanship", RAPID: "mechanised-murder"}


def detachment_catalog(base: ArmyCatalog) -> ArmyCatalog:
    """Opt in only to implemented rules and options. Preserve the original roster catalog."""
    faction_package()
    faction = december.source_package().faction_by_id(FACTION)
    rows = tuple(row for row in faction.detachments if row.detachment_id in RULES)
    (distortion,) = (
        option
        for row in rows
        if row.detachment_id == PEERLESS
        for option in row.enhancements
        if option.enhancement_id == "distortion"
    )
    return replace(
        base,
        catalog_id="december-ec-v1008-peerless-rapid",
        detachments=(
            *base.detachments,
            *(
                DetachmentDefinition(
                    detachment_id=row.detachment_id,
                    canonical_detachment_id=row.detachment_id,
                    faction_id=FACTION,
                    name=row.name,
                    source_ids=(
                        row.source_id,
                        f"faction-app:{FACTION}:detachment:{row.detachment_id}",
                    ),
                    rule_source_ids=(f"{PREFIX}:{row.detachment_id}:{RULES[row.detachment_id]}",),
                    stratagem_ids=tuple(card.key for card in PEERLESS_CARDS)
                    if row.detachment_id == PEERLESS
                    else (),
                    detachment_point_cost=row.detachment_point_cost,
                    force_disposition_ids=row.allowed_force_disposition_ids,
                    enhancement_ids=(distortion.enhancement_id,)
                    if row.detachment_id == PEERLESS
                    else (),
                )
                for row in rows
            ),
        ),
        stratagems=(
            *base.stratagems,
            *(
                StratagemDefinition(
                    stratagem_id=card.key,
                    name=card.name,
                    source_id=card.source_id,
                    command_point_cost=1,
                )
                for card in PEERLESS_CARDS
            ),
        ),
        enhancements=(
            *base.enhancements,
            EnhancementDefinition(
                enhancement_id=distortion.enhancement_id,
                name=distortion.name,
                points=distortion.points,
                source_id=distortion.source_id,
                target_required_faction_keywords=("EMPEROR'S CHILDREN",),
            ),
        ),
    )
