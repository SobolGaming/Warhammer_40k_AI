"""Current September source and native execution bindings for the three mono-god legions."""

from dataclasses import replace

from . import chaos_daemons_mono_god_2026_09 as source
from .faction_coverage_2026_27 import (
    Phase17ECoverageKind,
    Phase17ECoverageRow,
    Phase17ECoverageStatus,
    Phase17EFactionCoverageError,
    Phase17EFactionPdfRecord,
)
from .faction_subrules_2026_27 import SourceSubruleRuntimeStatus

FACTION_ID = "chaos-daemons"

_RULE_SOURCES = {
    source.LEGION_OF_EXCESS: (source.BEGUILING_AURA_SOURCE_ID, source.SEDUCTIVE_GAMBIT_SOURCE_ID),
    source.PLAGUE_LEGION: (source.MELANCHOLIC_MIASMA_SOURCE_ID,),
    source.SCINTILLATING_LEGION: (source.FATES_IN_FLUX_SOURCE_ID,),
}
_ENHANCEMENT_SOURCES = {
    source.AVATAR_OF_PERFECTION_ENHANCEMENT_ID: source.AVATAR_OF_PERFECTION_SOURCE_ID,
    source.DREAMING_CROWN_ENHANCEMENT_ID: source.DREAMING_CROWN_SOURCE_ID,
    source.FALSE_MAJESTY_ENHANCEMENT_ID: source.FALSE_MAJESTY_SOURCE_ID,
    source.SOUL_GLUTTON_ENHANCEMENT_ID: source.SOUL_GLUTTON_SOURCE_ID,
    source.CANKERBLIGHT_ENHANCEMENT_ID: source.CANKERBLIGHT_SOURCE_ID,
    source.DRONING_SHROUD_ENHANCEMENT_ID: source.DRONING_SHROUD_SOURCE_ID,
    source.FONT_OF_SPORES_ENHANCEMENT_ID: source.FONT_OF_SPORES_SOURCE_ID,
    source.MAGGOT_MAWS_ENHANCEMENT_ID: source.MAGGOT_MAWS_SOURCE_ID,
    source.IMPROBABLE_SHIELD_ENHANCEMENT_ID: source.IMPROBABLE_SHIELD_SOURCE_ID,
    source.INESCAPABLE_EYE_ENHANCEMENT_ID: source.INESCAPABLE_EYE_SOURCE_ID,
    source.INFERNAL_PUPPETEER_ENHANCEMENT_ID: source.INFERNAL_PUPPETEER_SOURCE_ID,
    source.NEVERBLADE_ENHANCEMENT_ID: source.NEVERBLADE_SOURCE_ID,
}
_STRATAGEM_SOURCES = {
    source.ARCHAGONISTS_STRATAGEM_ID: (
        f"{source.OFFICIAL_PACK_SOURCE_ID}:p130:stratagem:{source.ARCHAGONISTS_STRATAGEM_ID}"
    ),
    source.CAVALCADE_OF_BLADES_STRATAGEM_ID: source.CAVALCADE_OF_BLADES_SOURCE_ID,
    source.OVERWHELMING_EXCESS.stratagem_id: source.OVERWHELMING_EXCESS.rule_ir(
        "selected unit"
    ).source_id,
    source.PHANTASMAL_LONGING.stratagem_id: source.PHANTASMAL_LONGING.rule_ir(
        "selected unit"
    ).source_id,
    source.RETIRED_THIEVES_OF_PAIN_ID: source.RAPTUROUS_AGONY_SOURCE_ID,
    source.SENSORY_EXCRUCIATION_STRATAGEM_ID: source.SENSORY_EXCRUCIATION_SOURCE_ID,
    source.FEVER_VISIONS_STRATAGEM_ID: source.FEVER_VISIONS_SOURCE_ID,
    source.FOETID_RESURGENCE_STRATAGEM_ID: source.FOETID_RESURGENCE_SOURCE_ID,
    source.MURKSHADOWS_STRATAGEM_ID: source.MURKSHADOWS_SOURCE_ID,
    source.PLAGUE_OF_WOES_STRATAGEM_ID: source.PLAGUE_OF_WOES_SOURCE_ID,
    source.ROT_AND_RENEWAL.stratagem_id: source.ROT_AND_RENEWAL.rule_ir("selected unit").source_id,
    source.SEEPING_VIRULENCE.stratagem_id: source.SEEPING_VIRULENCE.rule_ir(
        "selected unit"
    ).source_id,
    source.DELIRIUM_UNMADE_STRATAGEM_ID: source.DELIRIUM_UNMADE_SOURCE_ID,
    source.FATEBORNE_NIGHTMARES.stratagem_id: source.FATEBORNE_NIGHTMARES.rule_ir(
        "selected unit"
    ).source_id,
    source.FICKLEFIRE_STRATAGEM_ID: source.FICKLEFIRE_SOURCE_ID,
    source.flickering_reality_hit_failure().stratagem_id: (
        source.flickering_reality_hit_failure().rule_ir("selected unit").source_id
    ),
    source.IMPOSSIBLE_ECLIPSE_STRATAGEM_ID: source.IMPOSSIBLE_ECLIPSE_SOURCE_ID,
    source.PYROGENESIS_STRATAGEM_ID: source.PYROGENESIS_SOURCE_ID,
}
_TIMING_OVERRIDES = {
    source.RETIRED_THIEVES_OF_PAIN_ID: "after_unit_selected_as_target:shooting_or_fight",
    source.FEVER_VISIONS_STRATAGEM_ID: "before_unit_selection:shooting_or_fight",
    source.PLAGUE_OF_WOES_STRATAGEM_ID: "start_phase:command",
    source.flickering_reality_hit_failure().stratagem_id: "after_unit_selected_as_target:fight",
}


def september_pdf_record() -> Phase17EFactionPdfRecord:
    return Phase17EFactionPdfRecord(
        faction_id=FACTION_ID,
        faction_name="Chaos Daemons",
        package_id=source.OFFICIAL_PACK_SOURCE_ID,
        title="Warhammer 40,000 Faction Pack: Chaos Daemons v1.2",
        source_date="2026-09-30",
        pdf_filename="eng_30-09_wh40k_faction_pack_chaos_daemons-e67vyzvv3x-mownb49uc3.pdf",
        sha256=source.OFFICIAL_PACK_SHA256,
        bytes=40_217_356,
    )


def promote_mono_god_rows(
    rows: tuple[Phase17ECoverageRow, ...],
) -> tuple[Phase17ECoverageRow, ...]:
    current: list[Phase17ECoverageRow] = []
    promoted_source_ids: set[str] = set()
    for row in rows:
        detachment_id = row.detachment_id
        if (
            row.faction_id != FACTION_ID
            or detachment_id is None
            or detachment_id not in _RULE_SOURCES
        ):
            current.append(row)
            continue
        if row.coverage_kind is Phase17ECoverageKind.DETACHMENT_RULE:
            source_ids, family = _RULE_SOURCES[detachment_id], "rule"
        elif row.rule_id is not None and row.rule_id in _ENHANCEMENT_SOURCES:
            source_ids, family = (_ENHANCEMENT_SOURCES[row.rule_id],), "enhancements"
        elif row.rule_id is not None and row.rule_id in _STRATAGEM_SOURCES:
            source_ids, family = (_STRATAGEM_SOURCES[row.rule_id],), "stratagems"
        else:
            raise Phase17EFactionCoverageError("Mono-god legion coverage contains an unbound row.")
        detachment_module = detachment_id.replace("-", "_")
        consumer_id = f"warhammer_40000_11th:chaos_daemons:detachment:{detachment_module}:{family}"
        current.append(
            replace(
                row,
                status=Phase17ECoverageStatus.NATIVE_RUNTIME_BOUND,
                source_ids=source_ids,
                source_pdf_package_id=source.OFFICIAL_PACK_SOURCE_ID,
                force_disposition_id="take-and-hold"
                if detachment_id == source.PLAGUE_LEGION
                else "priority-assets",
                rule_name="Rapturous Agony"
                if row.rule_id == source.RETIRED_THIEVES_OF_PAIN_ID
                else row.rule_name,
                timing_descriptor=_TIMING_OVERRIDES.get(row.rule_id or "", row.timing_descriptor),
                runtime_support_status=SourceSubruleRuntimeStatus.ENGINE_CONSUMED,
                runtime_consumer_ids=(consumer_id,),
                handler_id=None,
                rule_ir_hash=None,
            )
        )
        promoted_source_ids.update(source_ids)
    if promoted_source_ids != {
        *(source_id for ids in _RULE_SOURCES.values() for source_id in ids),
        *_ENHANCEMENT_SOURCES.values(),
        *_STRATAGEM_SOURCES.values(),
    }:
        raise Phase17EFactionCoverageError("Mono-god legion coverage is missing bound cards.")
    return tuple(current)
