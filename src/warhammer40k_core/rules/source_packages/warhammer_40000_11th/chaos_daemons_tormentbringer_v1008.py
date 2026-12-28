"""December solo Tormentbringer, limited to the reviewed chariot and default weapons."""

from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256
from typing import cast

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
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
    parameters_from_pairs,
)
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import chaos_daemons_sources_v1008 as sources

_PAGE = "40k-app:v1008:chaos-daemons:tormentbringer"
_ID = "000004100:hysterical-frenzy"


def component() -> tuple[DatasheetDefinition, tuple[Wargear, ...], ModelGeometryCatalogRecord]:
    package = __name__.rpartition(".")[0]
    raw = package_artifact_bytes(package, "december_2026/tormentbringer-solo-v1008.json")
    geometry = package_artifact_bytes(package, "december_2026/tormentbringer-geometry.json")
    if (
        sha256(raw).hexdigest()
        != "9434a8fe085aacf052f0ff964fc9d17dc02537ad05840f049a4831b97d227b86"
        or sha256(geometry).hexdigest()
        != "9a91cedc2529fe256c2badca761605f2e757bd0d9dbf133964d6959e1755ac66"
    ):
        raise SourcePackageArtifactError("Reviewed December chariot profile or geometry changed.")
    data = json.loads(raw)
    sheet = DatasheetDefinition.from_payload(data["datasheet"])
    shape = ModelGeometryCatalogRecord.from_payload(json.loads(geometry)["geometry"])
    arms = tuple(Wargear.from_payload(row) for row in data["wargear"])
    page = sources.source_package(sources.BOUNDED_ID).source_catalog.source_text_by_id(
        data["source_id"]
    )
    if (
        data["source_id"] != "faction-app:chaos-daemons:datasheet:tormentbringer"
        or sheet.source_ids != (_PAGE,)
        or sheet.datasheet_id != "000004100"
        or shape.model_profile_id != "000004100:tormentbringer"
        or sheet.attachment_eligibilities
        or any(
            a.source_id != f"{_PAGE}:{a.ability_id}" or a.effect_description not in page.raw_text
            for a in sheet.abilities
            if a.ability_id.startswith("000004100:")
        )
    ):
        raise SourcePackageArtifactError("Unexpected December solo chariot source.")
    (ability,) = (a for a in sheet.abilities if a.ability_id == _ID)
    text = ability.effect_description
    if (
        ability.support is not CatalogAbilitySupport.DESCRIPTOR_ONLY
        or ability.rule_ir_payload is not None
        or sha256(text.encode()).hexdigest()
        != "9ba931c784d4490a50147cd18bfa3f34259464d3babedd6f99da69448d124f2a"
    ):
        raise SourcePackageArtifactError("The unrolled unit Fight grant changed.")
    span = TextSpan(text, 0, len(text))
    clause = RuleClause(
        clause_id=f"{ability.source_id}:clause:001",
        template_id="retained-attack:model-destruction-grant",
        source_span=span,
        trigger=RuleTrigger(
            RuleTriggerKind.MODEL_DESTROYED,
            span,
            parameters_from_pairs(
                (
                    ("destroyed_target", "model_in_this_unit"),
                    ("timing_window", "after_attacking_unit_finished_attacks"),
                )
            ),
        ),
        target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
        effects=(
            RuleEffectSpec(
                RuleEffectKind.GRANT_ABILITY,
                span,
                parameters_from_pairs(
                    (
                        ("ability", "retained_destruction_attack"),
                        ("actions", ("fight",)),
                        ("optional", True),
                        ("requires_not_shot_or_fought_this_phase", True),
                        ("shooting_hazardous_tests_automatically_pass", False),
                    )
                ),
            ),
        ),
    )
    ir = RuleIR(
        rule_id=f"{ability.source_id}:rule-ir",
        source_id=ability.source_id,
        normalized_text=text,
        parser_version="december-unit-retained-fight-v1",
        clauses=(clause,),
    )
    bound = replace(
        ability,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )
    return (
        replace(sheet, abilities=tuple(bound if a is ability else a for a in sheet.abilities)),
        arms,
        shape,
    )
