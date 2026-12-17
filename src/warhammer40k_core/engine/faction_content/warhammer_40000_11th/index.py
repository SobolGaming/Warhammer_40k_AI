from __future__ import annotations

from dataclasses import replace
from typing import NotRequired, TypedDict

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.loader import RuntimeContentModuleIndex
from warhammer40k_core.engine.faction_content.manifest import RuntimeContentManifest
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.generated_manifest import (
    generated_runtime_content_rows,
)
from warhammer40k_core.engine.faction_rule_execution import FactionRuleIrResolver
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_execution_2026_27 import (
    Phase17FExecutionRecord,
)


class CandidateRuntimeContent(TypedDict):
    contributions: tuple[RuntimeContentContribution, ...]
    faction_execution_records: NotRequired[tuple[Phase17FExecutionRecord, ...]]
    faction_rule_ir_resolver: NotRequired[FactionRuleIrResolver]


def runtime_content_manifest(*, catalog: ArmyCatalog) -> RuntimeContentManifest:
    return RuntimeContentManifest.from_catalog(
        catalog=catalog,
        generated_rows=generated_runtime_content_rows(),
    )


def runtime_content_module_index() -> RuntimeContentModuleIndex:
    generated_index = RuntimeContentManifest(
        rows=generated_runtime_content_rows()
    ).to_module_index()
    return RuntimeContentModuleIndex(
        faction_modules=generated_index.faction_modules,
        detachment_modules=generated_index.detachment_modules,
        enhancement_modules=generated_index.enhancement_modules,
        stratagem_modules=generated_index.stratagem_modules,
        datasheet_modules=generated_index.datasheet_modules,
        wargear_modules=generated_index.wargear_modules,
        weapon_profile_modules=generated_index.weapon_profile_modules,
    )


def candidate_runtime_content(
    *,
    catalog: ArmyCatalog,
    selected_detachment_ids: tuple[str, ...],
    selected_datasheet_ids: tuple[str, ...],
    rules_overlay_ids: tuple[str, ...],
    contributions: tuple[RuntimeContentContribution, ...],
) -> CandidateRuntimeContent:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.shadow_legion import (  # noqa: E501
        penumbral_puppetry_v1008,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_december,
        faction_execution_2026_27,
        mfm_2026_12,
    )

    from .chaos_daemons.july_2026_updates import (
        FLUXMASTER_DATASHEET_ID,
        select_fluxmaster_defences,
    )

    source_package_id = catalog.source_package_id
    if FLUXMASTER_DATASHEET_ID in selected_datasheet_ids:
        contributions = select_fluxmaster_defences(catalog=catalog, contributions=contributions)

    if (
        chaos_daemons_december.PRINCE_ID in selected_datasheet_ids
        and source_package_id
        == mfm_2026_12.faction_package().source_catalog.package_id.stable_identity()
    ):
        from .chaos_daemons.selected_shooter_stealth import prince_contribution

        contributions = (*contributions, prince_contribution())

    if not penumbral_puppetry_v1008.applies(
        source_package_id=source_package_id,
        selected_detachment_ids=selected_detachment_ids,
        rules_overlay_ids=rules_overlay_ids,
    ):
        return {"contributions": contributions}
    coverage_id = penumbral_puppetry_v1008.COVERAGE_ID
    rule_hash = penumbral_puppetry_v1008.resolve_rule_ir(coverage_id).ir_hash()
    return {
        "contributions": (*contributions, penumbral_puppetry_v1008.runtime_contribution()),
        "faction_execution_records": tuple(
            replace(record, rule_ir_hash=rule_hash)
            if record.coverage_descriptor_id == coverage_id
            else record
            for record in faction_execution_2026_27.execution_records()
        ),
        "faction_rule_ir_resolver": penumbral_puppetry_v1008.resolve_rule_ir,
    }
