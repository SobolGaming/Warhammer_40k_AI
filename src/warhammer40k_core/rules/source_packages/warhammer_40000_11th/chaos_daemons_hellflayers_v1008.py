"""Reviewed physical Hellflayers. Stock chariot pair with generic completed-charge modifiers."""

from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256
from typing import cast

from warhammer40k_core.core.attachment_eligibility import (
    AttachmentEligibility,
    AttachmentRole,
    AttachmentTargetEligibility,
)
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetDefinition,
)
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
    parameters_from_pairs,
)
from warhammer40k_core.rules.rule_template_ids import CHARACTERISTIC_MODIFIER_TEMPLATE_ID
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import chaos_daemons_sources_v1008 as sources
from . import chaos_daemons_tormentbringer_v1008 as chariot
from . import mfm_2026_12 as prices

PAGE = "faction-app:chaos-daemons:datasheet:hellflayers"
PHYSICAL = "000001144:hellflayer"
UNIT = "000001144"
SOURCE = "40k-app:v1008:chaos-daemons:hellflayers"
CHARGE = "000001144:cutting-down-the-foe"
LEADER = "000004100"
ALLOWANCE = "gw-11e-mfm-2026-12:faction:chaos-daemons:unit:units-tormentbringer:leader"


def component() -> tuple[DatasheetDefinition, tuple[Wargear, ...], ModelGeometryCatalogRecord]:
    package = __name__.rpartition(".")[0]
    raw = package_artifact_bytes(package, "december_2026/hellflayers-v1008.json")
    geometry = package_artifact_bytes(package, "december_2026/hellflayers-geometry.json")
    if (
        sha256(raw).hexdigest()
        != "8b185e4f233c17853ab85a865c10f72e397b664540467b6e4218da9b6249823d"
        or sha256(geometry).hexdigest()
        != "51770d7dd04d922fdd638636426b35d5628e8ae3dcdff06cbe92fdf8e9c84faa"
    ):
        raise SourcePackageArtifactError("Hellflayer stock or provisional geometry drifted.")
    data = json.loads(raw)
    sheet = DatasheetDefinition.from_payload(data["datasheet"])
    gear = tuple(Wargear.from_payload(item) for item in data["wargear"])
    shape = ModelGeometryCatalogRecord.from_payload(json.loads(geometry)["geometry"])
    source = sources.source_package(sources.HELLFLAYERS_ID).source_catalog.source_text_by_id(PAGE)
    (ability,) = (item for item in sheet.abilities if item.ability_id == CHARGE)
    if (
        data["source_id"] != PAGE
        or sheet.datasheet_id != UNIT
        or sheet.source_ids != (SOURCE,)
        or shape.model_profile_id != PHYSICAL
        or tuple(m.model_profile_id for m in sheet.model_profiles) != (PHYSICAL,)
        or ability.source_id != SOURCE + ":" + CHARGE
        or ability.effect_description not in source.raw_text
        or ability.support is not CatalogAbilitySupport.UNSUPPORTED
        or ability.rule_ir_payload is not None
    ):
        raise SourcePackageArtifactError("Hellflayers physical component does not match its page.")
    text = ability.effect_description
    if (
        sha256(text.encode()).hexdigest()
        != "1ca4a2fbe4d3f7684b3e0468d225061fa75b174a5f704b19bb64298428fd85b7"
    ):
        raise SourcePackageArtifactError("The completed-charge clause changed.")
    span = TextSpan(text, 0, len(text))
    clauses = tuple(
        RuleClause(
            clause_id=f"{ability.source_id}:clause:{index:03d}",
            template_id=CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
            source_span=span,
            trigger=RuleTrigger(
                RuleTriggerKind.TIMING_WINDOW,
                span,
                parameters_from_pairs(
                    (
                        ("edge", "after"),
                        ("phase", "charge"),
                        ("subject", "this_unit"),
                        ("timing_window", "charge_move_end"),
                    )
                ),
            ),
            target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
            duration=RuleDuration(
                RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                span,
                parameters_from_pairs((("endpoint", "turn"), ("boundary", "end"))),
            ),
            effects=(
                RuleEffectSpec(
                    RuleEffectKind.MODIFY_CHARACTERISTIC,
                    span,
                    parameters_from_pairs(
                        (
                            ("characteristic", characteristic.value),
                            ("delta", 1),
                            ("weapon_scope", "melee"),
                        )
                    ),
                ),
            ),
        )
        for index, characteristic in enumerate((Characteristic.STRENGTH, Characteristic.DAMAGE), 1)
    )
    ir = RuleIR(
        rule_id=f"{ability.source_id}:rule-ir",
        source_id=ability.source_id,
        normalized_text=text,
        parser_version="reviewed-v1008",
        clauses=clauses,
    )
    bound = replace(
        ability,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )
    return (
        replace(sheet, abilities=tuple(bound if a is ability else a for a in sheet.abilities)),
        gear,
        shape,
    )


def linked_components() -> tuple[
    tuple[DatasheetDefinition, DatasheetDefinition],
    tuple[Wargear, ...],
    tuple[ModelGeometryCatalogRecord, ModelGeometryCatalogRecord],
]:
    """Only the December Tormentbringer on its reviewed stock chariot may lead this unit."""
    solo, leader_gear, leader_shape = chariot.component()
    guard, guard_gear, guard_shape = component()
    faction = prices.source_package().faction_by_id("chaos-daemons")
    allowance = faction.unit_by_id("tormentbringer").leader_allowance
    if (
        solo.datasheet_id != LEADER
        or solo.attachment_eligibilities
        or guard.datasheet_id != UNIT
        or allowance is None
        or allowance.source_id != ALLOWANCE
        or allowance.allowed_bodyguard_unit_ids != (faction.unit_by_id("hellflayers").unit_id,)
    ):
        raise SourcePackageArtifactError("December chariot attachment authority drifted.")
    target = AttachmentTargetEligibility(
        bodyguard_datasheet_id=guard.datasheet_id,
        source_ids=(*solo.source_ids, *guard.source_ids, allowance.source_id),
    )
    linked = replace(
        solo,
        attachment_eligibilities=(AttachmentEligibility(AttachmentRole.LEADER, (target,)),),
    )
    return (linked, guard), (*leader_gear, *guard_gear), (leader_shape, guard_shape)
