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

    from . import (
        advance_v1008,
        attack_ones_v1008,
        command_targets_v1008,
        fateful_charge_v1008,
        reactive_move_v1008,
        sticky_v1008,
        weapon_grants_v1008,
    )
    from .chaos_daemons.july_2026_updates import (
        FLUXMASTER_DATASHEET_ID,
        select_fluxmaster_defences,
    )
    from .target_profile_v1008 import contributions_for_catalog

    contributions = (
        *contributions,
        *contributions_for_catalog(catalog, selected_detachment_ids),
        *advance_v1008.contributions_for_catalog(catalog, selected_detachment_ids),
        *attack_ones_v1008.contributions_for_catalog(catalog, selected_detachment_ids),
        *command_targets_v1008.contributions_for_catalog(catalog, selected_detachment_ids),
        *fateful_charge_v1008.contributions_for_catalog(catalog, selected_detachment_ids),
        *reactive_move_v1008.contributions_for_catalog(catalog, selected_detachment_ids),
        *weapon_grants_v1008.contributions_for_catalog(catalog, selected_detachment_ids),
        *sticky_v1008.contributions_for_catalog(catalog, selected_detachment_ids),
    )
    source_package_id = catalog.source_package_id
    if FLUXMASTER_DATASHEET_ID in selected_datasheet_ids:
        contributions = select_fluxmaster_defences(catalog=catalog, contributions=contributions)

    if (
        source_package_id
        == mfm_2026_12.faction_package().source_catalog.package_id.stable_identity()
    ):
        from .chaos_daemons import (
            beast_handler,
            discordant_disruption,
            epidemius,
            harmonic_alignment,
            sorcerous_syphon,
            tormentbringer,
        )

        contributions = _december_daemons(contributions)
        if beast_handler.DATASHEET in selected_datasheet_ids:
            contributions = (*contributions, beast_handler.runtime_contribution())
        if sorcerous_syphon.DATASHEET in selected_datasheet_ids:
            contributions = (*contributions, sorcerous_syphon.runtime_contribution())
        if epidemius.DATASHEET in selected_datasheet_ids:
            contributions = (*contributions, epidemius.runtime_contribution())
        if tormentbringer.DATASHEET in selected_datasheet_ids:
            contributions = (*contributions, tormentbringer.runtime_contribution())
        if discordant_disruption.DATASHEET in selected_datasheet_ids:
            contributions = (*contributions, discordant_disruption.runtime_contribution())
        if harmonic_alignment.DATASHEET in selected_datasheet_ids:
            contributions = (*contributions, harmonic_alignment.runtime_contribution())
        if chaos_daemons_december.PRINCE_ID in selected_datasheet_ids:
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


def _december_daemons(
    contributions: tuple[RuntimeContentContribution, ...],
) -> tuple[RuntimeContentContribution, ...]:
    """Replace only activated Daemons owners, leaving earlier packages and overlays intact."""
    from warhammer40k_core.engine.faction_content.bundle import (
        combine_runtime_content_contributions,
    )

    from .chaos_daemons import datasheets, july_2026, manifest
    from .chaos_daemons.detachments.shadow_legion import manifest as shadow_manifest
    from .chaos_daemons.detachments.shadow_legion import rule, stratagems

    selected: list[RuntimeContentContribution] = []
    for row in contributions:
        if row.contribution_id in {july_2026.CONTRIBUTION_ID, manifest.CONTRIBUTION_ID}:
            row = combine_runtime_content_contributions(
                contribution_id=row.contribution_id,
                contributions=(row, datasheets.december_contribution()),
            )
        elif row.contribution_id == shadow_manifest.CONTRIBUTION_ID:
            row = combine_runtime_content_contributions(
                contribution_id=row.contribution_id,
                contributions=(
                    rule.december_contribution(),
                    replace(row, stratagem_records=stratagems.december_records()),
                ),
            )
        selected.append(row)
    return tuple(selected)
