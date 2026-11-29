"""Reviewed July wording for the exact Chaos Daemons datasheet ability."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from functools import cache
from typing import cast

from warhammer40k_core.core.datasheet import (
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.rules.fight_start_battle_shock_parser import (
    compile_fight_start_engaged_enemy_battle_shock,
)
from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.source_data import RuleSourceText
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

SOURCE_ID = "gw-11e-chaos-daemons-faction-pack-2026-07:pdf:106:000001142:horrifying-beauty"


def reviewed_ability(predecessor: DatasheetAbilityDescriptor) -> DatasheetAbilityDescriptor:
    source, predecessor_source_digest = _reviewed_source()
    if (
        predecessor.ability_id != "000001142:horrifying-beauty"
        or hashlib.sha256(predecessor.source_id.encode()).hexdigest() != predecessor_source_digest
        or predecessor.effect_description != source.normalized_text
    ):
        raise SourcePackageArtifactError("Daemonettes Horrifying Beauty predecessor drifted.")
    clauses = compile_fight_start_engaged_enemy_battle_shock(
        source_id=source.source_id, normalized_text=source.normalized_text
    )
    if clauses is None:
        raise SourcePackageArtifactError("Daemonettes Horrifying Beauty could not be compiled.")
    rule = RuleIR(
        rule_id=f"{source.source_id}:rule-ir",
        source_id=source.source_id,
        normalized_text=source.normalized_text,
        parser_version="fight-start-engaged-battle-shock-v1",
        clauses=clauses,
    )
    return replace(
        predecessor,
        source_id=source.source_id,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        rule_ir_payload=cast(CatalogJsonObject, rule.to_payload()),
        rule_ir_diagnostics=(),
    )


@cache
def _reviewed_source() -> tuple[RuleSourceText, str]:
    raw = package_artifact_bytes(
        "warhammer40k_core.rules.source_packages.warhammer_40000_11th.july_faction_packs_2026_07",
        "artifacts/daemonettes-horrifying-beauty.json",
    )
    if (
        hashlib.sha256(raw).hexdigest()
        != "ddc6ff3bf5f1198d2e57fdf01f45130266338b43617e95f444778689af3cb68c"
    ):
        raise SourcePackageArtifactError("Daemonettes Horrifying Beauty source bytes drifted.")
    artifact = json.loads(raw)
    text = artifact["compiled_text"]
    digest = artifact["predecessor_source_id_sha256"]
    if type(text) is not str or type(digest) is not str:
        raise SourcePackageArtifactError(
            "Daemonettes Horrifying Beauty requires reviewed provenance."
        )
    source = RuleSourceText.from_raw(
        objective_scope=ObjectiveRuleScope.HISTORICAL_TEXT, source_id=SOURCE_ID, raw_text=text
    )
    return source, digest
