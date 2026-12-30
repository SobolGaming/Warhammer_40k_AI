from __future__ import annotations

import argparse
import importlib
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

if TYPE_CHECKING or __package__:
    from tools import (
        reactive_move_report,
        sticky_report,
        target_profile_report,
        weapon_grant_report,
    )
    from tools.ability_support_sources import (
        ability_support_index_inputs,
        load_ability_support_sources,
    )
    from tools.ability_support_sources import (
        load_source_artifacts as _load_source_artifacts,
    )
    from tools.aeldari_support_report import (
        aeldari_datasheet_support_markdown,
        aeldari_detachment_semantics_needed,
        aeldari_semantic_snapshot_markdown,
        aeldari_thirty_nine_k_pro_audit_markdown,
    )
    from tools.core_deadly_demise_catalog_overlay import (
        with_current_core_descriptions,
        with_current_deadly_demise,
    )
    from tools.core_deep_strike_catalog_overlay import with_current_deep_strike
    from tools.cross_source_semantic_equivalence import (
        DEFAULT_DOCS_PATH as DEFAULT_SEMANTIC_EQUIVALENCE_DOCS_PATH,
    )
    from tools.cross_source_semantic_equivalence import (
        cross_source_semantic_audit,
        faction_semantic_equivalence_markdown,
        semantic_equivalence_markdown,
    )
    from tools.emperors_children_support_report import (
        EMPERORS_CHILDREN_FACTION_ID,
        emperors_children_datasheet_support_markdown,
        emperors_children_detachment_semantics_needed,
        emperors_children_faction_pack_review_markdown,
        emperors_children_secondary_reference_audit_markdown,
        emperors_children_semantic_snapshot_markdown,
    )
    from tools.faction_pack_datasheet_review import (
        faction_pack_datasheet_review,
        faction_pack_datasheet_review_markdown,
        faction_pack_datasheet_snapshot_markdown,
        reviewed_faction_ids,
    )
    from tools.maulerfiend_cross_faction_support import (
        MaulerfiendCrossFactionSupportPayload,
        includes_maulerfiend_faction,
        maulerfiend_cross_faction_support,
        maulerfiend_cross_faction_support_markdown,
    )
else:
    import reactive_move_report
    import sticky_report
    import target_profile_report
    import weapon_grant_report
    from ability_support_sources import (
        ability_support_index_inputs,
        load_ability_support_sources,
    )
    from ability_support_sources import (
        load_source_artifacts as _load_source_artifacts,
    )
    from aeldari_support_report import (
        aeldari_datasheet_support_markdown,
        aeldari_detachment_semantics_needed,
        aeldari_semantic_snapshot_markdown,
        aeldari_thirty_nine_k_pro_audit_markdown,
    )
    from core_deadly_demise_catalog_overlay import (
        with_current_core_descriptions,
        with_current_deadly_demise,
    )
    from core_deep_strike_catalog_overlay import with_current_deep_strike
    from cross_source_semantic_equivalence import (
        DEFAULT_DOCS_PATH as DEFAULT_SEMANTIC_EQUIVALENCE_DOCS_PATH,
    )
    from cross_source_semantic_equivalence import (
        cross_source_semantic_audit,
        faction_semantic_equivalence_markdown,
        semantic_equivalence_markdown,
    )
    from emperors_children_support_report import (
        EMPERORS_CHILDREN_FACTION_ID,
        emperors_children_datasheet_support_markdown,
        emperors_children_detachment_semantics_needed,
        emperors_children_faction_pack_review_markdown,
        emperors_children_secondary_reference_audit_markdown,
        emperors_children_semantic_snapshot_markdown,
    )
    from faction_pack_datasheet_review import (
        faction_pack_datasheet_review,
        faction_pack_datasheet_review_markdown,
        faction_pack_datasheet_snapshot_markdown,
        reviewed_faction_ids,
    )
    from maulerfiend_cross_faction_support import (
        MaulerfiendCrossFactionSupportPayload,
        includes_maulerfiend_faction,
        maulerfiend_cross_faction_support,
        maulerfiend_cross_faction_support_markdown,
    )
from warhammer40k_core.core.army_catalog import (
    ArmyCatalog,
    datasheet_has_catalog_faction_ownership,
)
from warhammer40k_core.core.datasheet import CatalogAbilitySourceKind, CatalogAbilitySupport
from warhammer40k_core.core.faction_aliases import (
    ADEPTUS_CUSTODES_FACTION_ID,
    CHAOS_SPACE_MARINES_FACTION_ID,
)
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryMeasurementKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
    ModelGeometryCatalogRecord,
)
from warhammer40k_core.core.weapon_profiles import AbilityKind, WeaponKeyword
from warhammer40k_core.engine import cult_ambush as genestealer_cults_cult_ambush
from warhammer40k_core.engine.ability_coverage import (
    SUPREME_COMMANDER_MUSTERING_CONSUMER_ID,
    WARLORD_RESTRICTION_MUSTERING_CONSUMER_ID,
    AbilityCoverageAbilityDatasheetPairPayload,
    AbilityCoverageCategoryRowPayload,
    AbilityCoverageRow,
    AbilityCoverageRowPayload,
    AbilityCoverageSupportStage,
    ability_coverage_category_rows,
    ability_coverage_category_rows_payload,
    ability_coverage_rows_from_catalog,
    ability_coverage_rows_payload,
)
from warhammer40k_core.engine.army_mustering import (
    ATTACHMENT_DECLARATION_MUSTERING_CONSUMER_ID,
    ATTACHMENT_ELIGIBILITY_SOURCE_ID,
    CULT_OF_DARK_GODS_SOURCE_ID,
    DAEMONIC_PACT_SOURCE_ID,
    DREADBLADES_SOURCE_ID,
    DRUKHARI_CORSAIRS_AND_TRAVELLING_PLAYERS_SOURCE_ID,
    FREEBLADES_SOURCE_ID,
    SHADOW_LEGION_SOURCE_ID,
    SPACE_MARINE_CHAPTERS_SOURCE_ID,
)
from warhammer40k_core.engine.catalog_rule_consumption import catalog_rule_ir_registered_hook_ids
from warhammer40k_core.engine.faction_content.bundle import (
    DEFAULT_RUNTIME_CONTENT_CONTRIBUTION_ID,
    RuntimeContentContribution,
)
from warhammer40k_core.engine.faction_content.manifest import (
    RuntimeContentModuleFamily,
    RuntimeContentSemanticStatus,
    RuntimeContentSupportStatus,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.adepta_sororitas import (
    army_rule as adepta_sororitas_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.adeptus_custodes import (
    army_rule as adeptus_custodes_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.adeptus_mechanicus import (
    army_rule as adeptus_mechanicus_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari import (
    mustering as aeldari_mustering,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.astra_militarum import (
    army_rule as astra_militarum_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.black_templars import (
    army_rule as black_templars_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_knights import (
    army_rule as chaos_knights_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_space_marines import (
    army_rule as chaos_space_marines_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.death_guard import (
    army_rule as death_guard_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.drukhari import (
    army_rule as drukhari_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children import (
    army_rule as emperors_children_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.generated_manifest import (
    generated_runtime_content_rows,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.imperial_knights import (
    army_rule as imperial_knights_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.leagues_of_votann import (
    army_rule as leagues_of_votann_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.orks import (
    army_rule as orks_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.space_marines import (
    army_rule as space_marines_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.tau_empire import (
    army_rule as tau_empire_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.thousand_sons import (
    army_rule as thousand_sons_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.tyranids import (
    army_rule as tyranids_army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule as world_eaters_army_rule,
)
from warhammer40k_core.engine.semantic_equivalence import CrossSourceSemanticAudit
from warhammer40k_core.engine.stratagem_catalog import (
    eleventh_edition_core_stratagem_catalog_records,
)
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.data_package import CatalogVersion, DataPackageId
from warhammer40k_core.rules.selected_source_index import load_selected_source_rows
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_maulerfiend_datasheet_overlay_2026_07 as maulerfiend_overlay,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_space_marines_defiler_datasheet_overlay_2026_07 as csm_defiler_overlay,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_coverage_2026_27,
    faction_detachments_2026_27,
    faction_execution_2026_27,
    faction_source_promotion_2026_07,
    july_faction_packs_2026_07,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    thousand_sons_defiler_datasheet_overlay_2026_07 as chaos_defiler_overlay,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_coverage_2026_27 import (
    Phase17ECoverageKind,
    Phase17ECoverageRow,
)
from warhammer40k_core.rules.wahapedia_bridge import (
    ModelHeightOverride,
    build_wahapedia_canonical_bridge_artifacts,
)
from warhammer40k_core.rules.wahapedia_bridge_defaults import (
    AELDARI_ASPECT_WARRIORS_HEIGHT_OVERRIDES,
    AELDARI_AUTARCHS_HEIGHT_OVERRIDES,
    AELDARI_BANSHEES_PHOENIX_LORDS_SPIRITSEER_HEIGHT_OVERRIDES,
    AELDARI_CORSAIR_SKYREAVERS_HEIGHT_OVERRIDES,
    AELDARI_CORSAIR_VOID_UNITS_HEIGHT_OVERRIDES,
    AELDARI_KHARSETH_HEIGHT_OVERRIDES,
    AELDARI_NIGHT_SPINNER_HEIGHT_OVERRIDES,
    AELDARI_RANGERS_HEIGHT_OVERRIDES,
    AELDARI_SHROUD_RUNNERS_WRAITHBLADES_HEIGHT_OVERRIDES,
    AELDARI_SOLITAIRE_HEIGHT_OVERRIDES,
    AELDARI_WAR_WALKERS_WRAITHLORD_HEIGHT_OVERRIDES,
    AELDARI_WAVE_SERPENT_SHINING_SPEARS_ELDRAD_DIRE_AVENGERS_HEIGHT_OVERRIDES,
    AELDARI_YRIEL_VYPERS_STARFANGS_HEIGHT_OVERRIDES,
    CHAOS_DAEMONS_BELAKOR_HEIGHT_OVERRIDES,
    CHAOS_DAEMONS_BLOODCRUSHERS_HEIGHT_OVERRIDES,
    CHAOS_DAEMONS_BLOODTHIRSTER_HEIGHT_OVERRIDES,
    CHAOS_DAEMONS_LORD_OF_CHANGE_HEIGHT_OVERRIDES,
    CHAOS_DAEMONS_PLAGUEBEARERS_HEIGHT_OVERRIDES,
    CHAOS_DEFILER_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_CHAOS_SPAWN_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_CHAOS_TERMINATORS_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_DAEMON_PRINCE_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_FLAWLESS_BLADES_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_FULGRIM_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_INFRACTORS_TORMENTORS_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_LORD_EXULTANT_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_LORD_KAKOPHONIST_NOISE_MARINES_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_LUCIUS_HEIGHT_OVERRIDES,
    EMPERORS_CHILDREN_SORCERER_HEIGHT_OVERRIDES,
    MAULERFIEND_HEIGHT_OVERRIDES,
)

DEFAULT_SOURCE_JSON_DIR = (
    Path("data")
    / "source_snapshots"
    / "wahapedia"
    / ("1" + "0" + "th-edition")
    / "2026-06-14"
    / "json"
)
DEFAULT_OUTPUT_DIR = Path("data") / "generated" / "ability_coverage"
DEFAULT_DOCS_PATH = Path("docs") / "ABILITY_SUPPORT_MATRIX_V2.md"
DEFAULT_FACTION_DOCS_DIR = Path("docs") / "factions"
GENERATED_BY_COMMAND = "uv run python tools/generate_ability_support_matrix.py"
RUNTIME_CONTENT_SEMANTIC_COVERAGE_SCHEMA_VERSION = "runtime-content-semantic-coverage-v1"
AELDARI_FACTION_ID = "aeldari"
DISPARATE_PATHS_MUSTERING_SOURCE_ID = aeldari_mustering.DISPARATE_PATHS_CATALOG_ABILITY_ID
AELDARI_ASPECT_WARRIORS_DATASHEET_IDS = (
    "000000594",
    "000000595",
    "000000596",
    "000000600",
    "000000601",
)
AELDARI_AUTARCHS_DATASHEET_IDS = ("000000577", "000002759")
AELDARI_BANSHEES_PHOENIX_LORDS_SPIRITSEER_DATASHEET_IDS = (
    "000000572",
    "000000574",
    "000000588",
    "000003909",
)
AELDARI_RANGERS_DATASHEET_IDS = ("000000592",)
AELDARI_SOLITAIRE_DATASHEET_IDS = ("000002538",)
AELDARI_SHROUD_RUNNERS_WRAITHBLADES_DATASHEET_IDS = ("000002533", "000000598")
AELDARI_WAR_WALKERS_WRAITHLORD_DATASHEET_IDS = ("000000612", "000000613")
AELDARI_WAVE_SERPENT_SHINING_SPEARS_ELDRAD_DIRE_AVENGERS_DATASHEET_IDS = (
    "000000568",
    "000000593",
    "000000599",
    "000000602",
)
AELDARI_KHARSETH_DATASHEET_IDS = ("000004194",)
AELDARI_NIGHT_SPINNER_DATASHEET_IDS = ("000000611",)
AELDARI_CORSAIR_SKYREAVERS_DATASHEET_IDS = ("000004196",)
AELDARI_CORSAIR_VOID_UNITS_DATASHEET_IDS = ("000002531", "000002532")
AELDARI_YRIEL_VYPERS_STARFANGS_DATASHEET_IDS = (
    "000004193",
    "000000605",
    "000004195",
)
CHAOS_DAEMONS_FACTION_ID = "chaos-daemons"
# Original review inventory. Current execution status comes from the detachment rows.
CHAOS_DAEMONS_SUPPORTED_DETACHMENT_RULE_NAMES = (
    "Blood Tainted",
    "Loci of Power",
    "Murdercall",
    "Shadow Legion",
    "Shudderblink",
    "Unholy Avalanche",
    "Warp Rifts",
)
CHAOS_DAEMONS_UNSUPPORTED_DETACHMENT_RULE_NAMES = (
    "Beguiling Aura",
    "Fates In Flux",
    "Melancholic Miasma",
    "Seductive Gambit",
)
CHAOS_DAEMONS_SPLIT_SUPPORTED_SEMANTICS = (
    "Source-backed, faction-agnostic Split materialization and Pink-to-Blue datasheet "
    "handoff are consumed through catalog RuleIR. Attack destruction and Hazardous "
    "failures trigger the after-attacks D6 gate; non-attack damage does not. Successful "
    "rolls add authoritatively regenerated Blue or Brimstone models through validated "
    "battlefield placement, preserve distinct action and parent battle phase evidence for "
    "out-of-phase attacks, and dispatch per-model battlefield-placement reactions. The "
    "composition-driven handoff also runs after finalized non-attack destruction, waits for "
    "optional destruction reactions, never creates an empty unit, preserves Attached Unit "
    "identity and the original Starting Strength, and permits Split growth above Starting "
    "Strength. "
    "After handoff, returned models cannot become Pink Horrors or exceed that original "
    "Starting Strength"
)
BELAKOR_DATASHEET_IDS = ("000001148",)
CHAOS_DAEMONS_ROSTER_DATASHEET_IDS = ("000002582", "000001120", "000001132")
DAEMON_WARGEAR_DATASHEET_IDS = ("000001112", "000001114", "000001115")
UNDIVIDED_DAEMON_DATASHEET_IDS = ("000001149", "000002758", "000001151")
CHAOS_DEFILER_DATASHEET_IDS = chaos_defiler_overlay.AUDITED_DEFILER_DATASHEET_IDS
EMPERORS_CHILDREN_SORCERER_DATASHEET_IDS = ("000004085",)
EMPERORS_CHILDREN_FULGRIM_DATASHEET_IDS = ("000004077",)
EMPERORS_CHILDREN_LORD_EXULTANT_DATASHEET_IDS = ("000004078",)
EMPERORS_CHILDREN_INFRACTORS_TORMENTORS_DATASHEET_IDS = ("000004079", "000004080")
EMPERORS_CHILDREN_CHAOS_TERMINATORS_DATASHEET_IDS = ("000004081",)
EMPERORS_CHILDREN_DAEMON_PRINCE_DATASHEET_IDS = ("000004086",)
EMPERORS_CHILDREN_LUCIUS_DATASHEET_IDS = ("000004083",)
EMPERORS_CHILDREN_LORD_KAKOPHONIST_DATASHEET_IDS = ("000004084",)
EMPERORS_CHILDREN_NOISE_MARINES_DATASHEET_IDS = ("000004088",)
EMPERORS_CHILDREN_FLAWLESS_BLADES_DATASHEET_IDS = ("000004089",)
EMPERORS_CHILDREN_CHAOS_SPAWN_DATASHEET_IDS = ("000004090",)
EMPERORS_CHILDREN_MAULERFIEND_DATASHEET_IDS = (
    maulerfiend_overlay.EMPERORS_CHILDREN_MAULERFIEND_DATASHEET_ID,
)
MAULERFIEND_DATASHEET_IDS = maulerfiend_overlay.CURRENT_MAULERFIEND_DATASHEET_IDS
EMPERORS_CHILDREN_DEFILER_DATASHEET_IDS = ("000004208",)
ABILITY_SUPPORT_DATASHEET_IDS = (
    *AELDARI_ASPECT_WARRIORS_DATASHEET_IDS,
    *AELDARI_AUTARCHS_DATASHEET_IDS,
    *AELDARI_BANSHEES_PHOENIX_LORDS_SPIRITSEER_DATASHEET_IDS,
    *AELDARI_RANGERS_DATASHEET_IDS,
    *AELDARI_SOLITAIRE_DATASHEET_IDS,
    *AELDARI_SHROUD_RUNNERS_WRAITHBLADES_DATASHEET_IDS,
    *AELDARI_WAR_WALKERS_WRAITHLORD_DATASHEET_IDS,
    *AELDARI_WAVE_SERPENT_SHINING_SPEARS_ELDRAD_DIRE_AVENGERS_DATASHEET_IDS,
    *AELDARI_CORSAIR_SKYREAVERS_DATASHEET_IDS,
    *AELDARI_CORSAIR_VOID_UNITS_DATASHEET_IDS,
    *AELDARI_KHARSETH_DATASHEET_IDS,
    *AELDARI_NIGHT_SPINNER_DATASHEET_IDS,
    *AELDARI_YRIEL_VYPERS_STARFANGS_DATASHEET_IDS,
    *BELAKOR_DATASHEET_IDS,
    *CHAOS_DAEMONS_ROSTER_DATASHEET_IDS,
    *DAEMON_WARGEAR_DATASHEET_IDS,
    *UNDIVIDED_DAEMON_DATASHEET_IDS,
    *CHAOS_DEFILER_DATASHEET_IDS,
    *EMPERORS_CHILDREN_FULGRIM_DATASHEET_IDS,
    *EMPERORS_CHILDREN_SORCERER_DATASHEET_IDS,
    *EMPERORS_CHILDREN_LORD_EXULTANT_DATASHEET_IDS,
    *EMPERORS_CHILDREN_INFRACTORS_TORMENTORS_DATASHEET_IDS,
    *EMPERORS_CHILDREN_CHAOS_TERMINATORS_DATASHEET_IDS,
    *EMPERORS_CHILDREN_DAEMON_PRINCE_DATASHEET_IDS,
    *EMPERORS_CHILDREN_LUCIUS_DATASHEET_IDS,
    *EMPERORS_CHILDREN_LORD_KAKOPHONIST_DATASHEET_IDS,
    *EMPERORS_CHILDREN_NOISE_MARINES_DATASHEET_IDS,
    *EMPERORS_CHILDREN_FLAWLESS_BLADES_DATASHEET_IDS,
    *EMPERORS_CHILDREN_CHAOS_SPAWN_DATASHEET_IDS,
    *MAULERFIEND_DATASHEET_IDS,
)
UNDIVIDED_DAEMON_HEIGHT_OVERRIDES = (
    ModelHeightOverride(
        datasheet_id="000001149",
        model_name="Daemon Prince of Chaos",
        height=4.75,
        height_units=GeometrySourceUnits.INCHES,
        height_source_id="geometry-review:chaos-daemons:daemon-prince:height",
        height_document_reference="Chaos Daemons Faction Pack p.116-117",
    ),
    ModelHeightOverride(
        datasheet_id="000002758",
        model_name="Daemon Prince of Chaos with Wings",
        height=5.5,
        height_units=GeometrySourceUnits.INCHES,
        height_source_id="geometry-review:chaos-daemons:daemon-prince-with-wings:height",
        height_document_reference="Chaos Daemons Faction Pack p.118-119",
    ),
    ModelHeightOverride(
        datasheet_id="000001151",
        model_name="Soul Grinder",
        height=6.5,
        height_units=GeometrySourceUnits.INCHES,
        height_source_id="geometry-review:chaos-daemons:soul-grinder:height",
        height_document_reference="Chaos Daemons Faction Pack p.114-115",
    ),
)
DATASHEET_SUPPORT_FULL = "Full"
DATASHEET_SUPPORT_PLAYABLE = "Playable"
DATASHEET_SUPPORT_PARTIAL = "Partial"
DATASHEET_SUPPORT_CATALOG_ONLY = "Catalog-only"
DATASHEET_SUPPORT_BLOCKED = "Blocked"
DATASHEET_SUPPORT_UNKNOWN = "Unknown"
DATASHEET_SUPPORT_NONE = "None"

FACTION_SUPPORT_SECTION_TITLES = (
    "At a glance",
    "Source",
    "July 22, 2026 Source Status",
    "Faction Pack Review",
    "Semantic Support Snapshot",
    "Detachment Rule Support",
    "Datasheet Source Review",
    "Secondary-reference Audit",
    "Datasheet component coverage",
    "Cross-source Semantic Equivalence",
)
DATASHEET_SUPPORT_OVERALL_ORDER = (
    DATASHEET_SUPPORT_FULL,
    DATASHEET_SUPPORT_PLAYABLE,
    DATASHEET_SUPPORT_PARTIAL,
    DATASHEET_SUPPORT_CATALOG_ONLY,
    DATASHEET_SUPPORT_BLOCKED,
    DATASHEET_SUPPORT_UNKNOWN,
)
DATASHEET_SUPPORT_OVERALL_VALUES = frozenset(DATASHEET_SUPPORT_OVERALL_ORDER)
DATASHEET_SUPPORT_COMPONENT_VALUES = frozenset(
    (*DATASHEET_SUPPORT_OVERALL_VALUES, DATASHEET_SUPPORT_NONE)
)
MUSTERING_SUPPORT_FULL = "full"
MUSTERING_SUPPORT_PARTIAL = "partial"
MUSTERING_SUPPORT_SOURCE_ONLY = "source_only"
MUSTERING_SUPPORT_UNKNOWN = "unknown"
MUSTERING_SUPPORT_STAGE_VALUES = frozenset(
    (
        MUSTERING_SUPPORT_FULL,
        MUSTERING_SUPPORT_PARTIAL,
        MUSTERING_SUPPORT_SOURCE_ONLY,
        MUSTERING_SUPPORT_UNKNOWN,
    )
)
_FACTION_INDEX_ENGINE_CONSUMED_KINDS = frozenset(
    (
        Phase17ECoverageKind.FACTION_ARMY_RULE,
        Phase17ECoverageKind.DETACHMENT_RULE,
        Phase17ECoverageKind.DETACHMENT_ENHANCEMENT,
        Phase17ECoverageKind.DETACHMENT_STRATAGEM,
    )
)
_DATASHEET_ABILITY_FULL_STAGES = frozenset((AbilityCoverageSupportStage.ENGINE_CONSUMED,))
_DATASHEET_ABILITY_PLAYABLE_STAGES = frozenset((AbilityCoverageSupportStage.GENERIC_IR_EXECUTABLE,))
_DATASHEET_ABILITY_PARTIAL_STAGES = frozenset((AbilityCoverageSupportStage.DESCRIPTOR_ONLY,))
_DATASHEET_ABILITY_BLOCKING_STAGES = frozenset(
    (AbilityCoverageSupportStage.IR_COMPILED_UNSUPPORTED,)
)
_SUPPORTED_WEAPON_KEYWORDS = frozenset(WeaponKeyword)
_SUPPORTED_WEAPON_ABILITY_KINDS = frozenset(AbilityKind)

BLOODLETTERS_HEIGHT_OVERRIDES = (
    ModelHeightOverride(
        datasheet_id="000001114",
        model_name="Bloodreaper",
        height=1.5,
        height_units=GeometrySourceUnits.INCHES,
        height_source_id="geometry-review:chaos-daemons:bloodletters:bloodreaper:height",
        height_document_reference="Chaos Daemons Faction Pack p.28-29",
    ),
    ModelHeightOverride(
        datasheet_id="000001114",
        model_name="Bloodletters",
        height=1.5,
        height_units=GeometrySourceUnits.INCHES,
        height_source_id="geometry-review:chaos-daemons:bloodletters:bloodletters:height",
        height_document_reference="Chaos Daemons Faction Pack p.28-29",
    ),
)
FLESH_HOUNDS_HEIGHT_OVERRIDES = (
    ModelHeightOverride(
        datasheet_id="000001112",
        model_name="Gore Hound",
        height=1.6,
        height_units=GeometrySourceUnits.INCHES,
        height_source_id="geometry-review:chaos-daemons:flesh-hounds:gore-hound:height",
        height_document_reference="Chaos Daemons Faction Pack p.26",
    ),
    ModelHeightOverride(
        datasheet_id="000001112",
        model_name="Flesh Hounds",
        height=1.6,
        height_units=GeometrySourceUnits.INCHES,
        height_source_id="geometry-review:chaos-daemons:flesh-hounds:height",
        height_document_reference="Chaos Daemons Faction Pack p.26",
    ),
)


@dataclass(frozen=True)
class SupportSectionRow:
    subject: str
    engine: str
    documentation: str
    tests: str
    overall: str
    notes: str


@dataclass(frozen=True)
class DetachmentRuleSupportRow:
    faction_id: str
    detachment_id: str
    faction: str
    detachment: str
    engine: str
    documentation: str
    tests: str
    overall: str
    notes: str


@dataclass(frozen=True)
class DatasheetGroupReviewRow:
    datasheet: str
    datasheet_id: str
    source_basis: str
    ir_coverage: str
    supported_semantics: str
    semantics_needed: str
    catalog_blockers: str


@dataclass(frozen=True)
class ChaosDaemonsDatasheetReviewGroup:
    allegiance: str
    rows: tuple[DatasheetGroupReviewRow, ...]


@dataclass(frozen=True)
class RuntimeHookInventoryRow:
    hook_id: str
    ability_or_rule_labels: tuple[str, ...]


class RuntimeContentSemanticStatusCountsPayload(TypedDict):
    placeholder: int
    partial: int
    implemented: int


class RuntimeContentDetachmentSemanticCoveragePayload(TypedDict):
    detachment_id: str
    detachment_name: str
    semantic_status: str
    execution_record_count: int
    source_ids: list[str]
    module_path: str


class RuntimeContentFactionSemanticCoveragePayload(TypedDict):
    faction_id: str
    faction_name: str
    semantic_status: str
    execution_record_count: int
    source_ids: list[str]
    module_path: str
    detachment_status_counts: RuntimeContentSemanticStatusCountsPayload
    detachments: list[RuntimeContentDetachmentSemanticCoveragePayload]


class RuntimeContentSemanticCoveragePayload(TypedDict):
    december_target_responses: list[target_profile_report.Response]
    december_reactive_moves: list[reactive_move_report.Response]
    december_weapon_grants: list[weapon_grant_report.GrantRow]
    december_secured_objectives: list[sticky_report.Response]
    schema_version: str
    source_package_id: str
    source_package_hash: str
    faction_status_counts: RuntimeContentSemanticStatusCountsPayload
    detachment_status_counts: RuntimeContentSemanticStatusCountsPayload
    factions: list[RuntimeContentFactionSemanticCoveragePayload]


class MusteringSupportRowPayload(TypedDict):
    rule_id: str
    display_name: str
    faction_id: str | None
    allowed_base_faction_ids: list[str]
    source_id: str
    enforcement_surface: str
    support_stage: str
    enforcement_id: str
    tests_evidence: str
    notes: str


@dataclass(frozen=True)
class MusteringSupportRow:
    rule_id: str
    display_name: str
    faction_id: str | None
    allowed_base_faction_ids: tuple[str, ...]
    source_id: str
    enforcement_surface: str
    support_stage: str
    enforcement_id: str
    tests_evidence: str
    notes: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "rule_id",
            _validate_mustering_text("MusteringSupportRow rule_id", self.rule_id),
        )
        if not self.rule_id.startswith("army-mustering:"):
            raise ValueError("MusteringSupportRow rule_id must use army-mustering namespace.")
        object.__setattr__(
            self,
            "display_name",
            _validate_mustering_text("MusteringSupportRow display_name", self.display_name),
        )
        if self.faction_id is not None:
            object.__setattr__(
                self,
                "faction_id",
                _validate_mustering_text("MusteringSupportRow faction_id", self.faction_id),
            )
        object.__setattr__(
            self,
            "allowed_base_faction_ids",
            _validate_mustering_text_tuple(
                "MusteringSupportRow allowed_base_faction_ids",
                self.allowed_base_faction_ids,
            ),
        )
        if self.faction_id is None and not self.allowed_base_faction_ids:
            raise ValueError("MusteringSupportRow requires faction_id or allowed_base_faction_ids.")
        object.__setattr__(
            self,
            "source_id",
            _validate_mustering_text("MusteringSupportRow source_id", self.source_id),
        )
        object.__setattr__(
            self,
            "enforcement_surface",
            _validate_mustering_text(
                "MusteringSupportRow enforcement_surface",
                self.enforcement_surface,
            ),
        )
        object.__setattr__(
            self,
            "support_stage",
            _validate_mustering_support_stage(self.support_stage),
        )
        object.__setattr__(
            self,
            "enforcement_id",
            _validate_mustering_text("MusteringSupportRow enforcement_id", self.enforcement_id),
        )
        object.__setattr__(
            self,
            "tests_evidence",
            _validate_mustering_text("MusteringSupportRow tests_evidence", self.tests_evidence),
        )
        object.__setattr__(
            self,
            "notes",
            _validate_mustering_text("MusteringSupportRow notes", self.notes),
        )

    def to_payload(self) -> MusteringSupportRowPayload:
        return {
            "rule_id": self.rule_id,
            "display_name": self.display_name,
            "faction_id": self.faction_id,
            "allowed_base_faction_ids": list(self.allowed_base_faction_ids),
            "source_id": self.source_id,
            "enforcement_surface": self.enforcement_surface,
            "support_stage": self.support_stage,
            "enforcement_id": self.enforcement_id,
            "tests_evidence": self.tests_evidence,
            "notes": self.notes,
        }


class DatasheetSupportRowPayload(TypedDict):
    faction_id: str
    datasheet_id: str
    datasheet_name: str
    overall: str
    catalog_status: str
    model_geometry_status: str
    wargear_status: str
    weapon_keyword_status: str
    datasheet_ability_status: str
    faction_interaction_status: str
    tests_evidence: str
    notes: str
    ability_coverage_row_ids: list[str]
    detachment_ids: list[str]
    supported_detachment_ids: list[str]


@dataclass(frozen=True)
class DatasheetSupportRow:
    faction_id: str
    datasheet_id: str
    datasheet_name: str
    overall: str
    catalog_status: str
    model_geometry_status: str
    wargear_status: str
    weapon_keyword_status: str
    datasheet_ability_status: str
    faction_interaction_status: str
    tests_evidence: str
    notes: str
    ability_coverage_row_ids: tuple[str, ...]
    detachment_ids: tuple[str, ...]
    supported_detachment_ids: tuple[str, ...]

    def to_payload(self) -> DatasheetSupportRowPayload:
        return {
            "faction_id": self.faction_id,
            "datasheet_id": self.datasheet_id,
            "datasheet_name": self.datasheet_name,
            "overall": self.overall,
            "catalog_status": self.catalog_status,
            "model_geometry_status": self.model_geometry_status,
            "wargear_status": self.wargear_status,
            "weapon_keyword_status": self.weapon_keyword_status,
            "datasheet_ability_status": self.datasheet_ability_status,
            "faction_interaction_status": self.faction_interaction_status,
            "tests_evidence": self.tests_evidence,
            "notes": self.notes,
            "ability_coverage_row_ids": list(self.ability_coverage_row_ids),
            "detachment_ids": list(self.detachment_ids),
            "supported_detachment_ids": list(self.supported_detachment_ids),
        }


@dataclass(frozen=True)
class _ComponentEvidence:
    status: str
    notes: tuple[str, ...] = ()


_DETACHMENT_RULE_SUPPORT_OVERRIDES: dict[tuple[str, str], SupportSectionRow] = {
    (
        "aeldari",
        "path-of-the-outcast",
    ): SupportSectionRow(
        subject="Path of the Outcast",
        engine="Far-reaching Doom shooting-unit-selected hook",
        documentation="Source row, execution record, and generated matrix",
        tests="Focused hook, lifecycle, and hidden-target detection tests",
        overall="Full",
        notes=(
            "Runtime grants the +6 inch detection-range effect over the 11th Edition "
            "15 inch Hidden baseline and expires it after the source shoots."
        ),
    ),
    (
        "aeldari",
        "twilight-flickers",
    ): SupportSectionRow(
        subject="Twilight Flickers",
        engine=(
            "Dance of Distortion Stealth grant, Shadowfall Masks Fights First, Prelude Performer "
            'Scouts 6", Presaged Rehearsal Lance, Captivating Performance secured objective, '
            "and Phantasmal Mirage move"
        ),
        documentation="December 2026 faction pack v1.5 page 5 and generated matrix",
        tests="tests/factions/aeldari/unit/test_twilight_flickers.py",
        overall="Full",
        notes=(
            "Closed v1008 observations do not include this detachment page. The 9 December 2026 "
            "pack card is the operative text. Acrobatic pairing is a catalog construction "
            "constraint against Fateful Performance, Ghosts of the Webway, and Serpent's Brood."
        ),
    ),
    (
        "aeldari",
        "corsair-coterie",
    ): SupportSectionRow(
        subject="Corsair Coterie",
        engine=(
            "Relentless Raiders movement/charge completion mortal-wound hook, Void Thieves "
            "sticky objective-control hook, four enhancements, and six named Stratagem handlers"
        ),
        documentation="Adapter contract, architecture, and generated matrix",
        tests=(
            "Focused mustering, objective-control, movement-completion, turn-end, "
            "Stratagem-cost, runtime-modifier, Stratagem effect, targeting-restriction, "
            "and triggered-movement tests"
        ),
        overall="Full",
        notes=(
            "Includes Veterans of the Void mustering, objective-control ownership checks after "
            "sticky states, D6 2+ into D3 mortal wounds for enemies ending Normal/Advance/"
            "Fall Back/Charge moves on controlled objectives, Anhrathe sticky control, and "
            "Corsair Coterie Stratagem support."
        ),
    ),
    (
        "chaos-daemons",
        "blood-legion",
    ): SupportSectionRow(
        subject="Blood Legion",
        engine="Murdercall surge and Blood Tainted sticky-objective hooks",
        documentation="Source row, execution record, and generated matrix",
        tests="Focused triggered-move and phase-end objective-control tests",
        overall="Full",
        notes=(
            "Includes Khorne daemon, range, Aircraft, Battle-shock, and "
            "destruction-attribution gates."
        ),
    ),
    (
        "chaos-daemons",
        "cavalcade-of-chaos",
    ): SupportSectionRow(
        subject="Cavalcade of Chaos",
        engine=(
            "Unholy Avalanche Fall Back eligibility hook, three named Stratagem records, "
            "and two Enhancement bindings"
        ),
        documentation="Source row, execution record, and generated matrix",
        tests=("Focused Fall Back, Shoot, Charge, Stratagem, Enhancement, and handler-drift tests"),
        overall="Full",
        notes=(
            "Includes MOUNTED LEGIONES DAEMONICA Shoot and Charge permissions after Fall Back, "
            "Warp-Riders MOBILE, From Beyond the Veil ingress, Inescapable Manifestations "
            "Desperate Escape, Apocalyptic Steeds +1 Movement, and Soul-Shattering Charge "
            "melee targeting."
        ),
    ),
    (
        "chaos-daemons",
        "daemonic-incursion",
    ): SupportSectionRow(
        subject="Daemonic Incursion",
        engine="Warp Rifts generic IR reserve-arrival distance hook",
        documentation="Source row, execution record, and generated matrix",
        tests="Focused runtime hook and Deep Strike placement tests",
        overall="Full",
        notes=(
            "Allows qualifying LEGIONES DAEMONICA Deep Strike units wholly within Shadow "
            "of Chaos or within 6 inches of a matching source-backed Greater Daemon anchor "
            "to use the 6 inch enemy distance."
        ),
    ),
    (
        "chaos-daemons",
        "shadow-legion",
    ): SupportSectionRow(
        subject="Shadow Legion",
        engine=(
            "Mustering restrictions and keyword grants, Murderer's Cowl Advance "
            "eligibility, Penumbral Puppetry hit modifiers, Gloam Rot wound "
            "modifiers, Shadow's Caress snap-target restriction, Leaping Shadows "
            "Scouts grants, Mantle of Gloom Objective Control aura, Malice Made "
            "Manifest Fight-start mortal wounds, and Disciples of Be'lakor Dark "
            "Pacts hooks"
        ),
        documentation="Adapter contract, decision catalog, README, and generated matrix",
        tests=(
            "Focused mustering, runtime hook, modifier, target-restriction, "
            "Scouts enhancement, Mantle of Gloom engagement aura, Malice Made "
            "Manifest target/FNP routing, out-of-phase shooting, Be'lakor "
            "auto-pass, and Feel No Pain routing tests"
        ),
        overall="Full",
        notes=(
            "Includes Shadow Legion/Undivided/Deep Strike keyword grants, Thralls of "
            "the First Prince roster caps and exclusions, attached rules-unit Scouts "
            "9 grants from Leaping Shadows, attached rules-unit Engagement Range OC "
            "reduction from Mantle of Gloom, Fight-start D6/D3 mortal wounds from "
            "Malice Made Manifest, Dark Pacts selected-to-shoot/fight grants for "
            "Undivided units, Be'lakor Leadership auto-pass, and Shadow-source D3 "
            "mortal-wound Feel No Pain continuation."
        ),
    ),
    (
        "chaos-daemons",
        "lords-of-the-warp",
    ): SupportSectionRow(
        subject="Lords of the Warp",
        engine="Loci of Power generic IR Leadership and Objective Control modifiers",
        documentation="Source row, execution record, adapter contract, and generated matrix",
        tests="Focused RuleIR, target-filtering, runtime manifest, and Stratagem targeting tests",
        overall="Full",
        notes=(
            "Friendly LEGIONES DAEMONICA CHARACTER models excluding MONSTER models gain "
            "+1 Leadership and +1 Objective Control through the shared characteristic "
            "modifier path."
        ),
    ),
    (
        "emperors-children",
        "court-of-the-phoenician",
    ): SupportSectionRow(
        subject="Court of the Phoenician",
        engine=(
            "Static RuleIR runtime bundle for two detachment rules, four enhancement bindings, "
            "and six Stratagem records"
        ),
        documentation="Source rows, generated matrix, and WS14 remediation status",
        tests=(
            "Lifecycle bundle, runtime-modifier, ability-hook, Stratagem lifecycle, replay, and "
            "runtime-boundary tests"
        ),
        overall="Full",
        notes=(
            "Covers Sensational Performance target restrictions and melee Strength/AP bonuses, "
            "Master of the Pageant CP reduction, all four Enhancements, and all six Stratagems "
            "through the shared generic RuleIR runtime."
        ),
    ),
    (
        "emperors-children",
        "mercurial-host",
    ): SupportSectionRow(
        subject="Mercurial Host",
        engine="Quicksilver Grace uses the shared Advance-roll reroll",
        documentation="Current Phase 17F execution records and the generated semantic matrix",
        tests="Movement, redeploy, Fight, shooting reactions, and replay",
        overall="Full",
        notes="The detachment rule, four Enhancements, and six Stratagems have runtime coverage.",
    ),
    (
        "emperors-children",
        "coterie-of-the-conceited",
    ): SupportSectionRow(
        subject="Coterie of the Conceited",
        engine="Round-start pledge, end-of-round settlement, and Pact point bonuses",
        documentation="Current Phase 17F execution records and the generated semantic matrix",
        tests="Pledge settlement, damage allocation, Fight targeting, and replay",
        overall="Full",
        notes="The detachment rule, four Enhancements, and six Stratagems have runtime coverage.",
    ),
    (
        "emperors-children",
        "spectacle-of-slaughter",
    ): SupportSectionRow(
        subject="Spectacle of Slaughter",
        engine=(
            "Static RuleIR runtime bundle for the detachment rule, two enhancement "
            "bindings, and three Stratagem records"
        ),
        documentation="Source rows, generated matrix, and WS14 remediation status",
        tests="Lifecycle bundle, enhancement hook, Stratagem lifecycle, and runtime boundary tests",
        overall="Full",
        notes=(
            "Covers Entitled to Victory Fights First grants, Beguiling Grotesquerie "
            "Snap Shooting target restriction, Eager Patrons Move modifier, Honour Is "
            "for Fools Precision, Single-minded Strike charge transit permission, and "
            "Intoxicated by Triumph triggered movement."
        ),
    ),
    (
        "orks",
        "more-dakka",
    ): SupportSectionRow(
        subject="More Dakka!",
        engine=(
            "Static RuleIR runtime bundle for the detachment rule, four enhancement "
            "bindings, and six Stratagem records"
        ),
        documentation="Source rows, generated matrix, and WS14 runbook",
        tests="Lifecycle bundle, enhancement hook, Stratagem lifecycle, and runtime boundary tests",
        overall="Full",
        notes=(
            "Generic RuleIR rows execute from structured payloads through the "
            "lifecycle-scoped runtime bundle, including Call Dat Dakka through the "
            "public lifecycle decision entrypoint."
        ),
    ),
    (
        "chaos-daemons",
        "warptide",
    ): SupportSectionRow(
        subject="Warptide",
        engine="Shudderblink generic IR advance-move and advance-eligibility hooks",
        documentation="Source row, execution record, and generated matrix",
        tests="Focused generic registry, advance-grant, and Warptide RuleIR tests",
        overall="Full",
        notes=(
            "Qualifying LEGIONES DAEMONICA BATTLELINE units gain automatic Assault "
            "weapon-keyword effects after Advances and remain eligible to declare charges."
        ),
    ),
}

_RUNTIME_SOURCE_LABEL_OVERRIDES: Mapping[str, str] = {
    "phase17f:phase17e:aeldari:army-rule": "Battle Focus",
    "phase17f:phase17e:aeldari:path-of-the-outcast:enhancements": (
        "Path of the Outcast Enhancements"
    ),
    "phase17f:phase17e:aeldari:path-of-the-outcast:far-reaching-doom": ("Far-reaching Doom"),
    "phase17f:phase17e:astra-militarum:army-rule": "Voice of Command",
    "phase17f:phase17e:black-templars:army-rule": "Templar Vows",
    "phase17f:phase17e:chaos-daemons:army-rule": "The Shadow of Chaos",
    "phase17f:phase17e:chaos-daemons:blood-legion:rule": "Blood Legion",
    "phase17f:phase17e:chaos-daemons:cavalcade-of-chaos:enhancements": (
        "Cavalcade of Chaos Upgrades"
    ),
    "phase17f:phase17e:chaos-daemons:cavalcade-of-chaos:rule": "Unholy Avalanche",
    "phase17f:phase17e:chaos-daemons:cavalcade-of-chaos:stratagems": (
        "Cavalcade of Chaos Stratagems"
    ),
    "phase17f:phase17e:chaos-daemons:daemonic-incursion:rule": "Warp Rifts",
    "phase17f:phase17e:chaos-daemons:shadow-legion:rule": "Shadow Legion",
    "phase17f:phase17e:chaos-daemons:warptide:rule": "Shudderblink",
    adepta_sororitas_army_rule.SOURCE_RULE_ID: "Acts of Faith",
    adepta_sororitas_army_rule.TRIUMPH_RELICS_SOURCE_RULE_ID: "Relics of the Matriarchs",
    adeptus_custodes_army_rule.SOURCE_RULE_ID: "Martial Ka'tah",
    adeptus_mechanicus_army_rule.SOURCE_RULE_ID: "Doctrina Imperatives",
    adeptus_mechanicus_army_rule.HOOK_ID: "Doctrina Imperatives",
    adeptus_mechanicus_army_rule.PROTECTOR_HIT_MODIFIER_ID: (
        "Doctrina Imperatives - Protector Melee Hit Roll"
    ),
    adeptus_mechanicus_army_rule.WEAPON_PROFILE_MODIFIER_ID: (
        "Doctrina Imperatives - Weapon Profile"
    ),
    "phase17f:phase17e:chaos-knights:army-rule": "Harbingers of Dread",
    "phase17f:phase17e:chaos-space-marines:army-rule": "Dark Pacts",
    "phase17f:phase17e:death-guard:army-rule": "Nurgle's Gift",
    "phase17f:phase17e:drukhari:army-rule": "Power from Pain",
    "phase17f:phase17e:emperors-children:army-rule": "Thrill Seekers",
    genestealer_cults_cult_ambush.SOURCE_RULE_ID: "Cult Ambush",
    "phase17f:phase17e:imperial-knights:army-rule": "Code Chivalric",
    imperial_knights_army_rule.BONDSMAN_SOURCE_RULE_ID: "Bondsman",
    "phase17f:phase17e:leagues-of-votann:army-rule": "Prioritised Efficiency",
    "phase17g:space-marines:army-rule": "Oath of Moment",
    "phase17f:phase17e:tau-empire:army-rule": "For the Greater Good",
    "phase17f:phase17e:thousand-sons:army-rule": "Cabal of Sorcerers",
    tyranids_army_rule.SOURCE_RULE_ID: "Shadow in the Warp / Synapse",
    "phase17f:phase17e:world-eaters:army-rule": "Blessings of Khorne",
    "phase17g:aeldari:corsair-coterie:enhancements": "Corsair Coterie Enhancements",
    "phase17g:aeldari:corsair-coterie:relentless-raiders": "Corsair Coterie",
    "phase17g:aeldari:corsair-coterie:stratagems": "Corsair Coterie Stratagems",
}

_RUNTIME_ID_LABEL_OVERRIDES: Mapping[str, str] = {
    "phase17g:aeldari:corsair-coterie:stratagems:outcast-ambush:weapon-profile": ("Outcast Ambush"),
    "warhammer_40000_11th:aeldari:army_rule:fade_back": "Battle Focus - Fade Back",
    "warhammer_40000_11th:aeldari:army_rule:flitting_shadows": ("Battle Focus - Flitting Shadows"),
    "warhammer_40000_11th:aeldari:army_rule:opportunity_seized": (
        "Battle Focus - Opportunity Seized"
    ),
    "warhammer_40000_11th:aeldari:army_rule:star_engines": ("Battle Focus - Star Engines"),
    "warhammer_40000_11th:aeldari:army_rule:sudden_strike": ("Battle Focus - Sudden Strike"),
    "warhammer_40000_11th:aeldari:army_rule:swift_as_the_wind": (
        "Battle Focus - Swift as the Wind"
    ),
    adepta_sororitas_army_rule.TRIUMPH_RELICS_BATTLE_ROUND_START_HOOK_ID: (
        "Relics of the Matriarchs"
    ),
    adepta_sororitas_army_rule.TRIUMPH_BLOODY_ROSE_WEAPON_PROFILE_MODIFIER_ID: (
        "Relics of the Matriarchs - Petals of the Bloody Rose"
    ),
    adepta_sororitas_army_rule.TRIUMPH_FIERY_HEART_ADVANCE_MODIFIER_ID: (
        "Relics of the Matriarchs - The Fiery Heart Advance"
    ),
    adepta_sororitas_army_rule.TRIUMPH_FIERY_HEART_CHARGE_MODIFIER_ID: (
        "Relics of the Matriarchs - The Fiery Heart Charge"
    ),
    adepta_sororitas_army_rule.TRIUMPH_FIERY_HEART_MOVEMENT_MODIFIER_ID: (
        "Relics of the Matriarchs - The Fiery Heart Move"
    ),
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command": ("Voice of Command"),
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:battle-shock": (
        "Voice of Command"
    ),
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:movement": (
        "Voice of Command - Move! Move! Move!"
    ),
    (
        "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:objective-control"
    ): "Voice of Command - Duty and Honour!",
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:save-option": (
        "Voice of Command - Take Cover!"
    ),
    (
        "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:unit-characteristic"
    ): "Voice of Command - Duty and Honour!",
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:weapon-profile": (
        "Voice of Command - Weapon Orders"
    ),
    chaos_knights_army_rule.HOOK_ID: "Harbingers of Dread",
    chaos_knights_army_rule.BATTLE_SHOCK_HOOK_ID: "Harbingers of Dread - Battle-shock",
    chaos_knights_army_rule.LEADERSHIP_MODIFIER_ID: (
        "Harbingers of Dread - Deathly Terror and Despair"
    ),
    chaos_knights_army_rule.DARKNESS_ABILITY_GRANT_ID: "Harbingers of Dread - Darkness",
    chaos_knights_army_rule.DOOM_WOUND_MODIFIER_ID: "Harbingers of Dread - Doom",
    imperial_knights_army_rule.HOOK_ID: "Code Chivalric",
    imperial_knights_army_rule.SETUP_HOOK_ID: "Code Chivalric - Oath Selection",
    imperial_knights_army_rule.UNIT_DESTROYED_HOOK_ID: "Code Chivalric",
    imperial_knights_army_rule.END_TURN_EVENT_HANDLER_ID: "Code Chivalric",
    imperial_knights_army_rule.END_BATTLE_ROUND_EVENT_HANDLER_ID: "Code Chivalric",
    imperial_knights_army_rule.END_TURN_SUBSCRIPTION_ID: "Code Chivalric",
    imperial_knights_army_rule.END_BATTLE_ROUND_SUBSCRIPTION_ID: "Code Chivalric",
    imperial_knights_army_rule.BONDSMAN_HOOK_ID: "Bondsman",
    f"{imperial_knights_army_rule.HOOK_ID}:martial-valour:shooting": (
        "Code Chivalric - Martial Valour"
    ),
    f"{imperial_knights_army_rule.HOOK_ID}:martial-valour:fight": (
        "Code Chivalric - Martial Valour"
    ),
    f"{imperial_knights_army_rule.HOOK_ID}:eager:movement-budget": (
        "Code Chivalric - Eager for the Challenge"
    ),
    f"{imperial_knights_army_rule.HOOK_ID}:eager:charge-roll": (
        "Code Chivalric - Eager for the Challenge"
    ),
    f"{imperial_knights_army_rule.HOOK_ID}:legacy:objective-control": (
        "Code Chivalric - Legacy Unsullied"
    ),
    f"{imperial_knights_army_rule.HOOK_ID}:legacy:leadership": (
        "Code Chivalric - Legacy Unsullied"
    ),
    tau_empire_army_rule.HOOK_ID: "For the Greater Good",
    tau_empire_army_rule.WEAPON_PROFILE_MODIFIER_ID: "For the Greater Good - Weapon Profile",
    adeptus_mechanicus_army_rule.HOOK_ID: "Doctrina Imperatives",
    adeptus_mechanicus_army_rule.PROTECTOR_HIT_MODIFIER_ID: (
        "Doctrina Imperatives - Protector Melee Hit Roll"
    ),
    adeptus_mechanicus_army_rule.WEAPON_PROFILE_MODIFIER_ID: (
        "Doctrina Imperatives - Weapon Profile"
    ),
    thousand_sons_army_rule.HOOK_ID: "Cabal of Sorcerers",
    thousand_sons_army_rule.MORTAL_WOUND_FEEL_NO_PAIN_HOOK_ID: (
        "Cabal of Sorcerers - Mortal Wound Feel No Pain"
    ),
    thousand_sons_army_rule.WEAPON_PROFILE_MODIFIER_ID: ("Cabal of Sorcerers - Weapon Profile"),
    genestealer_cults_cult_ambush.SOURCE_RULE_ID: "Cult Ambush",
    genestealer_cults_cult_ambush.BATTLE_FORMATION_HOOK_ID: "Cult Ambush",
    genestealer_cults_cult_ambush.UNIT_DESTROYED_HOOK_ID: "Cult Ambush",
    genestealer_cults_cult_ambush.TURN_END_HOOK_ID: "Cult Ambush",
    tyranids_army_rule.HOOK_ID: "Shadow in the Warp / Synapse",
    tyranids_army_rule.BATTLE_SHOCK_HOOK_ID: "Shadow in the Warp / Synapse - Battle-shock",
    tyranids_army_rule.WEAPON_PROFILE_MODIFIER_ID: (
        "Shadow in the Warp / Synapse - Weapon Profile"
    ),
    SPACE_MARINE_CHAPTERS_SOURCE_ID: "Space Marine Chapters",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:archraider": ("Archraider"),
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:archraider:lord_of_deceit": (
        "Archraider"
    ),
    (
        "warhammer_40000_11th:aeldari:detachment:corsair_coterie:archraider:lord_of_deceit_choice"
    ): "Archraider",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:archraider:select_model": (
        "Archraider"
    ),
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:infamy": "Infamy",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:infamy:objective_control": ("Infamy"),
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:relentless_raiders": (
        "Relentless Raiders"
    ),
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:void_thieves": ("Void Thieves"),
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:voidstone": "Voidstone",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:voidstone:save_option": ("Voidstone"),
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:webway_pathstone": (
        "Webway Pathstone"
    ),
    (
        "warhammer_40000_11th:aeldari:detachment:corsair_coterie:webway_pathstone:deep_strike"
    ): "Webway Pathstone",
    (
        "warhammer_40000_11th:aeldari:detachment:corsair_coterie:webway_pathstone:turn_end_reserves"
    ): "Webway Pathstone",
    "warhammer_40000_11th:aeldari:detachment:path_of_the_outcast:assassins_eye_upgrade": (
        "Assassins' Eye"
    ),
    (
        "warhammer_40000_11th:aeldari:detachment:path_of_the_outcast:camouflaged_snipers_upgrade"
    ): "Camouflaged Snipers",
    "warhammer_40000_11th:aeldari:path_of_the_outcast:far_reaching_doom:selected_shooting_unit": (
        "Far-reaching Doom"
    ),
    "warhammer_40000_11th:chaos_daemons:detachment:blood_legion:blood_tainted": ("Blood Tainted"),
    "warhammer_40000_11th:chaos_daemons:detachment:blood_legion:murdercall": ("Murdercall"),
    (
        "warhammer_40000_11th:chaos_daemons:detachment:cavalcade_of_chaos:"
        "apocalyptic_steeds_upgrade"
    ): "Apocalyptic Steeds Upgrade",
    (
        "warhammer_40000_11th:chaos_daemons:detachment:cavalcade_of_chaos:"
        "soul_shattering_charge_upgrade"
    ): "Soul-Shattering Charge Upgrade",
    "warhammer_40000_11th:chaos_daemons:detachment:cavalcade_of_chaos:unholy_avalanche": (
        "Unholy Avalanche"
    ),
    "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:warp_rifts": ("Warp Rifts"),
    "warhammer_40000_11th:chaos_daemons:datasheet:bloodthirster:daemon_lord_of_khorne": (
        "Daemon Lord of Khorne"
    ),
    "warhammer_40000_11th:chaos_daemons:datasheet:bloodthirster:relentless_carnage": (
        "Relentless Carnage"
    ),
    (
        "warhammer_40000_11th:chaos_daemons:datasheet:bloodthirster:"
        "relentless_carnage:mortal-wound-fnp"
    ): "Relentless Carnage - Mortal Wound Feel No Pain",
    "warhammer_40000_11th:chaos_daemons:datasheet:lord_of_change:daemon_lord_of_tzeentch": (
        "Daemon Lord of Tzeentch"
    ),
    "warhammer_40000_11th:chaos_daemons:datasheet:plaguebearers:infected_outbreak": (
        "Infected Outbreak"
    ),
    adepta_sororitas_army_rule.TURN_START_HOOK_ID: "Acts of Faith",
    adepta_sororitas_army_rule.UNIT_DESTROYED_HOOK_ID: "Acts of Faith",
    adeptus_custodes_army_rule.DACATARAI_HOOK_ID: "Martial Ka'tah - Dacatarai",
    adeptus_custodes_army_rule.RENDAX_HOOK_ID: "Martial Ka'tah - Rendax",
    adeptus_custodes_army_rule.WEAPON_PROFILE_MODIFIER_ID: "Martial Ka'tah - Weapon Profile",
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:battle-shock-failed": (
        "Power from Pain"
    ),
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:command-phase-start": (
        "Power from Pain"
    ),
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:enemy-unit-destroyed": (
        "Power from Pain"
    ),
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:hatred-eternal-fight": (
        "Power from Pain - Hatred Eternal"
    ),
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:hatred-eternal-shooting": (
        "Power from Pain - Hatred Eternal"
    ),
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:lithe-agility-advance": (
        "Power from Pain - Lithe Agility"
    ),
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:lithe-agility-charge": (
        "Power from Pain - Lithe Agility"
    ),
    "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne:rage_fuelled_invigoration": (
        "Blessings of Khorne - Rage-fuelled Invigoration"
    ),
    "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne:total_carnage": (
        "Blessings of Khorne - Total Carnage"
    ),
    (
        "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne:"
        "unbridled_bloodlust:charge_roll"
    ): "Blessings of Khorne - Unbridled Bloodlust",
    "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne:weapon-profile-keywords": (
        "Blessings of Khorne"
    ),
    "warhammer_40000_11th:orks:army_rule:waaagh": "Waaagh!",
    "warhammer_40000_11th:orks:army_rule:waaagh:advance-eligibility": "Waaagh!",
    "warhammer_40000_11th:orks:army_rule:waaagh:invulnerable-save": "Waaagh!",
    "warhammer_40000_11th:orks:army_rule:waaagh:weapon-profile": "Waaagh!",
}


def main() -> None:
    args = _parse_args()
    source_json_dir = _resolve_repo_path(args.source_json_dir)
    output_dir = _resolve_repo_path(args.output_dir)
    docs_path = _resolve_repo_path(args.docs_path)
    faction_docs_dir = _resolve_repo_path(args.faction_docs_dir)
    package = _ability_support_catalog_package(source_json_dir=source_json_dir)
    rows = _ability_support_matrix_rows_from_package(package)
    category_rows = ability_coverage_category_rows(rows)
    datasheet_rows = _datasheet_support_rows_from_package(
        package=package,
        ability_rows=rows,
    )
    mustering_rows = mustering_support_rows()
    row_payloads = ability_coverage_rows_payload(rows)
    category_payloads = ability_coverage_category_rows_payload(category_rows)
    datasheet_payloads = datasheet_support_rows_payload(datasheet_rows)
    mustering_payloads = mustering_support_rows_payload(mustering_rows)
    runtime_semantic_payload = runtime_content_semantic_coverage_payload()
    semantic_audit = cross_source_semantic_audit(source_json_dir=source_json_dir)
    maulerfiend_support = maulerfiend_cross_faction_support(
        datasheet_support_rows=datasheet_rows,
        semantic_audit=semantic_audit,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_json(output_dir / "ability_coverage_rows.json", row_payloads)
    _write_json(output_dir / "ability_support_category_rows.json", category_payloads)
    _write_json(output_dir / "datasheet_support_rows.json", datasheet_payloads)
    _write_json(output_dir / "mustering_support_rows.json", mustering_payloads)
    _write_json(output_dir / "runtime_content_semantic_coverage.json", runtime_semantic_payload)
    _write_json(
        output_dir / "maulerfiend_cross_faction_support.json",
        maulerfiend_support,
    )
    _write_json(
        output_dir / "cross_source_semantic_equivalence.json",
        semantic_audit.to_payload(),
    )
    docs_path.write_text(
        support_matrix_markdown(
            category_payloads,
            ability_rows=row_payloads,
            runtime_semantic_coverage=runtime_semantic_payload,
            maulerfiend_support=maulerfiend_support,
        ),
        encoding="utf-8",
    )
    _resolve_repo_path(DEFAULT_SEMANTIC_EQUIVALENCE_DOCS_PATH).write_text(
        semantic_equivalence_markdown(semantic_audit),
        encoding="utf-8",
    )
    faction_docs_dir.mkdir(parents=True, exist_ok=True)
    for filename, markdown in faction_support_markdown_files(
        datasheet_support_rows=datasheet_rows,
        ability_rows=rows,
        leader_attachment_evidence_datasheet_ids=(
            leader_attachment_consumer_evidence_datasheet_ids(
                source_json_dir=source_json_dir,
            )
        ),
        semantic_audit=semantic_audit,
        maulerfiend_support=maulerfiend_support,
    ).items():
        (faction_docs_dir / filename).write_text(markdown, encoding="utf-8")


def ability_support_matrix_rows(
    *,
    source_json_dir: Path = DEFAULT_SOURCE_JSON_DIR,
) -> tuple[AbilityCoverageRow, ...]:
    return _ability_support_matrix_rows_from_package(
        _ability_support_catalog_package(source_json_dir=source_json_dir)
    )


def datasheet_support_rows(
    *,
    source_json_dir: Path = DEFAULT_SOURCE_JSON_DIR,
) -> tuple[DatasheetSupportRow, ...]:
    package = _ability_support_catalog_package(source_json_dir=source_json_dir)
    ability_rows = _ability_support_matrix_rows_from_package(package)
    return _datasheet_support_rows_from_package(package=package, ability_rows=ability_rows)


def runtime_content_semantic_coverage_payload() -> RuntimeContentSemanticCoveragePayload:
    rows = tuple(generated_runtime_content_rows())
    faction_rows_by_id = {
        row.content_id: row
        for row in rows
        if row.family is RuntimeContentModuleFamily.FACTION
        and row.support_status is RuntimeContentSupportStatus.SUPPORTED
    }
    detachment_rows_by_id = {
        row.content_id: row
        for row in rows
        if row.family is RuntimeContentModuleFamily.DETACHMENT
        and row.support_status is RuntimeContentSupportStatus.SUPPORTED
    }
    source_package_ids = tuple(sorted({row.source_package_id for row in rows}))
    source_package_hashes = tuple(
        sorted({row.source_package_hash for row in rows if row.source_package_hash is not None})
    )
    if len(source_package_ids) != 1 or len(source_package_hashes) != 1:
        raise ValueError("Runtime content semantic coverage requires one source package identity.")

    faction_payloads: list[RuntimeContentFactionSemanticCoveragePayload] = []
    for faction_row in faction_detachments_2026_27.faction_rows():
        runtime_faction_row = faction_rows_by_id.get(faction_row.faction_id)
        if runtime_faction_row is None:
            raise ValueError("Runtime content semantic coverage is missing a faction manifest row.")
        detachment_payloads: list[RuntimeContentDetachmentSemanticCoveragePayload] = []
        runtime_detachment_rows = []
        for detachment_row in faction_detachments_2026_27.detachment_rows():
            if detachment_row.faction_id != faction_row.faction_id:
                continue
            runtime_detachment_row = detachment_rows_by_id.get(detachment_row.detachment_id)
            if runtime_detachment_row is None:
                raise ValueError(
                    "Runtime content semantic coverage is missing a detachment manifest row."
                )
            runtime_detachment_rows.append(runtime_detachment_row)
            detachment_payloads.append(
                {
                    "detachment_id": detachment_row.detachment_id,
                    "detachment_name": detachment_row.name,
                    "semantic_status": runtime_detachment_row.semantic_status.value,
                    "execution_record_count": len(runtime_detachment_row.execution_record_ids),
                    "source_ids": list(runtime_detachment_row.source_ids),
                    "module_path": _required_module_path(runtime_detachment_row.module_path),
                }
            )
        faction_payloads.append(
            {
                "faction_id": faction_row.faction_id,
                "faction_name": faction_row.name,
                "semantic_status": runtime_faction_row.semantic_status.value,
                "execution_record_count": len(runtime_faction_row.execution_record_ids),
                "source_ids": list(runtime_faction_row.source_ids),
                "module_path": _required_module_path(runtime_faction_row.module_path),
                "detachment_status_counts": _runtime_semantic_status_counts(
                    tuple(row.semantic_status for row in runtime_detachment_rows)
                ),
                "detachments": detachment_payloads,
            }
        )

    return {
        "schema_version": RUNTIME_CONTENT_SEMANTIC_COVERAGE_SCHEMA_VERSION,
        "source_package_id": source_package_ids[0],
        "source_package_hash": source_package_hashes[0],
        "faction_status_counts": _runtime_semantic_status_counts(
            tuple(row.semantic_status for row in faction_rows_by_id.values())
        ),
        "detachment_status_counts": _runtime_semantic_status_counts(
            tuple(row.semantic_status for row in detachment_rows_by_id.values())
        ),
        "factions": faction_payloads,
        "december_target_responses": target_profile_report.responses(),
        "december_reactive_moves": reactive_move_report.responses(),
        "december_weapon_grants": weapon_grant_report.rows(),
        "december_secured_objectives": sticky_report.responses(),
    }


def datasheet_support_rows_payload(
    rows: tuple[DatasheetSupportRow, ...],
) -> list[DatasheetSupportRowPayload]:
    if type(rows) is not tuple:
        raise ValueError("Datasheet support rows must be a tuple.")
    for row in rows:
        if type(row) is not DatasheetSupportRow:
            raise ValueError("Datasheet support payloads require DatasheetSupportRow values.")
    return [row.to_payload() for row in rows]


def mustering_support_rows() -> tuple[MusteringSupportRow, ...]:
    rows = (
        MusteringSupportRow(
            rule_id=ATTACHMENT_DECLARATION_MUSTERING_CONSUMER_ID,
            display_name="Leader and Support attachment declarations",
            faction_id=None,
            allowed_base_faction_ids=("any",),
            source_id=ATTACHMENT_ELIGIBILITY_SOURCE_ID,
            enforcement_surface="catalog_generation/army_mustering",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="roster_attachment_validation:resolve_attached_unit_formations",
            tests_evidence=(
                "tests/unit/test_phase9c_mustering.py::"
                "test_attachment_declarations_form_runtime_attached_unit_from_structured_catalog; "
                "tests/unit/rules/test_wahapedia_bridge_catalog.py::"
                "test_phase17k_support_ability_marks_attachment_eligibility_role_as_support"
            ),
            notes=(
                "Consumes every structured attachment target through the shared army-mustering "
                "path, preserves target-specific source IDs on the attached-unit formation, "
                "and rejects catalog targets that are not present in the same catalog."
            ),
        ),
        MusteringSupportRow(
            rule_id="army-mustering:daemonic-pact",
            display_name="Daemonic Pact",
            faction_id="chaos-daemons",
            allowed_base_faction_ids=("chaos-knights", "chaos-space-marines"),
            source_id=DAEMONIC_PACT_SOURCE_ID,
            enforcement_surface="army_mustering/list_validation",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="army_mustering:_append_daemonic_pact_violations",
            tests_evidence=(
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_daemonic_pact_allows_legiones_daemonica_allies; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_daemonic_pact_reports_roster_violations; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_daemonic_pact_points_cap_scales_by_battle_size"
            ),
            notes=(
                "Allows LEGIONES DAEMONICA allies for Chaos Knights or Heretic Astartes "
                "armies, enforces battle-size points caps, god Battleline ratios, base-model "
                "keywords, and allied Warlord/Enhancement restrictions."
            ),
        ),
        MusteringSupportRow(
            rule_id="army-mustering:dreadblades",
            display_name="Dreadblades",
            faction_id="chaos-knights",
            allowed_base_faction_ids=("chaos",),
            source_id=DREADBLADES_SOURCE_ID,
            enforcement_surface="army_mustering/list_validation",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="army_mustering:_append_dreadblades_violations",
            tests_evidence=(
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_dreadblades_allows_one_titanic_or_three_war_dogs_for_chaos_armies; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_dreadblades_reports_roster_violations"
            ),
            notes=(
                "Allows Chaos armies to include either one TITANIC Chaos Knights model or up "
                "to three WAR DOG models, and forbids allied Enhancements and Warlords."
            ),
        ),
        MusteringSupportRow(
            rule_id="army-mustering:cult-of-the-dark-gods",
            display_name="Cult of the Dark Gods",
            faction_id="chaos-space-marines",
            allowed_base_faction_ids=("chaos-space-marines",),
            source_id=CULT_OF_DARK_GODS_SOURCE_ID,
            enforcement_surface="army_mustering/list_validation/army_factory",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="army_mustering:_append_cult_of_dark_gods_violations",
            tests_evidence=(
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_cult_of_dark_gods_allows_cult_units_and_replaces_faction_keywords; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_cult_of_dark_gods_points_cap_scales_by_battle_size"
            ),
            notes=(
                "Allows selected cult datasheets in Heretic Astartes armies, enforces "
                "battle-size points caps, and replaces faction keywords during army creation."
            ),
        ),
        MusteringSupportRow(
            rule_id="army-mustering:drukhari-corsairs-and-travelling-players",
            display_name="Corsairs and Travelling Players",
            faction_id="drukhari",
            allowed_base_faction_ids=("drukhari",),
            source_id=DRUKHARI_CORSAIRS_AND_TRAVELLING_PLAYERS_SOURCE_ID,
            enforcement_surface="army_mustering/list_validation",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="army_mustering:_append_drukhari_corsairs_and_travelling_players_violations",
            tests_evidence=(
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_drukhari_corsairs_and_travelling_players_allows_allies; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_drukhari_corsairs_reports_roster_violations; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_drukhari_corsairs_rejects_other_faction_allies"
            ),
            notes=(
                "Allows non-DRUKHARI HARLEQUINS and ANHRATHE allies under Incursion, Strike "
                "Force, and Onslaught caps; forbids allied Warlords and Enhancements."
            ),
        ),
        MusteringSupportRow(
            rule_id=aeldari_mustering.DISPARATE_PATHS_MUSTERING_CONSUMER_ID,
            display_name="Disparate Paths",
            faction_id="aeldari",
            allowed_base_faction_ids=("aeldari",),
            source_id=DISPARATE_PATHS_MUSTERING_SOURCE_ID,
            enforcement_surface="catalog_generation/list_validation/army_mustering",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id=aeldari_mustering.DISPARATE_PATHS_FACTION_ACCESS_BINDING_ID,
            tests_evidence=(
                "tests/unit/rules/test_wahapedia_bridge_catalog.py::"
                "test_aeldari_disparate_paths_keeps_battle_focus_primary_and_descriptor_source; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_aeldari_disparate_paths_allows_source_linked_harlequin_in_asuryani_army; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_aeldari_disparate_paths_rejects_unlinked_or_unrelated_datasheet; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_aeldari_disparate_paths_preserves_path_of_damnation_warlord_prohibition"
            ),
            notes=(
                "Allows a source-linked HARLEQUINS datasheet carrying Disparate Paths in an "
                "ASURYANI Battle Focus army while leaving unrelated or unlinked datasheets "
                "illegal; datasheet-specific Warlord restrictions remain authoritative."
            ),
        ),
        MusteringSupportRow(
            rule_id="army-mustering:freeblades",
            display_name="Freeblades",
            faction_id="imperial-knights",
            allowed_base_faction_ids=("imperium",),
            source_id=FREEBLADES_SOURCE_ID,
            enforcement_surface="army_mustering/list_validation",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="army_mustering:_append_freeblades_violations",
            tests_evidence=(
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_freeblades_allows_one_titanic_or_three_armigers_for_"
                "imperium_armies; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_freeblades_reports_roster_violations; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_phase17g_freeblades_rejects_non_imperium_faction_access"
            ),
            notes=(
                "Allows Imperium armies to include either one TITANIC Imperial Knights model "
                "or up to three ARMIGER models, and forbids allied Enhancements and Warlords."
            ),
        ),
        MusteringSupportRow(
            rule_id="army-mustering:shadow-legion-thralls-of-the-first-prince",
            display_name="Shadow Legion Thralls of the First Prince",
            faction_id="chaos-daemons",
            allowed_base_faction_ids=("chaos-daemons",),
            source_id=SHADOW_LEGION_SOURCE_ID,
            enforcement_surface="army_mustering/list_validation/army_factory",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="army_mustering:_append_shadow_legion_violations",
            tests_evidence=(
                "tests/unit/test_phase17g_chaos_daemons_shadow_legion.py::"
                "test_shadow_legion_mustering_grants_keywords_and_deep_strike; "
                "tests/unit/test_phase17g_chaos_daemons_shadow_legion.py::"
                "test_shadow_legion_roster_reports_thralls_and_forbidden_units"
            ),
            notes=(
                "Enforces Shadow Legion detachment restrictions, Heretic Astartes Thralls "
                "allow-list and points caps, forbidden Daemon Prince/Epic Hero selections, "
                "and grants Shadow Legion, Undivided, and Deep Strike keywords."
            ),
        ),
        MusteringSupportRow(
            rule_id="army-mustering:space-marine-chapters",
            display_name="Space Marine Chapters",
            faction_id="space-marines",
            allowed_base_faction_ids=("space-marines",),
            source_id=SPACE_MARINE_CHAPTERS_SOURCE_ID,
            enforcement_surface="army_mustering/list_validation",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="army_mustering:_append_space_marine_chapter_violations",
            tests_evidence=(
                "tests/unit/test_phase17g_space_marines_army_rule.py::"
                "test_space_marine_chapters_enforce_black_templars_and_space_wolves; "
                "tests/unit/test_phase17g_space_marines_army_rule.py::"
                "test_space_marine_chapters_enforce_deathwatch_restrictions"
            ),
            notes=(
                "Enforces one-Chapter roster restrictions plus Black Templars, Space Wolves, "
                "and Deathwatch forbidden-unit gates for Adeptus Astartes armies."
            ),
        ),
        MusteringSupportRow(
            rule_id=SUPREME_COMMANDER_MUSTERING_CONSUMER_ID,
            display_name="Supreme Commander",
            faction_id=None,
            allowed_base_faction_ids=("any",),
            source_id="core:supreme-commander",
            enforcement_surface="roster_bearer_validation/list_validation",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="roster_bearer_validation:_append_supreme_commander_warlord_violations",
            tests_evidence=(
                "tests/unit/test_phase9c_mustering.py::"
                "test_mustering_requires_supreme_commander_to_be_warlord; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_mustering_warlord_forbidden_rule_takes_precedence_over_supreme_commander"
            ),
            notes=(
                "Consumes structured Supreme Commander mustering descriptors and requires an "
                "eligible Supreme Commander unit to be selected as Warlord when present."
            ),
        ),
        MusteringSupportRow(
            rule_id=WARLORD_RESTRICTION_MUSTERING_CONSUMER_ID,
            display_name="Datasheet Warlord restrictions",
            faction_id=None,
            allowed_base_faction_ids=("any",),
            source_id="core:datasheet-mustering:warlord-restriction",
            enforcement_surface="roster_bearer_validation",
            support_stage=MUSTERING_SUPPORT_FULL,
            enforcement_id="roster_bearer_validation:append_warlord_violations",
            tests_evidence=(
                "tests/unit/test_phase9c_mustering.py::"
                "test_aeldari_disparate_paths_preserves_path_of_damnation_warlord_prohibition; "
                "tests/unit/test_phase9c_mustering.py::"
                "test_mustering_warlord_forbidden_rule_takes_precedence_over_supreme_commander"
            ),
            notes=(
                "Consumes structured datasheet mustering descriptors and rejects a selected "
                "Warlord when the source ability marks that datasheet as forbidden."
            ),
        ),
    )
    return tuple(sorted(rows, key=lambda row: row.rule_id))


def mustering_support_rows_payload(
    rows: tuple[MusteringSupportRow, ...],
) -> list[MusteringSupportRowPayload]:
    if type(rows) is not tuple:
        raise ValueError("Mustering support rows must be a tuple.")
    for row in rows:
        if type(row) is not MusteringSupportRow:
            raise ValueError("Mustering support payloads require MusteringSupportRow values.")
    return [row.to_payload() for row in rows]


def _ability_support_catalog_package(
    *,
    source_json_dir: Path = DEFAULT_SOURCE_JSON_DIR,
    datasheet_ids: tuple[str, ...] = ABILITY_SUPPORT_DATASHEET_IDS,
    source_index_dir: Path | None = None,
) -> CanonicalCatalogPackage:
    if type(datasheet_ids) is not tuple or not datasheet_ids:
        raise ValueError("Ability support catalog datasheet_ids must be a non-empty tuple.")
    if any(
        type(datasheet_id) is not str or not datasheet_id.strip() for datasheet_id in datasheet_ids
    ):
        raise ValueError("Ability support catalog datasheet_ids must contain non-empty strings.")
    if len(datasheet_ids) != len(set(datasheet_ids)):
        raise ValueError("Ability support catalog datasheet_ids must not contain duplicates.")
    source_json_dir = _resolve_repo_path(source_json_dir)
    overlaid_artifacts = (
        load_ability_support_sources(source_json_dir)
        if source_index_dir is None
        else load_selected_source_rows(
            source_index_dir,
            input_files=ability_support_index_inputs(source_json_dir),
            datasheet_ids=datasheet_ids,
        )
    )
    bridge_artifacts = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=overlaid_artifacts,
        bridge_package_id=_bridge_package_id(),
        datasheet_ids=datasheet_ids,
        height_overrides=(
            AELDARI_ASPECT_WARRIORS_HEIGHT_OVERRIDES
            + AELDARI_AUTARCHS_HEIGHT_OVERRIDES
            + AELDARI_BANSHEES_PHOENIX_LORDS_SPIRITSEER_HEIGHT_OVERRIDES
            + AELDARI_CORSAIR_SKYREAVERS_HEIGHT_OVERRIDES
            + AELDARI_CORSAIR_VOID_UNITS_HEIGHT_OVERRIDES
            + AELDARI_KHARSETH_HEIGHT_OVERRIDES
            + AELDARI_NIGHT_SPINNER_HEIGHT_OVERRIDES
            + AELDARI_RANGERS_HEIGHT_OVERRIDES
            + AELDARI_SOLITAIRE_HEIGHT_OVERRIDES
            + AELDARI_SHROUD_RUNNERS_WRAITHBLADES_HEIGHT_OVERRIDES
            + AELDARI_WAR_WALKERS_WRAITHLORD_HEIGHT_OVERRIDES
            + AELDARI_WAVE_SERPENT_SHINING_SPEARS_ELDRAD_DIRE_AVENGERS_HEIGHT_OVERRIDES
            + AELDARI_YRIEL_VYPERS_STARFANGS_HEIGHT_OVERRIDES
            + CHAOS_DAEMONS_BELAKOR_HEIGHT_OVERRIDES
            + UNDIVIDED_DAEMON_HEIGHT_OVERRIDES
            + CHAOS_DAEMONS_BLOODCRUSHERS_HEIGHT_OVERRIDES
            + CHAOS_DAEMONS_BLOODTHIRSTER_HEIGHT_OVERRIDES
            + CHAOS_DAEMONS_LORD_OF_CHANGE_HEIGHT_OVERRIDES
            + CHAOS_DAEMONS_PLAGUEBEARERS_HEIGHT_OVERRIDES
            + BLOODLETTERS_HEIGHT_OVERRIDES
            + FLESH_HOUNDS_HEIGHT_OVERRIDES
            + CHAOS_DEFILER_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_CHAOS_TERMINATORS_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_DAEMON_PRINCE_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_CHAOS_SPAWN_HEIGHT_OVERRIDES
            + MAULERFIEND_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_FLAWLESS_BLADES_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_FULGRIM_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_SORCERER_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_INFRACTORS_TORMENTORS_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_LORD_EXULTANT_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_LUCIUS_HEIGHT_OVERRIDES
            + EMPERORS_CHILDREN_LORD_KAKOPHONIST_NOISE_MARINES_HEIGHT_OVERRIDES
        ),
    )
    report = build_canonical_catalog_report(
        package_id=_catalog_package_id(),
        catalog_version=_catalog_version(),
        source_artifacts=bridge_artifacts,
    )
    if report.package is None:
        raise ValueError(
            "Ability support catalog could not preserve datasheets with geometry diagnostics."
        )
    return with_current_deep_strike(
        with_current_core_descriptions(with_current_deadly_demise(report.package))
    )


def _ability_support_matrix_rows_from_package(
    package: CanonicalCatalogPackage,
) -> tuple[AbilityCoverageRow, ...]:
    if type(package) is not CanonicalCatalogPackage:
        raise ValueError("Ability support matrix rows require a canonical catalog package.")
    rows = ability_coverage_rows_from_catalog(
        package.army_catalog,
        datasheet_ids=ABILITY_SUPPORT_DATASHEET_IDS,
    )
    rows = _promote_july_runtime_backed_datasheet_abilities(rows)
    rows = _promote_runtime_backed_faction_abilities(rows)
    return (*rows, *_runtime_faction_army_rule_rows())


def _promote_runtime_backed_faction_abilities(
    rows: tuple[AbilityCoverageRow, ...],
) -> tuple[AbilityCoverageRow, ...]:
    def promotion_for_row(
        row: AbilityCoverageRow,
    ) -> tuple[str, tuple[str, ...]] | None:
        if row.source_kind is not CatalogAbilitySourceKind.FACTION:
            return None
        if (
            row.datasheet_id
            in {
                csm_defiler_overlay.CHAOS_SPACE_MARINES_DEFILER_DATASHEET_ID,
                maulerfiend_overlay.CHAOS_SPACE_MARINES_MAULERFIEND_DATASHEET_ID,
            }
            and row.ability_id == chaos_space_marines_army_rule.DARK_PACTS_SOURCE_ABILITY_ID
        ):
            return "faction.army_rule.dark_pacts", _chaos_space_marines_runtime_consumer_ids()
        if (
            row.datasheet_id == "000004209"
            and row.ability_id == death_guard_army_rule.NURGLES_GIFT_SOURCE_ABILITY_ID
        ):
            return "faction.army_rule.nurgles_gift", _death_guard_runtime_consumer_ids()
        if (
            row.datasheet_id
            in {
                "000004207",
                maulerfiend_overlay.WORLD_EATERS_MAULERFIEND_DATASHEET_ID,
            }
            and row.ability_id == world_eaters_army_rule.BLESSINGS_OF_KHORNE_SOURCE_ABILITY_ID
        ):
            return "faction.army_rule.blessings_of_khorne", _world_eaters_runtime_consumer_ids()
        return None

    promoted: list[AbilityCoverageRow] = []
    for row in rows:
        promotion = promotion_for_row(row)
        if promotion is None:
            promoted.append(row)
            continue
        semantic_category, runtime_consumer_ids = promotion
        promoted.append(
            replace(
                row,
                support_stage=AbilityCoverageSupportStage.ENGINE_CONSUMED,
                semantic_categories=(semantic_category,),
                runtime_consumer_ids=runtime_consumer_ids,
            )
        )
    return tuple(promoted)


def _promote_july_runtime_backed_datasheet_abilities(
    rows: tuple[AbilityCoverageRow, ...],
) -> tuple[AbilityCoverageRow, ...]:
    thousand_sons_artifact = july_faction_packs_2026_07.thousand_sons_defiler()
    chaos_space_marines_artifact = july_faction_packs_2026_07.chaos_space_marines_defiler()
    promoted: list[AbilityCoverageRow] = []
    replacements = {"chaos_space_marines": 0, "thousand_sons": 0}
    for row in rows:
        if (
            row.datasheet_id == chaos_space_marines_artifact.datasheet_id
            and row.ability_id == chaos_space_marines_artifact.source_ability_id
        ):
            promoted.append(
                replace(
                    row,
                    catalog_support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
                    support_stage=AbilityCoverageSupportStage.ENGINE_CONSUMED,
                    semantic_categories=("datasheet.dark_pact.wound_roll_reroll",),
                    runtime_consumer_ids=tuple(chaos_space_marines_artifact.runtime_consumer_ids),
                    diagnostic_reasons=(),
                )
            )
            replacements["chaos_space_marines"] += 1
            continue
        if (
            row.datasheet_id == thousand_sons_artifact.datasheet_id
            and row.ability_id == thousand_sons_artifact.source_ability_id
        ):
            promoted.append(
                replace(
                    row,
                    catalog_support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
                    support_stage=AbilityCoverageSupportStage.ENGINE_CONSUMED,
                    semantic_categories=(
                        "datasheet.counteroffensive.phase_use_exception",
                        "datasheet.counteroffensive.cost_modifier",
                    ),
                    runtime_consumer_ids=tuple(thousand_sons_artifact.runtime_consumer_ids),
                    diagnostic_reasons=(),
                )
            )
            replacements["thousand_sons"] += 1
            continue
        promoted.append(row)
    if replacements != {"chaos_space_marines": 1, "thousand_sons": 1}:
        raise ValueError(
            "July Defiler ability coverage must replace each runtime-backed source row once."
        )
    return tuple(promoted)


def _datasheet_support_rows_from_package(
    *,
    package: CanonicalCatalogPackage,
    ability_rows: tuple[AbilityCoverageRow, ...],
) -> tuple[DatasheetSupportRow, ...]:
    if type(package) is not CanonicalCatalogPackage:
        raise ValueError("Datasheet support rows require a canonical catalog package.")
    if type(ability_rows) is not tuple:
        raise ValueError("Datasheet support rows require ability rows.")
    for row in ability_rows:
        if type(row) is not AbilityCoverageRow:
            raise ValueError("Datasheet support rows require AbilityCoverageRow values.")
    rows_by_datasheet = _ability_coverage_rows_by_datasheet_id(ability_rows)
    geometry_by_profile_id = _geometry_by_profile_id(package.model_geometries)
    faction_doc_ids_by_name = _faction_doc_ids_by_name()
    support_rows: list[DatasheetSupportRow] = []
    for datasheet in package.army_catalog.datasheets:
        faction_id = _faction_doc_id_for_datasheet(
            catalog=package.army_catalog,
            datasheet_id=datasheet.datasheet_id,
            faction_keywords=datasheet.keywords.faction_keywords,
            faction_doc_ids_by_name=faction_doc_ids_by_name,
        )
        datasheet_rows = rows_by_datasheet.get(datasheet.datasheet_id, ())
        catalog = _catalog_status(datasheet=datasheet)
        geometry = _model_geometry_status(
            datasheet=datasheet,
            geometry_by_profile_id=geometry_by_profile_id,
        )
        wargear = _wargear_status(
            catalog=package.army_catalog,
            datasheet_id=datasheet.datasheet_id,
            default_or_allowed_wargear_ids=_datasheet_default_or_allowed_wargear_ids(datasheet),
            ability_rows=datasheet_rows,
        )
        weapon_keywords = _weapon_keyword_status(
            catalog=package.army_catalog,
            wargear_ids=_datasheet_default_or_allowed_wargear_ids(datasheet),
        )
        datasheet_abilities = _datasheet_ability_status(datasheet_rows)
        faction_interactions = _faction_interaction_status(
            faction_id=faction_id,
            ability_rows=datasheet_rows,
            detachment_support_rows=_detachment_rule_support_rows_for_faction(faction_id),
        )
        overall = _overall_datasheet_status(
            catalog=catalog.status,
            model_geometry=geometry.status,
            wargear=wargear.status,
            weapon_keywords=weapon_keywords.status,
            datasheet_abilities=datasheet_abilities.status,
            faction_interactions=faction_interactions.status,
            ability_rows=datasheet_rows,
        )
        notes = _datasheet_support_notes(
            overall=overall,
            catalog=catalog,
            model_geometry=geometry,
            wargear=wargear,
            weapon_keywords=weapon_keywords,
            datasheet_abilities=datasheet_abilities,
            faction_interactions=faction_interactions,
        )
        detachment_rows = _faction_interaction_detachment_rows(faction_id)
        detachment_ids = tuple(row.detachment_id for row in detachment_rows)
        supported_detachment_ids = tuple(
            row.detachment_id for row in detachment_rows if _detachment_rule_is_supported(row)
        )
        support_rows.append(
            DatasheetSupportRow(
                faction_id=faction_id,
                datasheet_id=datasheet.datasheet_id,
                datasheet_name=datasheet.name,
                overall=overall,
                catalog_status=catalog.status,
                model_geometry_status=geometry.status,
                wargear_status=wargear.status,
                weapon_keyword_status=weapon_keywords.status,
                datasheet_ability_status=datasheet_abilities.status,
                faction_interaction_status=faction_interactions.status,
                tests_evidence=_datasheet_tests_evidence(datasheet_rows),
                notes=notes,
                ability_coverage_row_ids=tuple(row.coverage_row_id for row in datasheet_rows),
                detachment_ids=detachment_ids,
                supported_detachment_ids=supported_detachment_ids,
            )
        )
    return tuple(
        sorted(
            support_rows,
            key=lambda row: (row.faction_id, row.datasheet_name.lower(), row.datasheet_id),
        )
    )


def _ability_coverage_rows_by_datasheet_id(
    rows: tuple[AbilityCoverageRow, ...],
) -> dict[str, tuple[AbilityCoverageRow, ...]]:
    grouped: dict[str, list[AbilityCoverageRow]] = {}
    for row in rows:
        if type(row) is not AbilityCoverageRow:
            raise ValueError("Ability coverage grouping requires AbilityCoverageRow values.")
        grouped.setdefault(row.datasheet_id, []).append(row)
    return {
        datasheet_id: tuple(sorted(group_rows, key=_ability_coverage_detail_sort_key))
        for datasheet_id, group_rows in grouped.items()
    }


def _ability_coverage_detail_sort_key(
    row: AbilityCoverageRow,
) -> tuple[str, str, str, str]:
    return (
        row.source_kind.value,
        row.ability_name.lower(),
        row.ability_id,
        row.source_wargear_id or "",
    )


def _geometry_by_profile_id(
    records: tuple[ModelGeometryCatalogRecord, ...],
) -> dict[str, ModelGeometryCatalogRecord]:
    if type(records) is not tuple:
        raise ValueError("Datasheet support geometry records must be a tuple.")
    by_profile_id: dict[str, ModelGeometryCatalogRecord] = {}
    for record in records:
        if type(record) is not ModelGeometryCatalogRecord:
            raise ValueError("Datasheet support geometry records must contain catalog records.")
        if record.model_profile_id in by_profile_id:
            raise ValueError("Datasheet support geometry records must not duplicate profiles.")
        by_profile_id[record.model_profile_id] = record
    return by_profile_id


def _faction_doc_ids_by_name() -> dict[str, str]:
    return {row.name: row.faction_id for row in faction_detachments_2026_27.faction_rows()}


def _faction_doc_id_for_datasheet(
    *,
    catalog: ArmyCatalog,
    datasheet_id: str,
    faction_keywords: tuple[str, ...],
    faction_doc_ids_by_name: Mapping[str, str],
) -> str:
    if type(catalog) is not ArmyCatalog:
        raise ValueError("Datasheet support faction matching requires an ArmyCatalog.")
    if not faction_keywords:
        raise ValueError("Datasheet support faction matching requires faction keywords.")
    datasheet = catalog.datasheet_by_id(datasheet_id)
    if datasheet.keywords.faction_keywords != faction_keywords:
        raise ValueError("Datasheet support faction keyword input drifted from the catalog.")
    matches = tuple(
        faction
        for faction in catalog.factions
        if datasheet_has_catalog_faction_ownership(datasheet=datasheet, faction=faction)
    )
    if len(matches) != 1:
        raise ValueError(
            f"Datasheet support requires exactly one catalog faction for {datasheet_id}."
        )
    faction_id = faction_doc_ids_by_name.get(matches[0].name)
    if faction_id is None:
        raise ValueError("Datasheet support catalog faction has no generated faction document.")
    return faction_id


def _catalog_status(*, datasheet: object) -> _ComponentEvidence:
    from warhammer40k_core.core.datasheet import DatasheetDefinition

    if type(datasheet) is not DatasheetDefinition:
        raise ValueError("Datasheet support catalog status requires a DatasheetDefinition.")
    missing: list[str] = []
    if not datasheet.source_ids:
        missing.append("datasheet source IDs")
    if not datasheet.model_profiles:
        missing.append("model profiles")
    if not datasheet.composition:
        missing.append("unit composition")
    if not datasheet.keywords.keywords:
        missing.append("keywords")
    if not datasheet.keywords.faction_keywords:
        missing.append("faction keywords")
    if not datasheet.wargear_options:
        missing.append("wargear options")
    if missing:
        return _component(DATASHEET_SUPPORT_BLOCKED, _missing_note("Missing catalog data", missing))
    return _component(DATASHEET_SUPPORT_FULL)


def _model_geometry_status(
    *,
    datasheet: object,
    geometry_by_profile_id: Mapping[str, ModelGeometryCatalogRecord],
) -> _ComponentEvidence:
    from warhammer40k_core.core.datasheet import DatasheetDefinition

    if type(datasheet) is not DatasheetDefinition:
        raise ValueError("Datasheet support geometry status requires a DatasheetDefinition.")
    missing_geometry: list[str] = []
    incomplete_geometry: list[str] = []
    for profile in datasheet.model_profiles:
        geometry_record = geometry_by_profile_id.get(profile.model_profile_id)
        if geometry_record is None:
            missing_geometry.append(profile.model_profile_id)
            continue
        if geometry_record.height.height_inches <= 0.0:
            incomplete_geometry.append(f"{profile.model_profile_id}: missing height")
        if not _geometry_record_has_accepted_evidence(geometry_record):
            incomplete_geometry.append(f"{profile.model_profile_id}: unaccepted evidence")
    if missing_geometry:
        return _component(
            DATASHEET_SUPPORT_BLOCKED,
            _missing_note("Missing model geometry", missing_geometry),
        )
    if incomplete_geometry:
        return _component(
            DATASHEET_SUPPORT_PARTIAL,
            _missing_note("Incomplete model geometry evidence", incomplete_geometry),
        )
    return _component(DATASHEET_SUPPORT_FULL)


def _geometry_record_has_accepted_evidence(record: ModelGeometryCatalogRecord) -> bool:
    evidence_by_id = {evidence.evidence_id: evidence for evidence in record.evidence}
    linked_evidence_ids = {record.height.evidence_id, record.footprint.evidence_id}
    if record.support_base is not None:
        linked_evidence_ids.add(record.support_base.evidence_id)
    if record.z_offset is not None:
        linked_evidence_ids.add(record.z_offset.evidence_id)
    for evidence_id in linked_evidence_ids:
        evidence = evidence_by_id.get(evidence_id)
        if evidence is None:
            return False
        if evidence.reviewer_status is not GeometryReviewStatus.ACCEPTED:
            return False
        if evidence.measurement_kind not in {
            GeometryMeasurementKind.FOOTPRINT,
            GeometryMeasurementKind.SUPPORT_BASE,
            GeometryMeasurementKind.Z_OFFSET,
            GeometryMeasurementKind.HEIGHT,
        }:
            return False
    return True


def _datasheet_default_or_allowed_wargear_ids(datasheet: object) -> tuple[str, ...]:
    from warhammer40k_core.core.datasheet import DatasheetDefinition

    if type(datasheet) is not DatasheetDefinition:
        raise ValueError("Datasheet support wargear IDs require a DatasheetDefinition.")
    return tuple(
        sorted(
            {
                wargear_id
                for option in datasheet.wargear_options
                for wargear_id in (*option.default_wargear_ids, *option.allowed_wargear_ids)
            }
        )
    )


def _wargear_status(
    *,
    catalog: ArmyCatalog,
    datasheet_id: str,
    default_or_allowed_wargear_ids: tuple[str, ...],
    ability_rows: tuple[AbilityCoverageRow, ...],
) -> _ComponentEvidence:
    wargear_by_id = {item.wargear_id: item for item in catalog.wargear}
    ability_wargear_ids = {
        row.source_wargear_id for row in ability_rows if row.source_wargear_id is not None
    }
    required_wargear_ids = tuple(sorted({*default_or_allowed_wargear_ids, *ability_wargear_ids}))
    if not required_wargear_ids:
        return _component(
            DATASHEET_SUPPORT_BLOCKED,
            f"Missing required wargear links for `{datasheet_id}`.",
        )
    missing = tuple(
        wargear_id for wargear_id in required_wargear_ids if wargear_id not in wargear_by_id
    )
    if missing:
        return _component(DATASHEET_SUPPORT_BLOCKED, _missing_note("Missing wargear", missing))
    incomplete_profiles = tuple(
        profile.profile_id
        for wargear_id in required_wargear_ids
        for profile in wargear_by_id[wargear_id].weapon_profiles
        if not profile.source_ids
    )
    if incomplete_profiles:
        return _component(
            DATASHEET_SUPPORT_PARTIAL,
            _missing_note("Incomplete weapon profile source evidence", incomplete_profiles),
        )
    return _component(DATASHEET_SUPPORT_FULL)


def _weapon_keyword_status(
    *,
    catalog: ArmyCatalog,
    wargear_ids: tuple[str, ...],
) -> _ComponentEvidence:
    wargear_by_id = {item.wargear_id: item for item in catalog.wargear}
    weapon_keywords: set[WeaponKeyword] = set()
    weapon_ability_kinds: set[AbilityKind] = set()
    unsupported: list[str] = []
    for wargear_id in wargear_ids:
        wargear = wargear_by_id[wargear_id]
        for profile in wargear.weapon_profiles:
            weapon_keywords.update(profile.keywords)
            weapon_ability_kinds.update(ability.ability_kind for ability in profile.abilities)
            unsupported.extend(
                keyword.value
                for keyword in profile.keywords
                if keyword not in _SUPPORTED_WEAPON_KEYWORDS
            )
            unsupported.extend(
                ability.ability_kind.value
                for ability in profile.abilities
                if ability.ability_kind not in _SUPPORTED_WEAPON_ABILITY_KINDS
            )
    if unsupported:
        return _component(
            DATASHEET_SUPPORT_PARTIAL,
            _missing_note("Unsupported weapon keyword abilities", tuple(sorted(unsupported))),
        )
    if not weapon_keywords and not weapon_ability_kinds:
        return _component(DATASHEET_SUPPORT_NONE)
    labels = tuple(
        sorted(
            {
                *(keyword.value for keyword in weapon_keywords),
                *(ability_kind.value for ability_kind in weapon_ability_kinds),
            }
        )
    )
    return _component(DATASHEET_SUPPORT_FULL, "Supported weapon keywords: " + ", ".join(labels))


def _datasheet_ability_status(
    ability_rows: tuple[AbilityCoverageRow, ...],
) -> _ComponentEvidence:
    if not ability_rows:
        return _component(DATASHEET_SUPPORT_NONE)
    blocking_notes: list[str] = []
    playable_notes: list[str] = []
    partial_notes: list[str] = []
    for row in ability_rows:
        ability_label = f"`{row.ability_id}` {row.ability_name}"
        if row.diagnostic_reasons:
            blocking_notes.append(
                f"{ability_label}: diagnostics {_inline_code_list(row.diagnostic_reasons)}"
            )
        if row.support_stage in _DATASHEET_ABILITY_BLOCKING_STAGES:
            blocking_notes.append(f"{ability_label}: `{row.support_stage.value}`")
        elif row.support_stage in _DATASHEET_ABILITY_PLAYABLE_STAGES:
            playable_notes.append(f"{ability_label}: `{row.support_stage.value}`")
        elif row.support_stage in _DATASHEET_ABILITY_PARTIAL_STAGES:
            partial_notes.append(f"{ability_label}: `{row.support_stage.value}`")
        elif row.support_stage in _DATASHEET_ABILITY_FULL_STAGES:
            if (
                row.support_stage is AbilityCoverageSupportStage.ENGINE_CONSUMED
                and not row.runtime_consumer_ids
            ):
                blocking_notes.append(f"{ability_label}: missing runtime consumer")
        else:
            partial_notes.append(f"{ability_label}: `{row.support_stage.value}`")
    if blocking_notes:
        return _component(DATASHEET_SUPPORT_BLOCKED, *tuple(blocking_notes))
    if partial_notes:
        return _component(DATASHEET_SUPPORT_PARTIAL, *tuple(partial_notes))
    if playable_notes:
        return _component(DATASHEET_SUPPORT_PLAYABLE, *tuple(playable_notes))
    return _component(DATASHEET_SUPPORT_FULL)


def _faction_interaction_status(
    *,
    faction_id: str,
    ability_rows: tuple[AbilityCoverageRow, ...],
    detachment_support_rows: tuple[DetachmentRuleSupportRow, ...],
) -> _ComponentEvidence:
    faction_rows = tuple(
        row for row in ability_rows if row.source_kind is CatalogAbilitySourceKind.FACTION
    )
    if not faction_rows and not detachment_support_rows:
        return _component(DATASHEET_SUPPORT_NONE)
    implemented_detachments = tuple(
        row for row in detachment_support_rows if _detachment_rule_is_supported(row)
    )
    detachment_note = (
        "implemented detachment rules "
        f"{len(implemented_detachments)}/{len(detachment_support_rows)}"
        if detachment_support_rows
        else "no generated detachment support rows"
    )
    if not faction_rows:
        return _component(
            DATASHEET_SUPPORT_PARTIAL,
            f"No source-backed faction ability row; {detachment_note}.",
        )
    faction_rows_supported = all(
        row.support_stage in _DATASHEET_ABILITY_FULL_STAGES and not row.diagnostic_reasons
        for row in faction_rows
    )
    if not faction_rows_supported:
        return _component(
            DATASHEET_SUPPORT_PARTIAL,
            f"Faction ability row is not fully consumed; {detachment_note}.",
        )
    if detachment_support_rows and len(implemented_detachments) != len(detachment_support_rows):
        implemented_ids = tuple(row.detachment_id for row in implemented_detachments)
        return _component(
            DATASHEET_SUPPORT_PARTIAL,
            (
                f"Faction army rule consumed; {detachment_note}. Implemented detachment IDs: "
                f"{_inline_code_list(implemented_ids)}."
            ),
        )
    return _component(DATASHEET_SUPPORT_FULL, f"Faction army rule consumed; {detachment_note}.")


def _faction_interaction_detachment_rows(
    faction_id: str,
) -> tuple[DetachmentRuleSupportRow, ...]:
    return _detachment_rule_support_rows_for_faction(faction_id)


def _overall_datasheet_status(
    *,
    catalog: str,
    model_geometry: str,
    wargear: str,
    weapon_keywords: str,
    datasheet_abilities: str,
    faction_interactions: str,
    ability_rows: tuple[AbilityCoverageRow, ...],
) -> str:
    evidence_statuses = (
        catalog,
        model_geometry,
        wargear,
        weapon_keywords,
        datasheet_abilities,
    )
    if DATASHEET_SUPPORT_UNKNOWN in evidence_statuses:
        return DATASHEET_SUPPORT_UNKNOWN
    if DATASHEET_SUPPORT_BLOCKED in evidence_statuses:
        return DATASHEET_SUPPORT_BLOCKED
    if not ability_rows and weapon_keywords == DATASHEET_SUPPORT_NONE:
        return DATASHEET_SUPPORT_CATALOG_ONLY
    if DATASHEET_SUPPORT_PARTIAL in evidence_statuses:
        return DATASHEET_SUPPORT_PARTIAL
    if DATASHEET_SUPPORT_PLAYABLE in evidence_statuses:
        return DATASHEET_SUPPORT_PLAYABLE
    if faction_interactions == DATASHEET_SUPPORT_PARTIAL:
        return DATASHEET_SUPPORT_PLAYABLE
    return DATASHEET_SUPPORT_FULL


def _datasheet_support_notes(
    *,
    overall: str,
    catalog: _ComponentEvidence,
    model_geometry: _ComponentEvidence,
    wargear: _ComponentEvidence,
    weapon_keywords: _ComponentEvidence,
    datasheet_abilities: _ComponentEvidence,
    faction_interactions: _ComponentEvidence,
) -> str:
    notes = tuple(
        note
        for component in (
            catalog,
            model_geometry,
            wargear,
            weapon_keywords,
            datasheet_abilities,
            faction_interactions,
        )
        if component.status
        in {DATASHEET_SUPPORT_BLOCKED, DATASHEET_SUPPORT_PARTIAL, DATASHEET_SUPPORT_PLAYABLE}
        for note in component.notes
    )
    if notes:
        return " ".join(notes)
    if overall == DATASHEET_SUPPORT_FULL:
        return "No known blockers."
    if overall == DATASHEET_SUPPORT_PLAYABLE:
        return "No known blockers; some faction or detachment interaction proof is partial."
    if overall == DATASHEET_SUPPORT_CATALOG_ONLY:
        return "Catalog row is present, but semantic runtime support is not proven."
    return "No known blockers."


def _datasheet_tests_evidence(ability_rows: tuple[AbilityCoverageRow, ...]) -> str:
    runtime_consumer_ids = tuple(
        sorted(
            {
                runtime_consumer_id
                for row in ability_rows
                for runtime_consumer_id in row.runtime_consumer_ids
            }
        )
    )
    if runtime_consumer_ids:
        notes = ["coverage artifact only"]
        if "catalog-ir:fight-end-triggered-movement" in runtime_consumer_ids:
            notes.append(
                "host limitation: Fight-end triggered movement is exposed only for "
                "non-attached physical rules units until grouped triggered movement is supported"
            )
        return f"Runtime consumers: {_inline_code_list(runtime_consumer_ids)}; {'; '.join(notes)}"
    return "coverage artifact only"


def _component(status: str, *notes: str) -> _ComponentEvidence:
    if status not in DATASHEET_SUPPORT_COMPONENT_VALUES:
        raise ValueError(f"Unsupported datasheet support status: {status}.")
    return _ComponentEvidence(status=status, notes=tuple(note for note in notes if note))


def _validate_mustering_text(field_name: str, value: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    return value


def _validate_mustering_text_tuple(field_name: str, values: tuple[str, ...]) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise ValueError(f"{field_name} must be a tuple.")
    return tuple(_validate_mustering_text(field_name, value) for value in values)


def _validate_mustering_support_stage(value: str) -> str:
    if type(value) is not str or value not in MUSTERING_SUPPORT_STAGE_VALUES:
        raise ValueError("MusteringSupportRow support_stage is not supported.")
    return value


def _missing_note(prefix: str, values: Iterable[str]) -> str:
    return f"{prefix}: {_inline_code_list(tuple(values))}."


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate the CORE V2 ability support matrix artifacts."
    )
    parser.add_argument("--source-json-dir", type=Path, default=DEFAULT_SOURCE_JSON_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--docs-path", type=Path, default=DEFAULT_DOCS_PATH)
    parser.add_argument("--faction-docs-dir", type=Path, default=DEFAULT_FACTION_DOCS_DIR)
    return parser.parse_args()


def _resolve_repo_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return Path(__file__).resolve().parents[1] / path


def leader_attachment_consumer_evidence_datasheet_ids(
    *,
    source_json_dir: Path = DEFAULT_SOURCE_JSON_DIR,
) -> frozenset[str]:
    artifacts = _load_source_artifacts(_resolve_repo_path(source_json_dir))
    artifacts_by_table = {artifact.source_table: artifact for artifact in artifacts}
    datasheet_artifact = artifacts_by_table.get("Datasheets")
    leader_artifact = artifacts_by_table.get("Datasheets_leader")
    if datasheet_artifact is None or leader_artifact is None:
        raise ValueError("Leader attachment evidence requires datasheet and leader artifacts.")
    datasheet_ids = {row.source_row_id for row in datasheet_artifact.rows}
    leader_datasheet_ids: set[str] = set()
    seen_source_row_ids: set[str] = set()
    for row in leader_artifact.rows:
        if row.source_row_id in seen_source_row_ids:
            raise ValueError("Leader attachment evidence source row IDs must be unique.")
        seen_source_row_ids.add(row.source_row_id)
        fields = row.runtime_fields_payload()
        leader_id = fields.get("leader_id")
        bodyguard_id = fields.get("attached_id")
        if leader_id is None or bodyguard_id is None:
            raise ValueError("Leader attachment evidence rows require both endpoint IDs.")
        if leader_id not in datasheet_ids or bodyguard_id not in datasheet_ids:
            raise ValueError("Leader attachment evidence row references an unknown datasheet.")
        leader_datasheet_ids.add(leader_id)
    if not leader_datasheet_ids:
        raise ValueError("Leader attachment evidence requires at least one source row.")
    return frozenset(leader_datasheet_ids)


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _runtime_semantic_status_counts(
    statuses: tuple[RuntimeContentSemanticStatus, ...],
) -> RuntimeContentSemanticStatusCountsPayload:
    return {
        "placeholder": sum(
            1 for status in statuses if status is RuntimeContentSemanticStatus.PLACEHOLDER
        ),
        "partial": sum(1 for status in statuses if status is RuntimeContentSemanticStatus.PARTIAL),
        "implemented": sum(
            1 for status in statuses if status is RuntimeContentSemanticStatus.IMPLEMENTED
        ),
    }


def _required_module_path(module_path: str | None) -> str:
    if module_path is None:
        raise ValueError("Runtime content semantic coverage row lacks module path.")
    return module_path


def _runtime_faction_army_rule_rows() -> tuple[AbilityCoverageRow, ...]:
    return (
        _implemented_faction_army_rule_row(
            faction_id=adepta_sororitas_army_rule.ADEPTA_SORORITAS_FACTION_ID,
            ability_id=adepta_sororitas_army_rule.HOOK_ID,
            ability_name=adepta_sororitas_army_rule.ACTS_OF_FAITH_ABILITY_NAME,
            semantic_category="faction.army_rule.acts_of_faith",
            runtime_consumer_ids=_adepta_sororitas_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=ADEPTUS_CUSTODES_FACTION_ID,
            ability_id=adeptus_custodes_army_rule.HOOK_ID,
            ability_name="Martial Ka'tah",
            semantic_category="faction.army_rule.martial_katah",
            runtime_consumer_ids=_adeptus_custodes_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=adeptus_mechanicus_army_rule.ADEPTUS_MECHANICUS_FACTION_ID,
            ability_id=adeptus_mechanicus_army_rule.HOOK_ID,
            ability_name="Doctrina Imperatives",
            semantic_category="faction.army_rule.doctrina_imperatives",
            runtime_consumer_ids=_adeptus_mechanicus_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=CHAOS_SPACE_MARINES_FACTION_ID,
            ability_id=chaos_space_marines_army_rule.HOOK_ID,
            ability_name="Dark Pacts",
            semantic_category="faction.army_rule.dark_pacts",
            runtime_consumer_ids=_chaos_space_marines_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=death_guard_army_rule.DEATH_GUARD_FACTION_ID,
            ability_id=death_guard_army_rule.HOOK_ID,
            ability_name="Nurgle's Gift",
            semantic_category="faction.army_rule.nurgles_gift",
            runtime_consumer_ids=_death_guard_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=world_eaters_army_rule.WORLD_EATERS_FACTION_ID,
            ability_id=world_eaters_army_rule.HOOK_ID,
            ability_name="Blessings of Khorne",
            semantic_category="faction.army_rule.blessings_of_khorne",
            runtime_consumer_ids=_world_eaters_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=orks_army_rule.ORKS_FACTION_ID,
            ability_id=orks_army_rule.HOOK_ID,
            ability_name="Waaagh!",
            semantic_category="faction.army_rule.waaagh",
            runtime_consumer_ids=_orks_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=black_templars_army_rule.BLACK_TEMPLARS_FACTION_ID,
            ability_id=black_templars_army_rule.HOOK_ID,
            ability_name="Templar Vows",
            semantic_category="faction.army_rule.templar_vows",
            runtime_consumer_ids=_black_templars_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=chaos_knights_army_rule.CHAOS_KNIGHTS_FACTION_ID,
            ability_id=chaos_knights_army_rule.HOOK_ID,
            ability_name="Harbingers of Dread",
            semantic_category="faction.army_rule.harbingers_of_dread",
            runtime_consumer_ids=_chaos_knights_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=imperial_knights_army_rule.IMPERIAL_KNIGHTS_FACTION_ID,
            ability_id=imperial_knights_army_rule.HOOK_ID,
            ability_name="Code Chivalric",
            semantic_category="faction.army_rule.code_chivalric",
            runtime_consumer_ids=_imperial_knights_code_chivalric_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=imperial_knights_army_rule.IMPERIAL_KNIGHTS_FACTION_ID,
            ability_id=imperial_knights_army_rule.BONDSMAN_HOOK_ID,
            ability_name="Bondsman",
            semantic_category="faction.army_rule.bondsman",
            runtime_consumer_ids=_imperial_knights_bondsman_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=astra_militarum_army_rule.ASTRA_MILITARUM_FACTION_ID,
            ability_id=astra_militarum_army_rule.HOOK_ID,
            ability_name="Voice of Command",
            semantic_category="faction.army_rule.voice_of_command",
            runtime_consumer_ids=_astra_militarum_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=emperors_children_army_rule.EMPERORS_CHILDREN_FACTION_ID,
            ability_id=emperors_children_army_rule.HOOK_ID,
            ability_name="Thrill Seekers",
            semantic_category="faction.army_rule.thrill_seekers",
            runtime_consumer_ids=_emperors_children_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=space_marines_army_rule.SPACE_MARINES_FACTION_ID,
            ability_id=space_marines_army_rule.HOOK_ID,
            ability_name="Oath of Moment",
            semantic_category="faction.army_rule.oath_of_moment",
            runtime_consumer_ids=_space_marines_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=tau_empire_army_rule.TAU_EMPIRE_FACTION_ID,
            ability_id=tau_empire_army_rule.HOOK_ID,
            ability_name="For the Greater Good",
            semantic_category="faction.army_rule.for_the_greater_good",
            runtime_consumer_ids=_tau_empire_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=thousand_sons_army_rule.THOUSAND_SONS_FACTION_ID,
            ability_id=thousand_sons_army_rule.HOOK_ID,
            ability_name="Cabal of Sorcerers",
            semantic_category="faction.army_rule.cabal_of_sorcerers",
            runtime_consumer_ids=_thousand_sons_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id=genestealer_cults_cult_ambush.GENESTEALER_CULTS_FACTION_ID,
            ability_id=genestealer_cults_cult_ambush.SOURCE_RULE_ID,
            ability_name="Cult Ambush",
            semantic_category="faction.army_rule.cult_ambush",
            runtime_consumer_ids=(
                genestealer_cults_cult_ambush.SOURCE_RULE_ID,
                genestealer_cults_cult_ambush.BATTLE_FORMATION_HOOK_ID,
                genestealer_cults_cult_ambush.UNIT_DESTROYED_HOOK_ID,
                genestealer_cults_cult_ambush.TURN_END_HOOK_ID,
            ),
        ),
        _implemented_faction_army_rule_row(
            faction_id=tyranids_army_rule.TYRANIDS_FACTION_ID,
            ability_id=tyranids_army_rule.HOOK_ID,
            ability_name="Shadow in the Warp / Synapse",
            semantic_category="faction.army_rule.shadow_in_the_warp_synapse",
            runtime_consumer_ids=_tyranids_runtime_consumer_ids(),
        ),
        _implemented_faction_army_rule_row(
            faction_id="drukhari",
            ability_id=drukhari_army_rule.HOOK_ID,
            ability_name="Power from Pain",
            semantic_category="faction.army_rule.power_from_pain",
            runtime_consumer_ids=(
                drukhari_army_rule.CONTRIBUTION_ID,
                drukhari_army_rule.HOOK_ID,
            ),
        ),
        _implemented_faction_army_rule_row(
            faction_id="drukhari",
            ability_id="phase17g:drukhari:corsairs-and-travelling-players",
            ability_name="Corsairs and Travelling Players",
            semantic_category="faction.army_rule.corsairs_and_travelling_players",
            runtime_consumer_ids=("army-mustering:drukhari-corsairs-and-travelling-players",),
        ),
        _implemented_faction_army_rule_row(
            faction_id=leagues_of_votann_army_rule.LEAGUES_OF_VOTANN_FACTION_ID,
            ability_id=leagues_of_votann_army_rule.HOOK_ID,
            ability_name="Prioritised Efficiency",
            semantic_category="faction.army_rule.prioritised_efficiency",
            runtime_consumer_ids=_leagues_of_votann_runtime_consumer_ids(),
        ),
    )


def _implemented_faction_army_rule_row(
    *,
    faction_id: str,
    ability_id: str,
    ability_name: str,
    semantic_category: str,
    runtime_consumer_ids: tuple[str, ...],
) -> AbilityCoverageRow:
    faction_row = _source_faction_row(faction_id)
    return AbilityCoverageRow(
        catalog_id="runtime-content-warhammer-40000-11th",
        datasheet_id=faction_row.faction_id,
        datasheet_name=faction_row.name,
        ability_id=ability_id,
        ability_name=ability_name,
        source_kind=CatalogAbilitySourceKind.FACTION,
        source_wargear_id=None,
        catalog_support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
        support_stage=AbilityCoverageSupportStage.ENGINE_CONSUMED,
        semantic_categories=(semantic_category,),
        runtime_consumer_ids=runtime_consumer_ids,
    )


def _source_faction_row(faction_id: str) -> faction_detachments_2026_27.SourceFactionRow:
    for row in faction_detachments_2026_27.faction_rows():
        if row.faction_id == faction_id:
            return row
    raise ValueError("Ability support matrix runtime row references unknown faction.")


def _adepta_sororitas_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = adepta_sororitas_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.battle_round_start_hook_bindings),
                *(binding.handler_id for binding in contribution.event_handler_bindings),
                *(binding.hook_id for binding in contribution.unit_destroyed_hook_bindings),
            }
        )
    )


def _adeptus_custodes_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = adeptus_custodes_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(
                    binding.hook_id
                    for binding in contribution.fight_unit_selected_grant_hook_bindings
                ),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
            }
        )
    )


def _adeptus_mechanicus_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = adeptus_mechanicus_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.battle_round_start_hook_bindings),
                *(binding.modifier_id for binding in contribution.hit_roll_modifier_bindings),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
            }
        )
    )


def _chaos_space_marines_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = chaos_space_marines_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(
                    binding.hook_id
                    for binding in contribution.shooting_unit_selected_grant_hook_bindings
                ),
                *(
                    binding.hook_id
                    for binding in contribution.fight_unit_selected_grant_hook_bindings
                ),
                *(
                    binding.hook_id
                    for binding in contribution.attack_sequence_completed_hook_bindings
                ),
                *(
                    binding.hook_id
                    for binding in contribution.mortal_wound_feel_no_pain_hook_bindings
                ),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
            }
        )
    )


def _death_guard_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = death_guard_army_rule.runtime_contribution()
    unit_characteristic_modifier_ids = tuple(
        binding.modifier_id for binding in contribution.unit_characteristic_modifier_bindings
    )
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.battle_formation_hook_bindings),
                *unit_characteristic_modifier_ids,
                *(binding.modifier_id for binding in contribution.hit_roll_modifier_bindings),
                *(binding.modifier_id for binding in contribution.save_option_modifier_bindings),
                *(
                    binding.modifier_id
                    for binding in contribution.movement_budget_modifier_bindings
                ),
                *(
                    binding.modifier_id
                    for binding in contribution.objective_control_modifier_bindings
                ),
            }
        )
    )


def _world_eaters_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = world_eaters_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                world_eaters_army_rule.TOTAL_CARNAGE_HOOK_ID,
                *(binding.hook_id for binding in contribution.battle_round_start_hook_bindings),
                *(binding.modifier_id for binding in contribution.charge_roll_modifier_bindings),
                *(
                    binding.hook_id
                    for binding in contribution.fight_activation_ability_hook_bindings
                ),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
            }
        )
    )


def _orks_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = orks_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.command_phase_start_hook_bindings),
                *(binding.hook_id for binding in contribution.advance_eligibility_hook_bindings),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
                *(binding.modifier_id for binding in contribution.save_option_modifier_bindings),
            }
        )
    )


def _black_templars_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = black_templars_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.battle_round_start_hook_bindings),
                *(binding.hook_id for binding in contribution.charge_declaration_hook_bindings),
                *(
                    binding.hook_id
                    for binding in contribution.charge_target_restriction_hook_bindings
                ),
                *(binding.hook_id for binding in contribution.fall_back_hook_bindings),
                *(
                    binding.hook_id
                    for binding in contribution.phase_end_objective_control_hook_bindings
                ),
                *(binding.modifier_id for binding in contribution.wound_roll_modifier_bindings),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
            }
        )
    )


def _chaos_knights_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = chaos_knights_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.battle_round_start_hook_bindings),
                *(binding.hook_id for binding in contribution.battle_shock_hook_bindings),
                *(
                    binding.modifier_id
                    for binding in contribution.unit_characteristic_modifier_bindings
                ),
                *(binding.modifier_id for binding in contribution.model_ability_grant_bindings),
                *(binding.modifier_id for binding in contribution.wound_roll_modifier_bindings),
            }
        )
    )


def _imperial_knights_code_chivalric_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = imperial_knights_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                contribution.contribution_id,
                *(binding.handler_id for binding in contribution.event_handler_bindings),
                *(binding.hook_id for binding in contribution.battle_formation_hook_bindings),
                *(binding.hook_id for binding in contribution.unit_destroyed_hook_bindings),
                *(binding.hook_id for binding in contribution.shooting_unit_selected_hook_bindings),
                *(binding.hook_id for binding in contribution.fight_unit_selected_hook_bindings),
                *(
                    binding.modifier_id
                    for binding in contribution.movement_budget_modifier_bindings
                ),
                *(binding.modifier_id for binding in contribution.charge_roll_modifier_bindings),
                *(
                    binding.modifier_id
                    for binding in contribution.objective_control_modifier_bindings
                ),
                *(
                    binding.modifier_id
                    for binding in contribution.unit_characteristic_modifier_bindings
                ),
            }
        )
    )


def _imperial_knights_bondsman_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = imperial_knights_army_rule.runtime_contribution()
    return tuple(
        sorted(
            binding.hook_id
            for binding in contribution.command_phase_start_hook_bindings
            if binding.source_id == imperial_knights_army_rule.BONDSMAN_SOURCE_RULE_ID
        )
    )


def _astra_militarum_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = astra_militarum_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.command_phase_start_hook_bindings),
                *(binding.hook_id for binding in contribution.battle_shock_hook_bindings),
                *(
                    binding.modifier_id
                    for binding in contribution.unit_characteristic_modifier_bindings
                ),
                *(
                    binding.modifier_id
                    for binding in contribution.movement_budget_modifier_bindings
                ),
                *(
                    binding.modifier_id
                    for binding in contribution.objective_control_modifier_bindings
                ),
                *(binding.modifier_id for binding in contribution.save_option_modifier_bindings),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
            }
        )
    )


def _emperors_children_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = emperors_children_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.advance_eligibility_hook_bindings),
                *(binding.hook_id for binding in contribution.fall_back_hook_bindings),
                *(
                    binding.hook_id
                    for binding in contribution.shooting_target_restriction_hook_bindings
                ),
                *(
                    binding.hook_id
                    for binding in contribution.charge_target_restriction_hook_bindings
                ),
            }
        )
    )


def _space_marines_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = space_marines_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                SPACE_MARINE_CHAPTERS_SOURCE_ID,
                *(binding.hook_id for binding in contribution.command_phase_start_hook_bindings),
                *(binding.modifier_id for binding in contribution.wound_roll_modifier_bindings),
            }
        )
    )


def _tau_empire_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = tau_empire_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.shooting_phase_start_hook_bindings),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
            }
        )
    )


def _thousand_sons_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = thousand_sons_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.shooting_phase_start_hook_bindings),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
                *(
                    binding.hook_id
                    for binding in contribution.mortal_wound_feel_no_pain_hook_bindings
                ),
            }
        )
    )


def _tyranids_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = tyranids_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.command_phase_start_hook_bindings),
                *(binding.hook_id for binding in contribution.battle_shock_hook_bindings),
                *(binding.modifier_id for binding in contribution.weapon_profile_modifier_bindings),
            }
        )
    )


def _leagues_of_votann_runtime_consumer_ids() -> tuple[str, ...]:
    contribution = leagues_of_votann_army_rule.runtime_contribution()
    return tuple(
        sorted(
            {
                *(binding.hook_id for binding in contribution.command_phase_start_hook_bindings),
                *(binding.modifier_id for binding in contribution.hit_roll_modifier_bindings),
                *(binding.modifier_id for binding in contribution.wound_roll_modifier_bindings),
            }
        )
    )


def support_matrix_markdown(
    category_rows: list[AbilityCoverageCategoryRowPayload],
    *,
    ability_rows: list[AbilityCoverageRowPayload] | None = None,
    runtime_semantic_coverage: RuntimeContentSemanticCoveragePayload | None = None,
    maulerfiend_support: MaulerfiendCrossFactionSupportPayload | None = None,
) -> str:
    runtime_semantic_payload = (
        runtime_content_semantic_coverage_payload()
        if runtime_semantic_coverage is None
        else runtime_semantic_coverage
    )
    maulerfiend_support_payload = (
        maulerfiend_cross_faction_support(
            datasheet_support_rows=datasheet_support_rows(),
            semantic_audit=cross_source_semantic_audit(),
        )
        if maulerfiend_support is None
        else maulerfiend_support
    )
    lines = [
        "# Ability Support Matrix V2",
        "",
        (
            f"Generated by `{GENERATED_BY_COMMAND}`. Do not hand-edit the generated JSON or "
            "this Markdown summary."
        ),
        "",
        "This matrix summarizes the category-first support artifact in",
        "`data/generated/ability_coverage/ability_support_category_rows.json`.",
        "The raw per-ability rows remain available in",
        "`data/generated/ability_coverage/ability_coverage_rows.json`.",
        "Pregame mustering and list-construction rows are generated separately in",
        "`data/generated/ability_coverage/mustering_support_rows.json`.",
        "Runtime faction-content semantic status is generated separately in",
        "`data/generated/ability_coverage/runtime_content_semantic_coverage.json`.",
        "Maulerfiend cross-faction identity and generic-mechanic reuse evidence is in",
        "`data/generated/ability_coverage/maulerfiend_cross_faction_support.json`.",
        "",
        "Support stages:",
        "",
        (
            "- `descriptor_only`: catalog descriptor exists, but no structured executable IR is "
            "available."
        ),
        (
            "- `ir_compiled_unsupported`: rule text compiled to IR with preserved diagnostics, "
            "but the IR is not supported."
        ),
        (
            "- `generic_ir_executable`: rule text compiled to supported generic IR and can "
            "execute through the generic IR handler, but is not necessarily consumed by a "
            "phase/query host."
        ),
        (
            "- `engine_consumed`: a structured descriptor, supported generic IR, or "
            "implementation-backed runtime content is consumed by a phase/query host through a "
            "named runtime consumer."
        ),
    ]
    lines.extend(_runtime_content_semantic_coverage_markdown(runtime_semantic_payload))
    lines.extend(_structured_support_sections_markdown())
    lines.extend(maulerfiend_cross_faction_support_markdown(maulerfiend_support_payload))
    lines.extend(
        (
            "",
            (
                "Unknown Abilities are descriptors that are present in the canonical catalog but "
                "are not yet parsed into a supported IR template or tied to a runtime consumer. "
                "Parsed-but-unconsumed IR remains separated by its semantic category and support "
                "stage instead of being collapsed into Unknown Abilities."
            ),
            "",
            (
                "Broad CORE V1-to-CORE V2 category forecasting is intentionally deferred until "
                "current-edition faction-pack modifications are complete. Until then, this report "
                "only marks support from the current canonical rows, typed IR, descriptor "
                "consumers, explicitly declared runtime-content rows, and tests proving the "
                "behavior."
            ),
        )
    )
    lines.extend(
        target_profile_report.matrix(runtime_semantic_payload["december_target_responses"])
    )
    lines.extend(reactive_move_report.matrix(runtime_semantic_payload["december_reactive_moves"]))
    lines.extend(weapon_grant_report.matrix(runtime_semantic_payload["december_weapon_grants"]))
    lines.extend(sticky_report.matrix(runtime_semantic_payload["december_secured_objectives"]))
    lines.extend(_runtime_hook_inventory_markdown(category_rows, ability_rows=ability_rows))
    lines.append("")
    return "\n".join(lines)


def _runtime_content_semantic_coverage_markdown(
    payload: RuntimeContentSemanticCoveragePayload,
) -> list[str]:
    faction_counts = payload["faction_status_counts"]
    detachment_counts = payload["detachment_status_counts"]
    lines = [
        "",
        "## Runtime Content Semantic Coverage",
        "",
        (
            "Load support and semantic execution support are distinct. A row with "
            "`support_status: supported` has an importable runtime module; its "
            "`semantic_status` records whether source-backed gameplay execution is still a "
            "placeholder, partially implemented, or implemented."
        ),
        "",
        ("| Family | Placeholder | Partial | Implemented |"),
        "| --- | ---: | ---: | ---: |",
        _runtime_semantic_count_row("Faction", faction_counts),
        _runtime_semantic_count_row("Detachment", detachment_counts),
        "",
        (
            "| Faction | Faction semantic status | Placeholder detachments | "
            "Partial detachments | Implemented detachments |"
        ),
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for row in payload["factions"]:
        counts = row["detachment_status_counts"]
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(row["faction_name"]),
                    f"`{_markdown_text(row['semantic_status'])}`",
                    str(counts["placeholder"]),
                    str(counts["partial"]),
                    str(counts["implemented"]),
                )
            )
            + " |"
        )
    return lines


def _runtime_semantic_count_row(
    label: str,
    counts: RuntimeContentSemanticStatusCountsPayload,
) -> str:
    return (
        "| "
        + " | ".join(
            (
                _markdown_text(label),
                str(counts["placeholder"]),
                str(counts["partial"]),
                str(counts["implemented"]),
            )
        )
        + " |"
    )


def faction_support_markdown_files(
    *,
    datasheet_support_rows: tuple[DatasheetSupportRow, ...] | None = None,
    ability_rows: tuple[AbilityCoverageRow, ...] | None = None,
    leader_attachment_evidence_datasheet_ids: frozenset[str] | None = None,
    semantic_audit: CrossSourceSemanticAudit | None = None,
    maulerfiend_support: MaulerfiendCrossFactionSupportPayload | None = None,
) -> dict[str, str]:
    if datasheet_support_rows is None or ability_rows is None:
        package = _ability_support_catalog_package()
        if ability_rows is None:
            ability_rows = _ability_support_matrix_rows_from_package(package)
        if datasheet_support_rows is None:
            datasheet_support_rows = _datasheet_support_rows_from_package(
                package=package,
                ability_rows=ability_rows,
            )
    if leader_attachment_evidence_datasheet_ids is None:
        leader_attachment_evidence_datasheet_ids = (
            leader_attachment_consumer_evidence_datasheet_ids()
        )
    if semantic_audit is None:
        semantic_audit = cross_source_semantic_audit()
    if maulerfiend_support is None:
        maulerfiend_support = maulerfiend_cross_faction_support(
            datasheet_support_rows=datasheet_support_rows,
            semantic_audit=semantic_audit,
        )
    ability_rows_by_id = {row.coverage_row_id: row for row in ability_rows}
    return {
        f"{faction_row.faction_id}.md": _faction_support_markdown(
            faction_row,
            datasheet_support_rows=tuple(
                row for row in datasheet_support_rows if row.faction_id == faction_row.faction_id
            ),
            ability_rows_by_id=ability_rows_by_id,
            leader_attachment_evidence_datasheet_ids=(leader_attachment_evidence_datasheet_ids),
            semantic_audit=semantic_audit,
            maulerfiend_support=maulerfiend_support,
        )
        for faction_row in faction_detachments_2026_27.faction_rows()
    }


_POST_SHOOT_RUNTIME_ONLY = {
    "adeptus-mechanicus": (
        "Corpuscarii Electro-Priests (`000000844`) execute Electro-shock on a "
        "qualifying whole-unit hit. They retain the Monster and Vehicle exclusions."
    ),
    "orks": (
        "Rukkatrukk Squigbuggy (`000001542`) executes Buzzer Squigs on a qualifying "
        "Squig-launchas model hit on a 4+, with Monster and Vehicle exclusions."
    ),
    "tyranids": (
        "Barbgaunts (`000002686`) execute Disruption Bombardment on a qualifying "
        "whole-unit hit against Infantry."
    ),
}


def _world_eaters_support_markdown(
    faction_row: faction_detachments_2026_27.SourceFactionRow,
    *,
    pdf_record: faction_coverage_2026_27.Phase17EFactionPdfRecord,
    detachment_support_rows: tuple[DetachmentRuleSupportRow, ...],
    enhancement_rows: tuple[Phase17ECoverageRow, ...],
    stratagem_rows: tuple[Phase17ECoverageRow, ...],
    datasheet_support_rows: tuple[DatasheetSupportRow, ...],
    ability_rows_by_id: Mapping[str, AbilityCoverageRow],
    semantic_audit: CrossSourceSemanticAudit,
) -> str:
    # September v1.3 and the retained detachment inventories linked by the page.
    rule_evidence = {
        "berzerker-warband": (
            ("Relentless Rage",),
            "Supported",
            "+1 Attack on eligible World Eaters melee profiles, including without a charge.",
            "Native Invocatus Fight on either turn, with opponent-only Warband, pistol, "
            "and Strength controls.",
            "Evidence covers the v995 development catalog.",
        ),
        "brazen-engines": (
            ("Rampaging Terrors",),
            "Supported",
            "Daemon Vehicles may force Battle-shock at -1 against an engaged enemy at Fight start.",
            "Two eligible Daemon Vehicles, optional use, one test per target, and replay.",
            "The v1008 card prohibits pairing with another ONSLAUGHT detachment.",
        ),
        "butchers-of-khorne": (
            ("Adamantine Avalanche",),
            "Supported",
            "A separate Fight-start Blessings pool grants one Blessing to friendly Terminator "
            "Squads through that phase.",
            "Stock Warband and Butchers gameplay with round-start and Skulls coexistence, "
            "engagement control, scoped expiry, and replay.",
            "Evidence covers the default Terminator kit in the v995 development catalog.",
        ),
        "cult-of-blood": (
            ("Keywords", "Idols of Khorne"),
            "Partial",
            "Battleline grants and Idols of Khorne.",
            "December Priority Assets deployment and two rounds with exact replay.",
            "Opt-in Cult catalog. Other rosters remain unverified.",
        ),
        "goretrack-onslaught": (
            ("Rush to the Fray",),
            "Supported",
            "Eligible World Eaters Infantry gain +1 to Charge rolls and Lance after "
            "disembarking this turn.",
            "[`test_paid_rhino_disembark_places_one_passenger_unit_and_replays`]"
            "(../../tests/factions/world_eaters/unit/test_queue6_detachments.py) verifies "
            "the passenger's source-bound +1 Charge and Lance after native disembark/restore, "
            "an ineligible-unit control, and exact replay.",
            "Evidence covers the pinned v995 development catalog only.",
        ),
        "khorne-daemonkin": (
            ("Restrictions", "Blood Tithe"),
            "Missing",
            "None recorded.",
            "Source review only.",
            "Reconcile Blood Legions eligibility and implement the Blood Tithe lifecycle.",
        ),
        "possessed-slaughterband": (
            ("Brazen Fury",),
            "Supported",
            "The casualty-triggered optional Surge uses the detachment's native distance roll.",
            "[`test_brazen_fury_native_distance_roll_and_replay`]"
            "(../../tests/factions/world_eaters/unit/test_queue6_detachments.py) verifies "
            "the native D6, Malicious Vigour's fixed 6 inches, source binding, invalid-target "
            "rejection, restore and exact replay.",
            "Evidence covers the pinned v995 development catalog only.",
        ),
        "vessels-of-wrath": (
            ("Wrath of Khorne",),
            "Supported",
            "Eligible non-Epic Characters can choose Cleave 1 or improved AP in Fight.",
            "Native Slaughterbound attacks with both choices, bodyguard and Epic Hero controls, "
            "and Reborn in Blood sequencing.",
            "Evidence covers the v995 development catalog.",
        ),
    }

    detachment_names = {row.detachment_id: row.detachment for row in detachment_support_rows}
    if detachment_names.keys() != rule_evidence.keys():
        raise ValueError("World Eaters rule evidence does not cover the current detachments.")
    detachments = [("", name, rule_evidence[key][1]) for key, name in detachment_names.items()]
    named_rules: list[tuple[str, str, str]] = []
    rule_details = [
        "| Detachment | Rule status | Runtime evidence | Focused tests | What remains / notes |",
        "| --- | --- | --- | --- | --- |",
    ]
    for detachment_id, detachment in detachment_names.items():
        rule_names, status, evidence, tests, notes = rule_evidence[detachment_id]
        named_rules.extend((detachment, name, status) for name in rule_names)
        rule_details.append(f"| {detachment} | **{status}** | {evidence} | {tests} | {notes} |")
    enhancements, stratagems = _world_eaters_detachment_options(
        faction_row.faction_id, detachment_names, enhancement_rows, stratagem_rows
    )
    datasheets, native_datasheets, khorne_datasheets, units = _world_eaters_datasheet_tables(
        faction_row.faction_id, datasheet_support_rows, ability_rows_by_id, semantic_audit
    )
    sections = {
        "<!-- counts -->": _support_counts(
            (
                ("Detachments", "", detachments),
                ("Detachment rules", "Detachment", named_rules),
                ("Enhancements", "Detachment", enhancements),
                ("Stratagems", "Detachment", stratagems),
                ("Unit datasheets", "Group", units),
            )
        ),
        "<!-- detachments -->": _support_status_table("", detachments),
        "<!-- detachment-rules -->": _support_status_table("Detachment", named_rules),
        "<!-- enhancements -->": _support_status_table("Detachment", enhancements),
        "<!-- stratagems -->": _support_status_table("Detachment", stratagems),
        "<!-- unit-datasheets -->": datasheets,
        "<!-- detachment-support -->": rule_details,
        "<!-- datasheet-support -->": native_datasheets,
        "<!-- khorne-support -->": khorne_datasheets,
    }
    path = _resolve_repo_path(Path("docs/factions/report_sources/world-eaters.md"))
    lines = [
        f"# {faction_row.name} support",
        "",
        f"Generated by `{GENERATED_BY_COMMAND}`.",
        _source_comment(pdf_record),
        "",
    ]
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("<!--"):
            if line not in sections:
                raise ValueError(f"Unknown or repeated World Eaters report section {line!r}.")
            lines.extend(sections.pop(line))
        else:
            lines.append(line)
    if sections:
        raise ValueError(f"Missing World Eaters report sections: {', '.join(sections)}.")
    return "\n".join((*lines, ""))


def _source_comment(pdf_record: faction_coverage_2026_27.Phase17EFactionPdfRecord) -> str:
    return (
        f"<!-- Phase 17E coverage | Current source package: `{pdf_record.package_id}` "
        f"| PDF: `{pdf_record.pdf_filename}` -->"
    )


def _support_counts(sections: tuple[tuple[str, str, list[tuple[str, str, str]]], ...]) -> list[str]:
    lines = [
        "| Content | Supported | Partial | Missing |",
        "| --- | ---: | ---: | ---: |",
    ]
    for title, _, entries in sections:
        if not entries:
            lines.append(
                f"| [{title}](#{title.lower().replace(' ', '-')}) | \u2014 | \u2014 | \u2014 |"
            )
            continue
        counts = [
            sum(s == label for _, _, s in entries) for label in ("Supported", "Partial", "Missing")
        ]
        lines.append(
            f"| [{title}](#{title.lower().replace(' ', '-')}) | "
            f"{counts[0]} | {counts[1]} | {counts[2]} |"
        )
    return lines


def _support_status_table(
    group_heading: str,
    entries: list[tuple[str, str, str]],
) -> list[str]:
    statuses = ("Supported", "Partial", "Missing")
    groups: dict[str, dict[str, list[str]]] = {}
    for group, name, status in entries:
        groups.setdefault(group, {label: [] for label in statuses})[status].append(name)
    headings = (group_heading, *statuses) if group_heading else statuses
    lines = [
        "| " + " | ".join(headings) + " |",
        "| " + " | ".join("---" for _ in headings) + " |",
    ]
    for group, names in groups.items():
        cells = [_markdown_line_list(names[status]) for status in statuses]
        if group_heading:
            cells.insert(0, _markdown_text(group))
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _world_eaters_detachment_options(
    faction_id: str,
    detachment_names: Mapping[str, str],
    enhancement_rows: tuple[Phase17ECoverageRow, ...],
    stratagem_rows: tuple[Phase17ECoverageRow, ...],
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
        army_rule as world_eaters_army_rule,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
        blessings_reroll,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband import (  # noqa: E501
        enhancements as warband_enhancements,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband import (  # noqa: E501
        stratagems as warband_stratagems,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.brazen_engines import (  # noqa: E501
        stratagems as brazen_stratagems,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.butchers_of_khorne import (  # noqa: E501
        rule as avalanche,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.vessels_of_wrath import (  # noqa: E501
        enhancements as vessels_enhancements,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.vessels_of_wrath import (  # noqa: E501
        stratagems as vessels_stratagems,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        mfm_2026_10,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_berzerker_warband_enhancements_v995 as warband_source,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_cult_of_blood_v1008 as cult,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_faction_pack_2026_09 as september,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_favoured_of_khorne_v995 as favoured_source,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_vessels_enhancements_2026_09 as enhancement_source,
    )

    # The September pack reprints these inventories in full. In particular it
    # replaces four July Vessels Stratagems with Scorn the Witch.
    september_stratagems: dict[str, tuple[str, ...]] = {
        "brazen-engines": ("Apoplectic Clarity", "Goaded to Fury", "Trail of Destruction"),
        "butchers-of-khorne": (
            "A Trophy for the Throne",
            "Focused Ferocity",
            "Wrath Beyond Reason",
        ),
        "vessels-of-wrath": ("Aspire to Infamy", "Punish the Craven", "Scorn the Witch"),
    }

    september_amendments = {
        ("cult-of-blood", "butcher lord"),
        ("khorne-daemonkin", "disciple of khorne"),
        ("berzerker-warband", "berzerker's wrath"),
        ("goretrack-onslaught", "fury unleashed"),
        ("khorne-daemonkin", "summoned by slaughter"),
        ("possessed-slaughterband", "rapid manifestation"),
        ("possessed-slaughterband", "warp stalkers"),
    }

    # The native bindings are version-scoped in the linked v995 audit.
    native_stratagems: dict[tuple[str, str], tuple[str, str, str]] = {}
    for module, source_id, status in (
        (brazen_stratagems, september.GOADED_TO_FURY_SOURCE_ID, "Supported"),
        (vessels_stratagems, september.ASPIRE_TO_INFAMY_SOURCE_ID, "Supported"),
        (vessels_stratagems, september.PUNISH_THE_CRAVEN_SOURCE_ID, "Supported"),
        (vessels_stratagems, september.SCORN_THE_WITCH_SOURCE_ID, "Supported"),
        (warband_stratagems, september.BERZERKERS_WRATH_SOURCE_ID, "Supported"),
        (warband_stratagems, september.BLOOD_OFFERING_SOURCE_ID, "Supported"),
        (warband_stratagems, september.FRENZIED_RESILIENCE_SOURCE_ID, "Supported"),
        (warband_stratagems, september.HACK_AND_SLASH_SOURCE_ID, "Supported"),
        (warband_stratagems, september.APOPLECTIC_FRENZY_SOURCE_ID, "Supported"),
        (warband_stratagems, september.SKULLS_FOR_THE_SKULL_THRONE_SOURCE_ID, "Supported"),
    ):
        records = tuple(
            record
            for record in module.runtime_contribution().stratagem_records
            if record.definition.source_id == source_id
        )
        if len(records) != 1 or records[0].detachment_id is None:
            raise ValueError(f"Unresolved World Eaters Stratagem evidence for {source_id!r}.")
        (record,) = records
        native_stratagems[record.detachment_id, record.definition.name.casefold()] = (
            record.definition.name,
            record.definition.stratagem_id,
            status,
        )

    points = mfm_2026_10.faction_record(faction_id)
    options = {row.detachment_id: row.enhancements for row in points.detachments}
    vessels_runtime = vessels_enhancements.runtime_contribution()
    native_enhancements = frozenset(
        (
            *(record.definition.name.casefold() for record in vessels_runtime.ability_records),
            *(
                definition.name.casefold()
                for definition in enhancement_source.vessels_enhancement_definitions()
                if any(
                    binding.enhancement_id == definition.enhancement_id
                    and binding.source_id == definition.source_id
                    for binding in vessels_runtime.enhancement_effect_bindings
                )
                and any(
                    binding.source_id == definition.source_id
                    for binding in vessels_runtime.charge_roll_modifier_bindings
                )
            ),
        )
    )
    battle_lust = warband_source.battle_lust_definition()
    glaive = warband_source.berzerker_glaive_definition()
    helm = warband_source.helm_of_brazen_ire_definition()
    warband_runtime = warband_enhancements.runtime_contribution()
    supported_warband_enhancements: set[str] = set()
    if any(
        record.definition.ability_id == battle_lust.enhancement_id
        and record.definition.source_id == battle_lust.source_id
        for record in warband_runtime.ability_records
    ) and any(
        binding.source_id == battle_lust.source_id
        for binding in warband_runtime.charge_roll_modifier_bindings
    ):
        supported_warband_enhancements.add(battle_lust.name)
    if any(
        binding.source_id == glaive.source_id
        for binding in warband_runtime.weapon_profile_modifier_bindings
    ):
        supported_warband_enhancements.add(glaive.name)
    if any(
        modifier.enhancement_id == helm.enhancement_id and modifier.source_id == helm.source_id
        for modifier in warband_runtime.enhancement_allocated_damage_modifiers
    ):
        supported_warband_enhancements.add(helm.name)
    favoured = favoured_source.favoured_of_khorne_definition()
    world_eaters_rules = world_eaters_army_rule.runtime_contribution()
    favoured_round_start = any(
        binding.continuation_candidate_handler is blessings_reroll.sequencing_candidates
        for binding in world_eaters_rules.battle_round_start_hook_bindings
    )
    favoured_additional_rolls = any(
        binding.source_id == september.ADAMANTINE_AVALANCHE_SOURCE_ID
        and binding.candidate_handler is avalanche.candidates
        for binding in avalanche.runtime_contribution().fight_phase_start_hook_bindings
    ) and any(
        detachment == september.BERZERKER_WARBAND_ID
        and stratagem_id == september.SKULLS_FOR_THE_SKULL_THRONE_STRATAGEM_ID
        for (detachment, _), (_, stratagem_id, _) in native_stratagems.items()
    )
    if options.keys() != detachment_names.keys():
        raise ValueError("October World Eaters points do not match the detachment inventory.")

    def execution_evidence(
        rows: tuple[Phase17ECoverageRow, ...], detachment_id: str
    ) -> dict[str, Phase17ECoverageRow]:
        by_name: dict[str, Phase17ECoverageRow] = {}
        for row in rows:
            if row.detachment_id != detachment_id:
                continue
            name = row.rule_name.casefold()
            september_needed = (
                detachment_id in september_stratagems
                or (detachment_id, name) in september_amendments
            )
            if september_needed and row.source_pdf_package_id != september.SOURCE_PACKAGE_ID:
                continue
            if name in by_name:
                raise ValueError(f"Duplicate World Eaters option: {detachment_id} / {name}.")
            by_name[name] = row
        return by_name

    def status_for(row: Phase17ECoverageRow | None) -> str:
        return (
            "Supported" if row is not None and _coverage_row_is_engine_consumed(row) else "Missing"
        )

    enhancements: list[tuple[str, str, str]] = []
    stratagems: list[tuple[str, str, str]] = []
    for detachment_id, detachment in detachment_names.items():
        enhancement_evidence = execution_evidence(enhancement_rows, detachment_id)
        for option in options[detachment_id]:
            status = status_for(enhancement_evidence.get(option.name.casefold()))
            if (
                detachment_id == september.VESSELS_OF_WRATH_ID
                and option.name.casefold() in native_enhancements
            ) or (
                detachment_id == september.BERZERKER_WARBAND_ID
                and option.name in supported_warband_enhancements
            ):
                status = "Supported"
            if (
                detachment_id == september.BERZERKER_WARBAND_ID
                and option.name == favoured.name
                and favoured_round_start
            ):
                status = "Supported" if favoured_additional_rolls else "Partial"
            if detachment_id == cult.DETACHMENT and option.enhancement_id in (
                cult.FORM,
                cult.BUTCHER,
                cult.CHOSEN,
                cult.SLAUGHTER,
            ):
                status = "Partial"
            enhancements.append((detachment, option.name, status))
        stratagem_evidence = execution_evidence(stratagem_rows, detachment_id)
        inventory = september_stratagems.get(detachment_id)
        if inventory is None:
            inventory = tuple(
                row.rule_name for row in stratagem_rows if row.detachment_id == detachment_id
            )
        for name in sorted(inventory, key=str.casefold):
            row = stratagem_evidence.get(name.casefold())
            status = status_for(row)
            native = native_stratagems.pop((detachment_id, name.casefold()), None)
            if native is not None:
                name, native_id, status = native
                if status == "Partial" and (row is None or row.rule_id != native_id):
                    raise ValueError(f"Unresolved World Eaters Stratagem evidence for {name!r}.")
            if detachment_id == cult.DETACHMENT and name.casefold() in {
                card.name.casefold() for card in cult.CARDS
            }:
                status = "Partial"
            stratagems.append((detachment, name, status))
    if native_stratagems:
        raise ValueError("World Eaters native Stratagem evidence has no current inventory item.")
    return enhancements, stratagems


def _world_eaters_datasheet_tables(
    faction_id: str,
    components: tuple[DatasheetSupportRow, ...],
    ability_rows_by_id: Mapping[str, AbilityCoverageRow],
    semantic_audit: CrossSourceSemanticAudit,
) -> tuple[list[str], list[str], list[str], list[tuple[str, str, str]]]:
    from warhammer40k_core.engine.player_army_list import load_player_army_list
    from warhammer40k_core.engine.semantic_equivalence import (
        SemanticContentKind,
        SemanticExecutionStatus,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_faction_pack_2026_09 as september,
    )

    # Selected mechanics and boundaries from audit/berzerkers-v995.md.
    v995_datasheets = {
        "000002621": (
            "Wrathful Presence, Reborn in Blood and Supreme Commander.",
            "Broader current-source profile and ability coverage remains open.",
        ),
        "000002622": (
            "Legendary Killer mandatory melee rerolls, The Betrayer at Charge end and "
            "Berzerker Frenzy's first-destruction return.",
            "Failed return and repeat-destruction controls remain open for the exact roster.",
        ),
        "000002623": (
            "Fire Riders grants the led formation Deep Strike and movement transit. "
            "Bloody Stampede uses Invocatus as the source.",
            "Evidence covers the submitted Berzerker formation.",
        ),
        "000002627": (
            "Blood Surge offers a D6+2 move after a qualifying shooting casualty. "
            "Berzerker's Wrath can replace the roll with an 8-inch limit for 1 CP. "
            "Murderous Charge and Icon of Khorne have focused cases.",
            "Broader interactions and other loadouts remain open.",
        ),
        "000002628": (
            "Objective Ravaged and Icon of Khorne Bloodshed points.",
            "Broader objective scoring and other loadouts remain open.",
        ),
        "000002630": (
            "Beacons of Rage melee Hit and conditional Wound modifiers.",
            "Evidence covers the submitted chainblade loadout and focused aura cases.",
        ),
        "000002631": (
            "Rend and Tear melee Damage against Monsters and Vehicles, "
            "including the attached Leader.",
            "Evidence covers the submitted chainblade loadout.",
        ),
        "000002638": (
            "Furious Onslaught and two distinct Hades autocannon copies.",
            "Direct v995 source retrieval and broader loadout coverage remain open.",
        ),
        "000002640": (
            "Firing Deck 2 uses one ranged weapon per selected passenger, up to two. "
            "Meet Any Challenge and native disembark have focused cases.",
            "Geometry uses a provisional hull and the tests cover the submitted cargo.",
        ),
        "000004076": (
            "Loping Speed reacts to a qualifying opposing move.",
            "The submitted loadout omits the Blood Harpoon.",
        ),
        "000004103": (
            "Lord of the Eightbound, Rage Eternal and Possessed Lord.",
            "The submitted attached unit has Deep Strike and is ineligible for a Scout move.",
        ),
    }

    roster = load_player_army_list(_resolve_repo_path(Path("data/army_lists/berzerkers.json")))
    roster_ids = {unit.selection.datasheet_id for unit in roster.units}
    if (
        roster.faction_id != faction_id
        or roster.provenance.data_version != "v995"
        or v995_datasheets.keys() != roster_ids
    ):
        raise ValueError("World Eaters roster evidence no longer matches the v995 export.")

    khorne_ids = {"000004104", "000004105", "000004106", "000004107", "000004108"}
    review = faction_pack_datasheet_review(faction_id)
    reviewed_ids = {_required_text(row.datasheet_id) for row in review.rows}
    component_by_id = {row.datasheet_id: row for row in components}
    if (
        len(reviewed_ids) != len(review.rows)
        or len(component_by_id) != len(components)
        or not (roster_ids | khorne_ids | component_by_id.keys()) <= reviewed_ids
    ):
        raise ValueError("World Eaters datasheet evidence does not match the July inventory.")

    detailed_header = [
        "| Datasheet | Source basis | Readiness | Supported semantics | Remaining rule gaps | "
        "Catalog / roster status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    detailed = {"World Eaters": detailed_header.copy(), "Khorne daemons": detailed_header.copy()}
    readiness_labels = (
        "All listed clauses consumed",
        "Provisional native execution",
        "Partial",
        "Missing",
    )
    snapshot: dict[str, dict[str, list[str]]] = {
        group: {status: [] for status in readiness_labels} for group in detailed
    }
    for reviewed in sorted(review.rows, key=lambda row: row.datasheet_name.casefold()):
        datasheet_id = _required_text(reviewed.datasheet_id)
        group = "Khorne daemons" if datasheet_id in khorne_ids else "World Eaters"
        source = reviewed.treatment.value.replace("_", " ").capitalize()
        members = tuple(
            member
            for member in semantic_audit.members
            if member.faction_id == faction_id
            and member.content_kind is SemanticContentKind.DATASHEET_ABILITY
            and member.owner_id == datasheet_id
        )
        supported = dict.fromkeys(
            member.rule_name
            + (
                " (Advance-and-Charge)"
                if "catalog-ir:can-advance-and-charge" in member.runtime_consumer_ids
                else ""
            )
            for member in members
            if member.execution_status is SemanticExecutionStatus.ENGINE_CONSUMED
        )
        gaps: list[str] = []
        for member in members:
            if member.execution_status is SemanticExecutionStatus.ENGINE_CONSUMED:
                continue
            # The audit rolls up whole abilities and collects consumers even from
            # unsupported clauses. Match the reviewed text and both reroll consumers
            # before crediting the independently consumed A Worthy Skull clause.
            if (
                member.rule_id == "000002626:4"
                and member.normalized_text_hash
                == "985dceea0b6bb8a6563e73e0abf86bacaa702cdadeef2ec79245d7ff8538f9b2"
                and member.runtime_consumer_ids
                == ("catalog-ir:hit-roll-reroll", "catalog-ir:wound-roll-reroll")
            ):
                supported[
                    "A Worthy Skull (shared melee Hit and Wound rerolls against CHARACTER units)"
                ] = None
                gaps.append("A Worthy Skull (1 CP effect unverified)")
                continue
            qualifier = (
                "compiled IR, execution unverified"
                if member.execution_status is SemanticExecutionStatus.GENERIC_IR_EXECUTABLE
                else "execution unverified"
            )
            gaps.append(f"{member.rule_name} ({qualifier})")
        component = component_by_id.get(datasheet_id)
        if component is not None:
            for coverage_id in component.ability_coverage_row_ids:
                coverage = _resolve_datasheet_ability_coverage(ability_rows_by_id, coverage_id)
                if coverage.datasheet_id != datasheet_id or coverage.coverage_row_id != coverage_id:
                    raise ValueError(
                        "World Eaters ability evidence references a different catalog entry."
                    )
                if coverage.support_stage is AbilityCoverageSupportStage.ENGINE_CONSUMED:
                    supported[coverage.ability_name] = None

        if datasheet_id in roster_ids:
            status = "Provisional native execution"
            evidence, gap = v995_datasheets[datasheet_id]
            catalog = "Admitted for the v995 loadout with development geometry."
        elif datasheet_id == "000002632":
            status = "Partial"
            evidence = (
                "Devoted to Destruction adds two attacks to each of the two equipped "
                "melee weapons beyond the close combat weapon, including a retained "
                "Fight after accepting Total Carnage."
            )
            gap = "Frenzy (execution unverified)"
            catalog = "December Warband stock and melee swaps with provisional height."
        elif datasheet_id == "000004104":
            from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

            roster_catalog, _ = mfm_2026_12.roster_catalog(
                "berzerkers", detachment_id="khorne-daemonkin"
            )
            (rage,) = (
                ability
                for ability in roster_catalog.datasheet_by_id(datasheet_id).abilities
                if ability.ability_id == f"{datasheet_id}:rage-embodied"
                and ability.source_id == "faction-app:blood-legions:datasheet:skarbrand"
                and ability.support is CatalogAbilitySupport.GENERIC_RULE_IR
            )
            source = "Blood Legions v1008"
            status = "Partial"
            evidence = (
                "Murderlust (Advance-and-Charge); "
                f"{rage.name} adds one melee Attack to friendly Blood Legions units within "
                "6 inches. Strike and sweep preserve the separate damaged +2 and exact replay."
            )
            gap = "Other datasheet and detachment interactions are not certified here."
            catalog = "December Khorne Daemonkin opt-in muster. Blood Tithe remains unverified."
        elif datasheet_id == "000004106":
            from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

            roster_catalog, _ = mfm_2026_12.roster_catalog(
                "vehicle-zerkers", detachment_id="khorne-daemonkin"
            )
            (bane,) = (
                ability
                for ability in roster_catalog.datasheet_by_id(datasheet_id).abilities
                if ability.ability_id == f"{datasheet_id}:bane-of-cowards"
                and ability.source_id == "faction-app:blood-legions:datasheet:bloodletters"
                and ability.support is CatalogAbilitySupport.GENERIC_RULE_IR
            )
            source = "Blood Legions v1008 (Bane of Cowards)"
            status = "Partial"
            evidence = (
                f"{bane.name} forces Desperate Escape and applies one -1 to a Battle-shocked "
                "enemy. Native Fall Back, restore and replay verified."
            )
            gap = "Current-source wargear rules and wider unit interactions remain open."
            catalog = "December Khorne Daemonkin opt-in muster, with provisional height."
        elif datasheet_id == "000002634":
            status = "Partial"
            evidence = "Murder-forged Entity, Trail of Destruction and a Normal move."
            gap = "Assault Ramp and passenger actions remain unverified."
            catalog = "December Vehicle Zerkers with a provisional multipart hull."
        elif datasheet_id == "000002639":
            status = "Partial"
            evidence = "Talons of Butchery adds Cleave 2 to fists only."
            gap = "Full combat sequence with the December loadout remains unverified."
            catalog = "December Vehicle Zerkers with lasher tendrils."
        elif datasheet_id == september.KHORNE_LORD_OF_SKULLS_DATASHEET_ID:
            status = "Partial"
            evidence = "Idol of Blessed Blood in the round-start pool and Deadly Demise D6+2."
            gap = "Super-heavy War Engine movement and exact hull geometry remain open."
            catalog = "December Vehicle Zerkers with Skullhurler and a provisional hull."
        else:
            status = "Partial" if supported else "Missing"
            evidence = _markdown_line_list(supported)
            gap = (
                _markdown_line_list(gaps)
                if gaps
                else "Full source and interaction review remains open."
            )
            if group == "Khorne daemons":
                catalog = "World Eaters catalog and Khorne Daemonkin mustering unverified."
            elif datasheet_id == "000002629":
                catalog = "Stock kit and printed swaps admitted with provisional geometry."
            elif component is not None:
                catalog = f"{_datasheet_rollup_label(component.overall)}. Outside the v995 catalog."
            else:
                catalog = "No exact World Eaters catalog component evidence."
        snapshot[group][status].append(reviewed.datasheet_name)
        detailed[group].append(
            f"| {_markdown_text(reviewed.datasheet_name)} | {source} | {status} | "
            f"{evidence} | {gap} | {catalog} |"
        )
    overview = [
        "| Group | " + " | ".join(readiness_labels) + " |",
        "| --- | --- | --- | --- | --- |",
    ]
    for group, by_status in snapshot.items():
        overview.append(
            f"| {group} | "
            + " | ".join(_markdown_line_list(by_status[status]) for status in readiness_labels)
            + " |"
        )
    units = [
        (
            group,
            name,
            "Partial"
            if status == "Provisional native execution"
            else "Supported"
            if status == "All listed clauses consumed"
            else status,
        )
        for group, by_status in snapshot.items()
        for status, names in by_status.items()
        for name in names
    ]
    return overview, detailed["World Eaters"], detailed["Khorne daemons"], units


def _compact_faction_guide(
    faction_row: faction_detachments_2026_27.SourceFactionRow,
    pdf_record: faction_coverage_2026_27.Phase17EFactionPdfRecord,
    detachment_support_rows: tuple[DetachmentRuleSupportRow, ...],
    detachment_rule_rows: tuple[Phase17ECoverageRow, ...],
    enhancement_rows: tuple[Phase17ECoverageRow, ...],
    stratagem_rows: tuple[Phase17ECoverageRow, ...],
    datasheet_support_rows: tuple[DatasheetSupportRow, ...],
) -> str:
    if TYPE_CHECKING or __package__:
        from tools import aeldari_support_report as aeldari_report
        from tools import emperors_children_support_report as ec_report
    else:
        import aeldari_support_report as aeldari_report
        import emperors_children_support_report as ec_report

    faction_id = faction_row.faction_id
    statuses = {"Full": "Supported", "Partial": "Partial", "None": "Missing"}
    detachments = [("", d.detachment, statuses[d.overall]) for d in detachment_support_rows]
    by_id = {d.detachment_id: d for d in detachment_support_rows}
    if {r.detachment_id for r in detachment_rule_rows} != by_id.keys():
        raise ValueError(f"Detachment rule inventory drift for {faction_id}.")
    rules: list[tuple[str, str, str]] = []
    if faction_id == AELDARI_FACTION_ID:
        # One coverage slot can represent more than one named rule.
        for labels, status in (
            (aeldari_report._SUPPORTED_DETACHMENT_RULE_NAMES, "Supported"),
            (aeldari_report._UNSUPPORTED_DETACHMENT_RULE_NAMES, "Missing"),
        ):
            for label in labels:
                owner, name = label.split(" \u2014 ", 1)
                rules.append((owner, name, status))
        if {(d.detachment, statuses[d.overall]) for d in detachment_support_rows} != {
            (owner, status) for owner, _, status in rules
        }:
            raise ValueError("Aeldari rule evidence differs from the detachment inventory.")
    else:
        for rule in detachment_rule_rows:
            d = by_id[_required_text(rule.detachment_id)]
            names: tuple[str, ...] = (rule.rule_name,)
            if faction_id == EMPERORS_CHILDREN_FACTION_ID:
                names = ec_report._DETACHMENT_CONTENT_BY_ID.get(d.detachment_id, (names, (), ()))[0]
                names = {
                    "peerless-bladesmen": ("Exquisite Swordsmanship",),
                    "rapid-evisceration": ("Mechanised Murder",),
                }.get(d.detachment_id, names)
            rules.extend((d.detachment, name, statuses[d.overall]) for name in names)

    enhancements = _guide_options(enhancement_rows)
    stratagems = _guide_options(
        tuple(
            row
            for row in stratagem_rows
            if row.descriptor_id != "phase17e:stratagem:tyranids:crusher-stampede:000008422007"
        )
    )
    stratagems.extend(target_profile_report.view_rows(faction_id))
    stratagems.extend(reactive_move_report.view_rows(faction_id))
    stratagems.extend(weapon_grant_report.view_rows(faction_id))
    stratagems.extend(sticky_report.view_rows(faction_id))
    notes: list[str] = []
    if faction_id == EMPERORS_CHILDREN_FACTION_ID:
        source = ec_report.december_source_summary(
            tuple((d.detachment_id, d.detachment) for d in detachment_support_rows)
        )
        _ec_guide_options(enhancements, stratagems)
        notes = [
            "## Playing the December lists",
            "",
            "Elegant Brutes, Frenzied Host, Peerless Bladesmen and Rapid Evisceration "
            "require the v1008 opt-in. The daemon allies below still lack catalog support.",
            "",
            *source[
                source.index(
                    "| December detachment | DP | Force dispositions | Executable here |"
                ) :
            ],
        ]
        source_line = (
            source[0] + " · [Additional v1008 cards](../../src/warhammer40k_core/rules/"
            "source_packages/warhammer_40000_11th/december_2026/ec-additional-detachments.json)"
        )
    elif pack := _december_pack_filename(faction_id):
        source_line = (
            f"[{faction_row.name} faction pack, 9 December 2026]"
            f"(https://assets.warhammer-community.com/{pack})."
        )
    else:
        source_line = (
            "[Warhammer Community downloads](https://www.warhammer-community.com/"
            "en-gb/downloads/warhammer-40000/). A current standalone faction pack "
            "has not been verified."
        )
    if faction_id in _POST_SHOOT_RUNTIME_ONLY:
        notes = [_POST_SHOOT_RUNTIME_ONLY[faction_id]]

    sections = (
        ("Detachments", "", detachments),
        ("Detachment rules", "Detachment", rules),
        ("Enhancements", "Detachment", sorted(enhancements)),
        ("Stratagems", "Detachment", sorted(stratagems)),
        (
            "Unit datasheets",
            "Group" if faction_id in {AELDARI_FACTION_ID, EMPERORS_CHILDREN_FACTION_ID} else "",
            _guide_units(faction_id, datasheet_support_rows),
        ),
    )
    lines = [
        f"# {faction_row.name} support",
        "",
        f"Generated by `{GENERATED_BY_COMMAND}`.",
        _source_comment(pdf_record),
        "",
        "## At a glance",
        "",
        *_support_counts(sections),
        "",
        "**Supported** covers reviewed rules. **Partial** marks limited execution or "
        "interaction gaps. **Missing** means blocked or no verified support. "
        "Detachments are rated on their rules. Units are rated on reviewed abilities "
        "and components. Check the session's `capability_manifest` for roster and game support.",
        "",
        "## Source",
        "",
        source_line,
        "",
        "Counts cover reviewed entries only. Unnamed rules count once per detachment. "
        "Earlier tests have not all been repeated against current releases.",
    ]
    notes.extend(target_profile_report.source_notes(faction_id))
    notes.extend(reactive_move_report.source_notes(faction_id))
    notes.extend(weapon_grant_report.source_notes(faction_id))
    notes.extend(sticky_report.source_notes(faction_id))
    if notes:
        lines.extend(("", *notes))
    for title, heading, entries in sections:
        lines.extend(("", f"## {title}", ""))
        if entries:
            lines.extend(_support_status_table(heading, entries))
        else:
            lines.append("No reviewed inventory is available for this category.")
    return "\n".join((*lines, ""))


def _december_pack_filename(faction_id: str) -> str | None:
    # English faction-packs category on Warhammer Community. Match title, not slug
    # (the Drukhari and Leagues of Votann records share a slug). Checked 15 Dec 2026.
    return {
        "adepta-sororitas": (
            "eng_09-12_warhammer_40000_faction_pack_adepta_sororitas-brgttadtnd-o7uqj1145n.pdf"
        ),
        "adeptus-mechanicus": (
            "eng_09-12_warhammer_40000_faction_pack_adeptus_mechanicus-xoeetyfxlh-cecjoqfmx0.pdf"
        ),
        "aeldari": ("eng_09-12_warhammer_40000_faction_pack_aeldari-zpmzj7sm3z-unipcf0jh5.pdf"),
        "astra-militarum": (
            "eng_09-12_warhammer_40000_faction_pack_astra_militarum-o8vxvu0qv9-wfeykk95wd.pdf"
        ),
        "chaos-knights": (
            "eng_09-12_warhammer_40000_faction_pack_chaos_knights-bhrr78q4tc-a8ipwgohad.pdf"
        ),
        "chaos-space-marines": (
            "eng_09-12_warhammer_40000_faction_pack_chaos_space_marines-ogecatfbce-zfeeb9fpbp.pdf"
        ),
        "death-guard": (
            "eng_09-12_warhammer_40000_faction_pack_death_guard-htbogv6ded-qlv3ptlitn.pdf"
        ),
        "drukhari": ("eng_09-12_warhammer_40000_faction_pack_drukhari-mku1rj8bdw-vipevrhlyd.pdf"),
        "genestealer-cults": (
            "eng_09-12_warhammer_40000_faction_pack_genestealer_cults-3kpytoxbg1-lewrrquitj.pdf"
        ),
        "grey-knights": (
            "eng_09-12_warhammer_40000_faction_pack_grey_knights-r8eqv1lhwz-eowsyoemht.pdf"
        ),
        "imperial-agents": (
            "eng_09-12_warhammer_40000_faction_pack_imperial_agents-a078mjjkhs-7aqwf9mpbr.pdf"
        ),
        "imperial-knights": (
            "eng_09-12_warhammer_40000_faction_pack_imperial_knights-wo4czeuoum-h6blilf4a0.pdf"
        ),
        "leagues-of-votann": (
            "eng_09-12_warhammer_40000_faction_pack_leagues_of_votann-vz9hxjarxv-jbt8fzanu4.pdf"
        ),
        "necrons": ("eng_09-12_warhammer_40000_faction_pack_necrons-pkiznjz5rf-w2rh5jkc5r.pdf"),
        "tau-empire": (
            "eng_09-12_warhammer_40000_faction_pack_tau_empire-5nj5glatuz-4sghjd4hlq.pdf"
        ),
        "thousand-sons": (
            "eng_09-12_warhammer_40000_faction_pack_thousand_sons-9luon1qxnc-5upbggcjr3.pdf"
        ),
        "tyranids": ("eng_09-12_warhammer_40000_faction_pack_tyranids-yy7qi2avxd-rbuenp5xtj.pdf"),
    }.get(faction_id)


def _guide_options(rows: tuple[Phase17ECoverageRow, ...]) -> list[tuple[str, str, str]]:
    return [
        (
            _required_text(r.detachment_name),
            r.rule_name,
            "Supported" if _coverage_row_is_engine_consumed(r) else "Missing",
        )
        for r in rows
    ]


def _ec_guide_options(
    enhancements: list[tuple[str, str, str]], stratagems: list[tuple[str, str, str]]
) -> None:
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        ec_additional_v1008 as ec,
    )

    # The two December packs and Chosen are absent from the base option inventory.
    if TYPE_CHECKING or __package__:
        from tools import emperors_children_support_report as ec_report
        from tools.emperors_children_december_inventory import observed_cards
    else:
        import emperors_children_support_report as ec_report
        from emperors_children_december_inventory import observed_cards

    counts = ec_report.december_card_counts()
    cards = observed_cards()
    for rows, added, chosen, expected, supported in (
        (
            enhancements,
            ec_report.EC_DECEMBER_ENHANCEMENTS,
            ec_report.chosen_source_options()[0],
            counts[1],
            {"Peerless Bladesmen": {key.replace("-", " ") for key in ec.PEERLESS_ENHANCEMENTS}},
        ),
        (
            stratagems,
            ec_report.EC_DECEMBER_STRATAGEMS,
            ec_report.chosen_source_options()[1],
            counts[2],
            {
                "Peerless Bladesmen": {c.name.lower() for c in ec.PEERLESS_CARDS},
                "Rapid Evisceration": {c.name.lower() for c in ec.RAPID_CARDS},
            },
        ),
    ):
        before = sum(status == "Supported" for _, _, status in rows)
        new_groups = {d for d, _, _ in added} | {"Slaanesh's Chosen"}
        if any(name in new_groups for name, _, _ in rows):
            raise ValueError("Overlapping December option inventories.")
        if any(
            status != "Missing" and d in {c.label for c in cards.values()} for d, _, status in rows
        ):
            raise ValueError("Reconcile newly consumed December options.")
        rows.extend((d, n, "Supported" if ok else "Missing") for d, n, ok in added)
        rows.extend(("Slaanesh's Chosen", n, "Missing") for n in chosen)
        for i, (d, n, status) in enumerate(rows):
            if (d, n) == ("Rapid Evisceration", "ONTO THE NEXT"):
                n = "ON TO THE NEXT"
            rows[i] = (d, n, "Supported" if n.lower() in supported.get(d, set()) else status)
        for card in cards.values():
            names = (
                card.enhancement_names
                if rows is enhancements
                else tuple(n for n, _ in card.stratagem_costs)
            )
            if sorted(n for d, n, _ in rows if d == card.label) != sorted(names):
                raise ValueError(f"December options changed for {card.label}.")
        if sum(s == "Supported" for _, _, s in rows) != before + expected:
            raise ValueError("December consumer counts changed.")


def _guide_units(
    faction_id: str, components: tuple[DatasheetSupportRow, ...]
) -> list[tuple[str, str, str]]:
    if TYPE_CHECKING or __package__:
        from tools import aeldari_datasheet_semantic_coverage as ae
        from tools import aeldari_support_report as aeldari_report
        from tools import emperors_children_support_report as ec_report
    else:
        import aeldari_datasheet_semantic_coverage as ae
        import aeldari_support_report as aeldari_report
        import emperors_children_support_report as ec_report

    review = faction_pack_datasheet_review(faction_id)
    by_id = {r.datasheet_id: r for r in components}
    ids = {r.datasheet_id for r in review.rows if r.datasheet_id is not None}
    if len(by_id) != len(components) or not by_id.keys() <= ids:
        raise ValueError(f"Unmatched component evidence for {faction_id}.")
    if faction_id == EMPERORS_CHILDREN_FACTION_ID:
        ec_report.emperors_children_datasheet_support_markdown(
            review_rows=tuple(
                (r.datasheet_id, r.datasheet_name, r.treatment.value, r.pdf_page_reference)
                for r in review.rows
                if r.datasheet_id is not None
            ),
            generated_support_datasheet_ids=frozenset(by_id),
        )
        ec_status = {
            "All consumed": "Supported",
            "December opt-in": "Partial",
            "Bridge/catalog blocked": "Missing",
            "All known ability semantics consumed; catalog blocked": "Partial",
        }
        return [
            (r.group, r.datasheet, ec_status[r.ir_coverage])
            for r in ec_report._DATASHEET_REVIEW_ROWS
        ]
    if faction_id == AELDARI_FACTION_ID:
        aeldari_datasheet_support_markdown(support_rows_by_datasheet_id=by_id)
        coverage = ae.aeldari_datasheet_semantic_coverage()
        if not by_id.keys() <= {row.datasheet_id for row in coverage.rows}:
            raise ValueError("Missing Aeldari semantic review.")
        buckets = {
            ae.SEMANTIC_BUCKET_ALL_CONSUMED: "Supported",
            ae.SEMANTIC_BUCKET_HOST_NEEDED: "Partial",
            ae.SEMANTIC_BUCKET_UNSUPPORTED_IR: "Partial",
            ae.SEMANTIC_BUCKET_BRIDGE_BLOCKED: "Missing",
        }
        return [
            (r.group, aeldari_report._current_datasheet_name(r), buckets[r.semantic_bucket])
            for r in coverage.rows
        ]
    result = []
    for row in review.rows:
        component = by_id.get(row.datasheet_id) if row.datasheet_id else None
        status = "Missing"
        if component and component.overall == DATASHEET_SUPPORT_FULL:
            status = "Supported"
        elif (
            component
            and component.overall in {DATASHEET_SUPPORT_PARTIAL, DATASHEET_SUPPORT_PLAYABLE}
        ) or (
            faction_id in _POST_SHOOT_RUNTIME_ONLY
            and row.datasheet_id
            == {"orks": "000001542", "tyranids": "000002686", "adeptus-mechanicus": "000000844"}[
                faction_id
            ]
        ):
            status = "Partial"
        result.append(("", row.datasheet_name, status))
    return result


def _faction_support_markdown(
    faction_row: faction_detachments_2026_27.SourceFactionRow,
    *,
    datasheet_support_rows: tuple[DatasheetSupportRow, ...],
    ability_rows_by_id: Mapping[str, AbilityCoverageRow],
    leader_attachment_evidence_datasheet_ids: frozenset[str],
    semantic_audit: CrossSourceSemanticAudit,
    maulerfiend_support: MaulerfiendCrossFactionSupportPayload,
    audit: bool = False,
) -> str:
    """Render the player guide by default, retaining the detailed evidence view for audits."""
    pdf_record = _faction_pdf_record(faction_row.faction_id)
    coverage_rows = tuple(
        row
        for row in faction_coverage_2026_27.coverage_rows()
        if row.faction_id == faction_row.faction_id
    )
    army_rule_rows = _coverage_rows_for_kind(
        coverage_rows,
        Phase17ECoverageKind.FACTION_ARMY_RULE,
    )
    detachment_rule_rows = _coverage_rows_for_kind(
        coverage_rows,
        Phase17ECoverageKind.DETACHMENT_RULE,
    )
    detachment_support_rows = _detachment_rule_support_rows_for_faction(
        faction_row.faction_id,
    )
    enhancement_rows = _coverage_rows_for_kind(
        coverage_rows,
        Phase17ECoverageKind.DETACHMENT_ENHANCEMENT,
    )
    stratagem_rows = _coverage_rows_for_kind(
        coverage_rows,
        Phase17ECoverageKind.DETACHMENT_STRATAGEM,
    )
    if faction_row.faction_id == CHAOS_DAEMONS_FACTION_ID:
        return _chaos_daemons_support_markdown(
            pdf_record,
            detachment_support_rows,
            enhancement_rows,
            stratagem_rows,
            leader_attachment_evidence_datasheet_ids,
        )
    if faction_row.faction_id == world_eaters_army_rule.WORLD_EATERS_FACTION_ID:
        return _world_eaters_support_markdown(
            faction_row,
            pdf_record=pdf_record,
            detachment_support_rows=detachment_support_rows,
            enhancement_rows=enhancement_rows,
            stratagem_rows=stratagem_rows,
            datasheet_support_rows=datasheet_support_rows,
            ability_rows_by_id=ability_rows_by_id,
            semantic_audit=semantic_audit,
        )
    if not audit:
        return _compact_faction_guide(
            faction_row,
            pdf_record,
            detachment_support_rows,
            detachment_rule_rows,
            enhancement_rows,
            stratagem_rows,
            datasheet_support_rows,
        )
    exact_rows = (*enhancement_rows, *stratagem_rows)
    engine_consumed_row_count = _engine_consumed_coverage_row_count(
        (*army_rule_rows, *detachment_rule_rows, *exact_rows)
    )
    implemented_detachment_count = sum(row.overall == "Full" for row in detachment_support_rows)
    partial_detachment_count = sum(row.overall == "Partial" for row in detachment_support_rows)
    source_only_detachment_count = sum(row.overall == "None" for row in detachment_support_rows)
    executable_enhancement_count = _engine_consumed_coverage_row_count(enhancement_rows)
    executable_stratagem_count = _engine_consumed_coverage_row_count(stratagem_rows)
    enhancement_count = len(enhancement_rows)
    stratagem_count = len(stratagem_rows)
    scope = ""
    ec_sources: list[str] = []
    is_ec = faction_row.faction_id == EMPERORS_CHILDREN_FACTION_ID
    if is_ec:
        if TYPE_CHECKING or __package__:
            from tools import emperors_children_support_report as ec_report
        else:
            import emperors_children_support_report as ec_report

        december_counts = ec_report.december_card_counts()
        chosen_enhancements, chosen_stratagems = ec_report.chosen_source_options()
        ec_sources = ec_report.december_source_summary(
            tuple((row.detachment_id, row.detachment) for row in detachment_support_rows)
        )
        enhancement_count += len(ec_report.EC_DECEMBER_ENHANCEMENTS) + len(chosen_enhancements)
        stratagem_count += len(ec_report.EC_DECEMBER_STRATAGEMS) + len(chosen_stratagems)
        executable_enhancement_count += december_counts[1]
        executable_stratagem_count += december_counts[2]
        engine_consumed_row_count += sum(december_counts)
        scope = " Counts include the four opt-in December v1008 detachment rules."
    lines = [
        f"# {faction_row.name} Support Matrix",
        "",
        (
            f"Generated by `{GENERATED_BY_COMMAND}`. Do not hand-edit this generated "
            "faction support file."
        ),
        "",
        "## At a glance",
        "",
        (
            "This page separates source data from executable rules. An `Implemented` row "
            "has a runtime consumer and focused evidence for the listed rule. `Partial` means "
            "only some semantics execute. `Source-only` means the rule is recorded for display "
            "or audit but is not executable gameplay support."
        ),
        "",
        "| Content | Total source rows | Implemented / executable | Partial | Source-only |",
        "| --- | ---: | ---: | ---: | ---: |",
        (
            f"| Detachment rules | {len(detachment_rule_rows)} | "
            f"{implemented_detachment_count} | {partial_detachment_count} | "
            f"{source_only_detachment_count} |"
        ),
        (
            f"| Enhancements | {enhancement_count} | {executable_enhancement_count} | "
            f"0 | {enhancement_count - executable_enhancement_count} |"
        ),
        (
            f"| Stratagems | {stratagem_count} | {executable_stratagem_count} | "
            f"0 | {stratagem_count - executable_stratagem_count} |"
        ),
        "",
        (
            f"Across army, detachment, Enhancement, and Stratagem records, "
            f"{engine_consumed_row_count} exact source rows currently have engine consumers.{scope}"
        ),
        "",
        (
            "**This is not a full-game support claim.** Roster legality, selected units, model "
            "geometry, mission scoring, network safety, and replay certification are separate "
            "Phase 17O capabilities. Query the selected game's `capability_manifest` before "
            "presenting a roster or matchup as playable or certified."
        ),
        "",
        "## Source",
        "",
    ]
    if is_ec:
        lines += [
            *ec_sources,
            "",
            "<details><summary>Historical source packages and rule changes</summary>",
            "",
            _source_comment(pdf_record),
        ]
    else:
        lines += [
            (
                "Official source PDF: "
                f"[{_markdown_text(pdf_record.pdf_filename)}]"
                f"(<../../data/raw/faction_packs/{pdf_record.pdf_filename}>)"
            ),
            "",
            f"Current generated source package: `{pdf_record.package_id}`",
        ]
    lines.extend(_july_source_update_markdown(faction_row.faction_id))
    if faction_row.faction_id == EMPERORS_CHILDREN_FACTION_ID:
        source_detachment_rows = {
            row.detachment_id: row
            for row in faction_detachments_2026_27.detachment_rows()
            if row.faction_id == EMPERORS_CHILDREN_FACTION_ID
        }
        lines.extend(
            emperors_children_faction_pack_review_markdown(
                detachment_rows=tuple(
                    (
                        row.detachment_id,
                        row.detachment,
                        source_detachment_rows[row.detachment_id].force_disposition_id,
                        source_detachment_rows[row.detachment_id].detachment_point_cost,
                        source_detachment_rows[row.detachment_id].is_new_for_eleventh,
                        _detachment_rule_is_supported(row),
                    )
                    for row in detachment_support_rows
                )
            )
        )
    else:
        lines.extend(
            _generic_faction_pack_review_markdown(
                faction_id=faction_row.faction_id,
                pdf_filename=pdf_record.pdf_filename,
                package_id=pdf_record.package_id,
            )
        )
    if faction_row.faction_id == EMPERORS_CHILDREN_FACTION_ID:
        lines.extend(("", "</details>", "", "<details><summary>Option inventories</summary>"))
        lines.extend(
            emperors_children_semantic_snapshot_markdown(
                detachment_rows=tuple(
                    (row.detachment, _detachment_rule_is_supported(row))
                    for row in detachment_support_rows
                ),
                enhancement_rows=tuple(
                    (
                        _required_text(row.detachment_name),
                        row.rule_name,
                        _coverage_row_is_engine_consumed(row),
                    )
                    for row in enhancement_rows
                ),
                stratagem_rows=tuple(
                    (
                        _required_text(row.detachment_name),
                        row.rule_name,
                        _coverage_row_is_engine_consumed(row),
                    )
                    for row in stratagem_rows
                ),
            )
        )
    elif faction_row.faction_id == AELDARI_FACTION_ID:
        lines.extend(
            aeldari_semantic_snapshot_markdown(
                detachment_rows=tuple(
                    (row.detachment, _detachment_rule_is_supported(row))
                    for row in detachment_support_rows
                ),
                enhancement_rows=tuple(
                    (
                        _required_text(row.detachment_name),
                        row.rule_name,
                        _coverage_row_is_engine_consumed(row),
                    )
                    for row in enhancement_rows
                ),
                stratagem_rows=tuple(
                    (
                        _required_text(row.detachment_name),
                        row.rule_name,
                        _coverage_row_is_engine_consumed(row),
                    )
                    for row in stratagem_rows
                ),
            )
        )
    else:
        lines.extend(
            _generic_semantic_snapshot_markdown(
                detachment_support_rows=detachment_support_rows,
                detachment_rule_rows=detachment_rule_rows,
                enhancement_rows=enhancement_rows,
                stratagem_rows=stratagem_rows,
                datasheet_support_rows=datasheet_support_rows,
            )
        )
    if is_ec:
        lines.extend(("", "</details>"))
    lines.extend(_faction_detachment_rule_support_markdown(detachment_support_rows))
    if is_ec:
        lines.extend(("", "<details><summary>Datasheets and historical audits</summary>"))
    if faction_row.faction_id in reviewed_faction_ids():
        lines.extend(("", "## Datasheet Source Review", ""))
        lines.extend(faction_pack_datasheet_review_markdown(faction_row.faction_id))
    else:
        lines.extend(
            _datasheet_source_review_unavailable_markdown(
                faction_name=faction_row.name,
                pdf_filename=pdf_record.pdf_filename,
            )
        )
    if faction_row.faction_id == AELDARI_FACTION_ID:
        lines.extend(aeldari_thirty_nine_k_pro_audit_markdown())
    elif faction_row.faction_id == EMPERORS_CHILDREN_FACTION_ID:
        review = faction_pack_datasheet_review(EMPERORS_CHILDREN_FACTION_ID)
        lines.extend(
            emperors_children_secondary_reference_audit_markdown(
                review_rows=tuple(
                    (row.datasheet_id, row.datasheet_name)
                    for row in review.rows
                    if row.datasheet_id is not None
                )
            )
        )
    else:
        lines.extend(_secondary_reference_audit_unavailable_markdown())
    lines.extend(
        _faction_datasheet_support_markdown(
            faction_row=faction_row,
            rows=datasheet_support_rows,
            ability_rows_by_id=ability_rows_by_id,
        )
    )
    runtime_only = _POST_SHOOT_RUNTIME_ONLY.get(faction_row.faction_id)
    if runtime_only is not None:
        lines.extend(
            (
                "",
                "### Selected datasheet runtime evidence",
                "",
                runtime_only + " The status lasts through the end of the opponent's next turn "
                "and modifies Move, Advance and Charge. Native tests exercised the rule with "
                "test-only geometry. Stock deployment still needs a representative height record.",
            )
        )
    if includes_maulerfiend_faction(maulerfiend_support, faction_row.faction_id):
        lines.extend(
            maulerfiend_cross_faction_support_markdown(
                maulerfiend_support,
                heading_level=3,
            )
        )
    lines.extend(
        faction_semantic_equivalence_markdown(
            semantic_audit,
            faction_id=faction_row.faction_id,
        )
    )
    if is_ec:
        lines.extend(("", "</details>"))
    lines.append("")
    return "\n".join(lines)


def _july_source_update_markdown(faction_id: str) -> list[str]:
    records = tuple(
        record
        for record in faction_source_promotion_2026_07.current_source_records()
        if record.faction_id == faction_id
    )
    if len(records) != 1:
        raise ValueError("Faction support document requires one current source record.")
    record = records[0]
    lines = [
        "",
        "## July 22, 2026 Source Status",
        "",
        f"Current source package: `{record.package_id}`.",
    ]
    if faction_id == faction_source_promotion_2026_07.DEATHWATCH_FACTION_ID:
        lines.extend(
            (
                "",
                (
                    "Games Workshop published no July successor for Deathwatch. "
                    "Its June package remains current source evidence."
                ),
            )
        )
        return lines
    reviews = tuple(
        review
        for review in july_faction_packs_2026_07.delta_ledger().pack_reviews
        if review.faction_id == faction_id
    )
    if len(reviews) != 1:
        raise ValueError("Faction support document requires one July review row.")
    lines.extend(
        (
            "",
            (
                "The structured July delta ledger records the following first-page "
                "review items. Load support and semantic execution remain separate claims."
            ),
            "",
            "| Review item | Disposition |",
            "| --- | --- |",
        )
    )
    for item in reviews[0].review_items:
        lines.append(f"| {_markdown_text(item.name)} | `{_markdown_text(item.disposition)}` |")
    return lines


def _generic_faction_pack_review_markdown(
    *,
    faction_id: str,
    pdf_filename: str,
    package_id: str,
) -> list[str]:
    lines = [
        "",
        "## Faction Pack Review",
        "",
        (
            f"The official `{pdf_filename}` source is recorded in structured package "
            f"`{package_id}`. This review reports source treatment only; executable semantics "
            "are reported separately below."
        ),
    ]
    if faction_id in reviewed_faction_ids():
        lines.extend(faction_pack_datasheet_snapshot_markdown(faction_id))
        return lines
    lines.extend(
        (
            "",
            "### Unit Datasheet Source Treatments",
            "",
            (
                "A separate predecessor-versus-Faction-Pack treatment manifest has not been "
                "published for this faction. Per-datasheet source bases remain explicit in the "
                "component coverage section; this summary does not claim an exhaustive source "
                "partition."
            ),
        )
    )
    return lines


def _generic_semantic_snapshot_markdown(
    *,
    detachment_support_rows: tuple[DetachmentRuleSupportRow, ...],
    detachment_rule_rows: tuple[Phase17ECoverageRow, ...],
    enhancement_rows: tuple[Phase17ECoverageRow, ...],
    stratagem_rows: tuple[Phase17ECoverageRow, ...],
    datasheet_support_rows: tuple[DatasheetSupportRow, ...],
) -> list[str]:
    implemented_detachments = tuple(
        row.detachment for row in detachment_support_rows if _detachment_rule_is_supported(row)
    )
    incomplete_detachments = tuple(
        row.detachment for row in detachment_support_rows if not _detachment_rule_is_supported(row)
    )
    lines = [
        "",
        "## Semantic Support Snapshot",
        "",
        (
            "This generated snapshot separates source presence from executable behavior. "
            "A rule appears in the executable column only when Phase17F evidence records a "
            "runtime consumer. Datasheet rows summarize component evidence, not selected-game "
            "playability or certification."
        ),
        "",
        "### Detachments",
        "",
        "| Implemented detachment rules | Still needs semantic support |",
        "| --- | --- |",
        (
            f"| {_markdown_line_list(implemented_detachments)} | "
            f"{_markdown_line_list(incomplete_detachments)} |"
        ),
    ]
    lines.extend(
        _exact_source_rows_snapshot_markdown(
            title="Detachment rules",
            rows=detachment_rule_rows,
        )
    )
    lines.extend(
        _exact_source_rows_snapshot_markdown(
            title="Enhancements",
            rows=enhancement_rows,
        )
    )
    lines.extend(
        _exact_source_rows_snapshot_markdown(
            title="Stratagems",
            rows=stratagem_rows,
        )
    )
    lines.extend(_generic_datasheet_snapshot_markdown(datasheet_support_rows))
    return lines


def _generic_datasheet_snapshot_markdown(
    rows: tuple[DatasheetSupportRow, ...],
) -> list[str]:
    lines = [
        "",
        "### Unit Datasheets",
        "",
        (
            "These are historical component-rollup categories rendered with human-facing "
            "labels. They do not replace the Phase 17O selected-game capability manifest."
        ),
        "",
        "| Component evidence | Datasheets |",
        "| --- | --- |",
    ]
    for status in DATASHEET_SUPPORT_OVERALL_ORDER:
        matching_names = tuple(
            _datasheet_label(row)
            for row in sorted(rows, key=lambda row: (row.datasheet_name.lower(), row.datasheet_id))
            if row.overall == status
        )
        lines.append(
            f"| {_markdown_text(_datasheet_rollup_label(status))} | "
            f"{_markdown_line_list(matching_names)} |"
        )
    return lines


def _datasheet_source_review_unavailable_markdown(
    *,
    faction_name: str,
    pdf_filename: str,
) -> list[str]:
    return [
        "",
        "## Datasheet Source Review",
        "",
        "### Source scope, provenance, and exclusions",
        "",
        (
            f"{_markdown_text(faction_name)} per-datasheet source bases are recorded directly "
            f"in the component tables derived from `{pdf_filename}`. A separate exhaustive "
            "predecessor/overlay partition artifact is not currently published, so this section "
            "does not claim that independent source-review gate."
        ),
    ]


def _secondary_reference_audit_unavailable_markdown() -> list[str]:
    return [
        "",
        "## Secondary-reference Audit",
        "",
        (
            "No versioned secondary-provider reconciliation is committed for this faction. "
            "This absence is explicit and makes no support claim; the hashed official source "
            "artifacts above remain authoritative."
        ),
    ]


def _engine_consumed_coverage_row_count(rows: Iterable[Phase17ECoverageRow]) -> int:
    return sum(1 for row in rows if _coverage_row_is_engine_consumed(row))


def _coverage_row_is_engine_consumed(row: Phase17ECoverageRow) -> bool:
    return (
        _coverage_row_execution_record(row).execution_status
        in _EXECUTABLE_PHASE17F_EXECUTION_STATUSES
    )


_EXECUTABLE_PHASE17F_EXECUTION_STATUSES = frozenset(
    (
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR,
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_NAMED_HANDLER,
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_RUNTIME_BINDING,
    )
)


@cache
def _phase17f_execution_records_by_descriptor_id() -> Mapping[
    str,
    faction_execution_2026_27.Phase17FExecutionRecord,
]:
    records_by_descriptor_id: dict[
        str,
        faction_execution_2026_27.Phase17FExecutionRecord,
    ] = {}
    for record in faction_execution_2026_27.execution_records():
        if record.coverage_descriptor_id in records_by_descriptor_id:
            raise ValueError(
                "Duplicate Phase17F execution evidence for coverage descriptor "
                f"{record.coverage_descriptor_id!r}."
            )
        records_by_descriptor_id[record.coverage_descriptor_id] = record
    return records_by_descriptor_id


def _coverage_row_execution_record(
    row: Phase17ECoverageRow,
) -> faction_execution_2026_27.Phase17FExecutionRecord:
    record = _phase17f_execution_records_by_descriptor_id().get(row.descriptor_id)
    if record is None:
        raise ValueError(
            "Coverage row is missing Phase17F execution evidence for descriptor "
            f"{row.descriptor_id!r}."
        )
    return record


def _faction_detachment_rule_support_markdown(
    rows: tuple[DetachmentRuleSupportRow, ...],
) -> list[str]:
    lines = [
        "",
        "## Detachment Rule Support",
        "",
        (
            "This table reports rule execution, not whether an entire detachment or army can "
            "finish a game. `Implemented` means the listed detachment-rule semantics have "
            "runtime evidence; `Partial` means some semantics remain blocked; `Source-only` "
            "means no executable detachment-rule semantics are claimed."
        ),
        "",
        "| Detachment | Rule status | Runtime evidence | Focused tests | What remains / notes |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(row.detachment),
                    f"**{_markdown_text(_detachment_rule_status_label(row))}**",
                    _markdown_text(row.engine),
                    _markdown_text(row.tests),
                    _markdown_text(row.notes),
                )
            )
            + " |"
        )
    return lines


def _chaos_daemons_support_markdown(
    pdf_record: faction_coverage_2026_27.Phase17EFactionPdfRecord,
    detachments: tuple[DetachmentRuleSupportRow, ...],
    enhancements: tuple[Phase17ECoverageRow, ...],
    stratagems: tuple[Phase17ECoverageRow, ...],
    leader_ids: frozenset[str],
) -> str:
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

    names = {
        "blood-legion": ("Murdercall", "Blood Tainted"),
        "cavalcade-of-chaos": ("Unholy Avalanche",),
        "daemonic-incursion": ("Warp Rifts",),
        "legion-of-excess": ("Beguiling Aura", "Seductive Gambit"),
        "lords-of-the-warp": ("Loci of Power",),
        "plague-legion": ("Melancholic Miasma",),
        "scintillating-legion": ("Fates in Flux",),
        "shadow-legion": ("Shadow Legion",),
        "warptide": ("Shudderblink",),
    }
    reviewed_names = (
        *CHAOS_DAEMONS_SUPPORTED_DETACHMENT_RULE_NAMES,
        *CHAOS_DAEMONS_UNSUPPORTED_DETACHMENT_RULE_NAMES,
    )
    if sorted(n.casefold() for n in reviewed_names) != sorted(
        n.casefold() for d in detachments for n in names[d.detachment_id]
    ):
        raise ValueError("Chaos Daemons detachment rules differ from the reviewed inventory.")
    status = {"Full": "Supported", "Partial": "Partial", "None": "Missing"}
    detachments_by_status: list[tuple[str, str, str]] = []
    rules: list[tuple[str, str, str]] = []
    for d in detachments:
        supported = status[d.overall]
        if d.detachment_id == "shadow-legion":
            # The earlier inventory grouped three headings under the detachment name.
            # The December stock roster now exercises the allied Deep Strike grant in play.
            rules.append((d.detachment, "Thralls of the First Prince", supported))
            rules.append((d.detachment, "Keywords", supported))
            rules.append((d.detachment, "First Prince of Chaos", supported))
        else:
            rules.extend((d.detachment, name, supported) for name in names[d.detachment_id])
        detachments_by_status.append(("", d.detachment, supported))

    def options(rows: tuple[Phase17ECoverageRow, ...]) -> list[tuple[str, str, str]]:
        return sorted(
            (
                _required_text(r.detachment_name),
                r.rule_name,
                "Supported" if _coverage_row_is_engine_consumed(r) else "Missing",
            )
            for r in rows
        )

    from warhammer40k_core.engine.catalog_descriptor_consumption import (
        catalog_descriptor_consumption_for,
    )

    # Native December coverage in test_december_deployment and test_december_handlers.
    # Do not infer coverage from descriptor registration alone. The December
    # Plaguebearer test exercises the v1008 phase boundary and strict comparison.
    checked_handlers = {
        "000001120:daemon-lord-of-tzeentch-aura",
        "000001129:tally-of-pestilence",
        "000001132:infected-outbreak",
        "000001133:mischief-makers",
        "000001464:altered-reality",
        "000001466:seed-the-garden-of-nurgle",
        "000002582:relentless-carnage",
    }
    catalog, _ = mfm_2026_12.roster_catalog("monster-mash")
    gaps = {
        d.datasheet_id: [
            a.name
            for a in d.abilities
            if a.support is CatalogAbilitySupport.UNSUPPORTED
            and (
                a.ability_id not in checked_handlers
                or catalog_descriptor_consumption_for(a) is None
            )
        ]
        for d in catalog.datasheets
    }
    for sheet in catalog.datasheets:
        if sheet.attachment_eligibilities and sheet.datasheet_id not in leader_ids:
            gaps[sheet.datasheet_id].append("Leader attachment")
    coverage = {
        "All consumed": "Supported",
        "IR parsed; host needed": "Partial",
        _CHAOS_DAEMONS_PROVISIONAL_NATIVE_STATUS: "Partial",
        "Unsupported IR": "Partial",
        "Bridge/catalog blocked": "Missing",
    }
    reviews = _chaos_daemons_datasheet_review_groups()
    reviewed_ids = {row.datasheet_id for group in reviews for row in group.rows}
    stock_ids = {sheet.datasheet_id for sheet in catalog.datasheets}
    outside_stock = sorted(
        row.datasheet
        for group in reviews
        for row in group.rows
        if row.datasheet_id not in stock_ids
    )
    allied_gaps = [
        f"- {sheet.name} \u2014 {', '.join(gaps[sheet.datasheet_id])}"
        for sheet in catalog.datasheets
        if sheet.datasheet_id not in reviewed_ids and gaps[sheet.datasheet_id]
    ]
    units = [
        (
            group.allegiance,
            row.datasheet,
            "Partial" if gaps.get(row.datasheet_id) else coverage[row.ir_coverage],
        )
        for group in reviews
        for row in sorted(group.rows, key=lambda r: r.datasheet)
    ]
    sections = (
        ("Detachments", "", detachments_by_status),
        ("Detachment rules", "Detachment", rules),
        ("Enhancements", "Detachment", options(enhancements)),
        ("Stratagems", "Detachment", options(stratagems)),
        ("Unit datasheets", "Allegiance", units),
    )
    lines = [
        "# Chaos Daemons support",
        "",
        f"Generated by `{GENERATED_BY_COMMAND}`.",
        _source_comment(pdf_record),
        "",
        "## At a glance",
        "",
        *_support_counts(sections),
    ]
    lines.extend(
        (
            "",
            "**Supported** covers the reviewed rules. **Partial** marks a gap or a limited test. "
            "**Missing** means no execution evidence. Detachment status covers its rules. "
            "Unit status covers abilities, with roster and geometry limits below.",
            "",
            "## Source",
            "",
            "[Chaos Daemons faction pack v1.3, 9 December 2026]"
            "(https://assets.warhammer-community.com/eng_09-12_warhammer_40000_faction_pack_"
            "chaos_daemons-rvibmnb3g1-t9nu1ouxda.pdf). "
            "The simulator uses App data v1008 and December MFM v1.7. "
            "Earlier rule tests are historical evidence until repeated against this pack.",
            "",
            f"The two December lists share {len(reviewed_ids & stock_ids)} Daemon profiles. "
            "The ability totals also include separate component reviews. The following units "
            "are outside the shared roster catalog and cannot be selected there.",
            "",
            ", ".join(outside_stock) + ".",
            "",
            "## Playing the December lists",
            "",
            "- Cavalcade Shadow Bloodthirster (1,995 points) and Monster Mash (1,990 points) "
            "can muster and deploy on Take and Hold vs Purge the Foe, layout 1. "
            "Full-game support remains unverified. Check the session's `capability_manifest`.",
            "- December Shadow Legion applies Penumbral Puppetry automatically. "
            "First Prince of Chaos grants Deep Strike to eligible Heretic Astartes allies. "
            "The Sorcerer arrival test keeps the ordinary 8-inch exclusion.",
            "- The foot Daemon Prince of Chaos triggers Prince of Darkness during normal "
            "shooting and Fire Overwatch. Unholy Vigour protects only its bearer for the phase.",
            "- The Great Unclean One can use Nurgle\u2019s Rot at the end of its Movement phase. "
            "A Doomsday bell kill can return a destroyed Plaguebearer even with Precision "
            "from Epic Challenge. A Bilesword kill cannot. The model uses a 130 mm base "
            "and the owner\u2019s provisional 105 mm height estimate.",
            "- The Changecaster and Fluxmaster can each lead Blue Horrors or Pink Horrors. "
            "A bodyguard can have only one of these leaders. "
            "The Changecaster grants Sustained Hits 1 to ranged weapons while leading. "
            "Storm of Mutating Sorcery requires the bearer to hit the selected Infantry unit.",
            "- Pink Horrors can give one model a Daemonic Icon and a different model an "
            "Instrument of Chaos. Each bearer grants its unit Leadership 6+ or +1 to Charge "
            "rolls respectively. Split replacements inherit neither item.",
            "- Rotigus can select a visible enemy within 24 inches at Fight start. Virulent "
            "Blessing adds Damage at allocation for Nurgle Legiones Daemonica attackers.",
            "- Heights are representative. Skullmaster uses 68 mm and both Daemonette profiles "
            "use 40 mm. Raised Icons have no separate height adjustment.",
            "- A separate 1,955-point test replaces the Bloodletters with an "
            "[Exalted Flamer](https://www.40k.app/1008/factions/chaos-daemons/units/"
            "exalted-flamer) leading Flamers. It uses the retained v995 component, "
            "a 75 x 42 mm oval and a provisional 50 mm height. "
            "Feculent Gnarlmaw uses a 120 \u00d7 90 mm oval and a 4-inch height.",
            "",
            "**December ability checks**",
            "",
            "Native tests exercise the Lord of Change ranged Strength bonus, Mischief Makers "
            "at fight selection and the optional Relentless Carnage roll at Fight end. "
            "These use registered handlers outside the parser.",
            "",
            "[Daemonettes](https://www.40k.app/1008/factions/chaos-daemons/units/daemonettes) "
            "lose Leadership 6+ or the Charge bonus when the corresponding bearer dies. "
            "[Sloppity Bilepiper](https://www.40k.app/1008/factions/chaos-daemons/units/"
            "sloppity-bilepiper) grants +1 Move and an optional Advance reroll while leading "
            "Plaguebearers. This focused test uses provisional heights outside the owner lists.",
            "",
            "[Epidemius](https://www.40k.app/1008/factions/chaos-daemons/units/epidemius) "
            "grants a 4+ invulnerable save while leading Plaguebearers. At the start of your "
            "Command phase, seven or more enemy models destroyed by your Nurgle Legiones "
            "Daemonica models earn 1CP and reset the whole tally. The simulator also resets "
            "the tally when the CP cap prevents the gain. This is a rules interpretation.",
            "",
            "The [Infernal Enrapturess](https://www.40k.app/1008/factions/chaos-daemons/"
            "units/infernal-enrapturess) can use Harmonic Alignment in your Command phase "
            "to return D3 destroyed Daemonettes while leading them. Discordant Disruption "
            'gives Hazardous to the Psychic weapons of enemy Psyker units within 12" of '
            "the Enrapturess herself.",
            "",
            "[Infected Outbreak](https://www.40k.app/1008/factions/chaos-daemons/units/"
            "plaguebearers) follows v1008 over pack page 78. Plaguebearers secure a controlled "
            "marker in range at the end of their Command phase. They retain it on a tie and "
            "lose it only when the opponent has greater control at the end of a phase.",
            "",
            "The [Fluxmaster](https://www.40k.app/1008/factions/chaos-daemons/units/"
            "fluxmaster) gives its unit Stealth and imposes a \u22121 penalty on melee Hit rolls "
            "against that unit. Altered Reality can change one of its own Hit rolls, Wound "
            "rolls or saving throws to an unmodified 6 once per battle round. Models it "
            "leads cannot use that replacement.",
            "",
            "At the end of your Movement phase, if [Horticulous Slimux]"
            "(https://www.40k.app/1008/factions/chaos-daemons/units/horticulous-slimux) "
            "is within one Area Terrain feature, Seed the Garden of Nurgle puts that feature "
            "in your Shadow of Chaos for the rest of the battle, even after Slimux leaves. "
            "Beast Handler allows Charge rerolls while he leads a unit. Once per battle "
            "his unit can use Heroic Intervention for 1 CP less, independently of another "
            "unit's use in the same phase.",
            "",
            "While [Syll'Esske](https://www.40k.app/1008/factions/chaos-daemons/units/"
            "syllesske) leads a unit, successful unmodified melee Wound rolls of 5+ "
            "score Critical Wounds. Delightful Agonies triggers only on the first destruction. "
            "At phase end a 2+ returns the model with full wounds outside enemy Engagement "
            "Range. A failed roll also spends the ability. Use the original pose if legal, "
            "otherwise choose the closest legal position on a supported surface.",
            "",
            "At 1\u20137 wounds Skarbrand adds two attacks to both the strike and sweep profiles "
            "of Slaughter and Carnage. Bellow of Endless Fury is unaffected. Healing to eight "
            "wounds ends the bonus. Putrid Appendages and the allied Sorcerer's focused "
            "Infernal Gaze apply Devastating Wounds on Critical Wounds. The ordinary gaze "
            "does not.",
            "",
            "[The Changeling](https://www.40k.app/1008/factions/chaos-daemons/units/"
            "the-changeling) uses Formless Horror to make attackers test for Battle-shock "
            "before selecting it as a target. Failure bars that attacker from targeting it for "
            "the rest of the phase. At the start of the opponent's "
            "Shooting phase, Mischief and Confusion requires a visible enemy within 12 inches "
            "if one is available. A roll of 2 to 5 gives that unit a -1 Hit penalty for the "
            "phase and a 6 prevents it from shooting.",
            "",
            *(
                f"- {d.name} \u2014 {', '.join(gaps[d.datasheet_id])}"
                for d in catalog.datasheets
                if d.datasheet_id in reviewed_ids and gaps[d.datasheet_id]
            ),
            "",
            "### Shadow Legion allies",
            "",
            "The 53 Daemons datasheets exclude allied Chaos Space Marines. "
            "The simulator uses [reference builds](../source_rules/shadow-legion/"
            "stock-envelope-v1.md) with provisional heights. Alternative equipment "
            "and independent Chaos Space Marines armies need separate qualification. "
            "The detachment rating covers stock builds. It does not certify replay after "
            "a rejected Warp Strike placement or the final Bodyguard cost choice.",
            "",
            "Outstanding allied evidence in the shared support report",
            "",
            *(allied_gaps or ["No outstanding allied entries."]),
        )
    )
    for title, heading, entries in sections:
        lines.extend(("", f"## {title}", "", *_support_status_table(heading, entries)))
    return "\n".join((*lines, ""))


def _exact_source_rows_snapshot_markdown(
    *,
    title: str,
    rows: tuple[Phase17ECoverageRow, ...],
) -> list[str]:
    lines = [
        "",
        f"### {title}",
        "",
        "| Detachment | Runtime executable | Still source-only / blocked |",
        "| --- | --- | --- |",
    ]
    if not rows:
        lines.append("| No exact source rows generated | None | None |")
        return lines
    for detachment_name in sorted({_required_text(row.detachment_name) for row in rows}):
        supported = tuple(
            sorted(
                row.rule_name
                for row in rows
                if (
                    row.detachment_name == detachment_name and _coverage_row_is_engine_consumed(row)
                )
            )
        )
        needs_support = tuple(
            sorted(
                row.rule_name
                for row in rows
                if (
                    row.detachment_name == detachment_name
                    and not _coverage_row_is_engine_consumed(row)
                )
            )
        )
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(detachment_name),
                    _markdown_line_list(supported),
                    _markdown_line_list(needs_support),
                )
            )
            + " |"
        )
    return lines


_CHAOS_DAEMONS_PROVISIONAL_NATIVE_STATUS = "IR parsed; provisional native execution"


def _faction_datasheet_support_markdown(
    *,
    faction_row: faction_detachments_2026_27.SourceFactionRow,
    rows: tuple[DatasheetSupportRow, ...],
    ability_rows_by_id: Mapping[str, AbilityCoverageRow],
) -> list[str]:
    sorted_rows = tuple(
        sorted(rows, key=lambda row: (row.datasheet_name.lower(), row.datasheet_id))
    )
    component_evidence_intro = (
        "This table reports component evidence generated from exact source text and "
        "structured catalog rows; it does not certify a unit or roster as playable."
    )
    lines = [
        "",
        "## Datasheet component coverage",
        "",
        (
            f"{component_evidence_intro} The machine artifact retains the historical `Full` "
            "and `Playable` rollup tokens for "
            "compatibility. On this page, `Component-complete` means complete "
            "catalog/model/wargear/geometry data, every known datasheet and wargear ability to "
            "parse into supported descriptors or RuleIR without diagnostics, and every parsed "
            "semantic to have an engine runtime consumer. `Structured; interaction gaps` means "
            "the exact text parses into supported structured semantics and core unit operation "
            "is available, but one or more runtime-consumption, faction, or detachment proofs "
            "remain incomplete. "
            "`Partial` means at least one known ability or interaction is descriptor-only, only "
            "partly parsed, or unsupported. `Catalog-only` means the unit is present but no "
            "semantic ability/runtime support is proven. `Blocked` means a known unsupported "
            "rule, missing geometry, missing wargear, or missing required source data prevents "
            "safe play."
        ),
        "",
    ]
    if faction_row.faction_id == AELDARI_FACTION_ID:
        lines.extend(
            aeldari_datasheet_support_markdown(
                support_rows_by_datasheet_id={row.datasheet_id: row for row in sorted_rows},
            )
        )
        return lines
    if faction_row.faction_id == EMPERORS_CHILDREN_FACTION_ID:
        review = faction_pack_datasheet_review(EMPERORS_CHILDREN_FACTION_ID)
        lines.extend(
            emperors_children_datasheet_support_markdown(
                review_rows=tuple(
                    (
                        row.datasheet_id,
                        row.datasheet_name,
                        row.treatment.value,
                        row.pdf_page_reference,
                    )
                    for row in review.rows
                    if row.datasheet_id is not None
                ),
                generated_support_datasheet_ids=frozenset(row.datasheet_id for row in sorted_rows),
            )
        )
        return lines
    lines.extend(
        (
            (
                "| Datasheet | Component rollup | Catalog | Models / geometry | Wargear | "
                "Weapon keywords | Datasheet abilities | Faction / detachment interactions | "
                "Tests / evidence | Notes |"
            ),
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        )
    )
    if not sorted_rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    f"No generated catalog datasheets for {_markdown_text(faction_row.name)}",
                    f"`{DATASHEET_SUPPORT_UNKNOWN}`",
                    DATASHEET_SUPPORT_UNKNOWN,
                    DATASHEET_SUPPORT_UNKNOWN,
                    DATASHEET_SUPPORT_UNKNOWN,
                    DATASHEET_SUPPORT_NONE,
                    DATASHEET_SUPPORT_NONE,
                    DATASHEET_SUPPORT_NONE,
                    "coverage artifact only",
                    (
                        "Generated catalog/support artifacts do not contain datasheet rows "
                        "for this faction."
                    ),
                )
            )
            + " |"
        )
        return lines
    for row in sorted_rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    _datasheet_label(row),
                    f"**{_markdown_text(_datasheet_rollup_label(row.overall))}**",
                    _markdown_text(row.catalog_status),
                    _markdown_text(row.model_geometry_status),
                    _markdown_text(row.wargear_status),
                    _markdown_text(row.weapon_keyword_status),
                    _markdown_text(row.datasheet_ability_status),
                    _markdown_text(_faction_interaction_cell(row)),
                    _markdown_text(row.tests_evidence),
                    _markdown_text(row.notes),
                )
            )
            + " |"
        )
    detail_rows = tuple(row for row in sorted_rows if row.overall != DATASHEET_SUPPORT_FULL)
    if not detail_rows:
        return lines
    lines.extend(
        (
            "",
            "### Datasheet Ability Details",
            "",
            (
                "| Datasheet | Ability | Source kind | Support stage | Semantic categories | "
                "Runtime consumers | Diagnostics |"
            ),
            "| --- | --- | --- | --- | --- | --- | --- |",
        )
    )
    for row in detail_rows:
        if not row.ability_coverage_row_ids:
            lines.append(
                "| "
                + " | ".join(
                    (
                        _datasheet_label(row),
                        "No AbilityCoverageRow",
                        "",
                        "",
                        "",
                        "",
                        "No generated ability coverage rows for this datasheet.",
                    )
                )
                + " |"
            )
            continue
        for coverage_row_id in row.ability_coverage_row_ids:
            coverage_row = _resolve_datasheet_ability_coverage(ability_rows_by_id, coverage_row_id)
            lines.append(
                "| "
                + " | ".join(
                    (
                        _datasheet_label(row),
                        _ability_detail_label(coverage_row),
                        f"`{_markdown_text(coverage_row.source_kind.value)}`",
                        f"`{_markdown_text(coverage_row.support_stage.value)}`",
                        _inline_code_list(coverage_row.semantic_categories),
                        _inline_code_list(coverage_row.runtime_consumer_ids),
                        _inline_code_list(coverage_row.diagnostic_reasons),
                    )
                )
                + " |"
            )
    return lines


def _chaos_daemons_datasheet_review_groups() -> tuple[ChaosDaemonsDatasheetReviewGroup, ...]:
    return (
        ChaosDaemonsDatasheetReviewGroup("Khorne", _chaos_daemons_khorne_review_rows()),
        ChaosDaemonsDatasheetReviewGroup("Tzeentch", _chaos_daemons_tzeentch_review_rows()),
        ChaosDaemonsDatasheetReviewGroup("Nurgle", _chaos_daemons_nurgle_review_rows()),
        ChaosDaemonsDatasheetReviewGroup("Slaanesh", _chaos_daemons_slaanesh_review_rows()),
        ChaosDaemonsDatasheetReviewGroup("Undivided", _chaos_daemons_undivided_review_rows()),
    )


def _chaos_daemons_khorne_review_rows() -> tuple[DatasheetGroupReviewRow, ...]:
    return (
        DatasheetGroupReviewRow(
            datasheet="Bloodcrushers",
            datasheet_id="000001115",
            source_basis=(
                "Exact-five reconciliation: official PDF pages 30-31; generator inputs "
                "pinned by hash."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Brass Stampede move-completed mortal wounds, The Shadow of "
                "Chaos, Daemonic Icon Leadership, and Instrument of Chaos charge modifier."
            ),
            semantics_needed="None.",
            catalog_blockers=(
                "Base datasheet excludes the detachment-granted SHADOW LEGION keyword. "
                "No known datasheet-level blockers."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Bloodletters",
            datasheet_id="000001114",
            source_basis=(
                "Historical PDF pages 28-29; complete maintained App page observed "
                "2026-11-04. Native base SHADOW LEGION is removed at the typed source "
                "boundary; the existing conditional detachment grant is preserved."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Daemonic Icon Leadership, and "
                "Instrument of Chaos charge modifier, plus Bane of Cowards Desperate "
                "Escape test and Battle-shocked roll modifier semantics, are consumed."
            ),
            semantics_needed=(
                "Native gameplay remains blocked: shared attack allocation rejects the "
                "source-correct Sv7/InSv5 profile before hits. The generic effective-save "
                "validator correction is separately queued; this source update does not fix it."
            ),
            catalog_blockers=(
                "Base keyword correction is source-qualified only. The native component "
                "catalog has no admitted detachment; full army muster and native lifecycle "
                "save/load/replay are not certified."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Bloodmaster",
            datasheet_id="000001455",
            source_basis="PDF pages 20-21; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Bloodmaster led-unit wound modifier, "
                "and A Gory Path Consolidate distance modifier are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="No known datasheet-level blockers.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Bloodthirster",
            datasheet_id="000002582",
            source_basis=(
                "Exact-five reconciliation: official PDF pages 16-17; generator inputs "
                "pinned by hash."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise descriptor evidence, The Shadow of Chaos, "
                "Daemon Lord of Khorne hit-roll aura, Greater Daemon of Khorne Shadow aura, "
                "and Relentless Carnage end-of-Fight mortal wounds are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers=(
                "Base datasheet excludes the detachment-granted SHADOW LEGION keyword. "
                "Official base size is retained, but representative height evidence remains "
                "NEEDS_REVIEW and blocks physical-play certification."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Flesh Hounds",
            datasheet_id="000001112",
            source_basis="PDF pages 32-33; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Hunters from the Warp reserve placement, The Shadow of Chaos, "
                "and Collar of Khorne Feel No Pain."
            ),
            semantics_needed="None.",
            catalog_blockers="No known datasheet-level blockers.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Karanak",
            datasheet_id="000001104",
            source_basis="PDF pages 26-27; supersedes Wahapedia and duplicate row 000004102.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Pack Leader Advance/Charge rerolls, Prey of the Blood God "
                "tracked-target rerolls/reselect, The Shadow of Chaos, and Brass Collar of "
                "Bloody Vengeance Feel No Pain."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Rendmaster On Blood Throne",
            datasheet_id="000001111",
            source_basis="PDF pages 24-25; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Champion Slayer wound rerolls and lost-wound restoration, "
                "The Shadow of Chaos, and Blood Throne visible selected-target Strength, "
                "Armour Penetration, and Damage attack characteristic modifiers are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="No known datasheet-level blockers.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Skarbrand",
            datasheet_id="000001105",
            source_basis="PDF pages 14-15; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise descriptor evidence, Murderlust Advance-and-Charge, "
                "The Shadow of Chaos, Greater Daemon of Khorne Shadow aura, and Rage Embodied "
                "melee Attacks aura are consumed. Both Slaughter and Carnage profiles gain "
                "two attacks at 1\u20137 wounds."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Skull Altar",
            datasheet_id="000001588",
            source_basis="PDF pages 36-37; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Infiltrators, The Shadow of Chaos, Shadow of Khorne Battle-shock test "
                "re-roll permission, and Fortification cover, target-permission, "
                "hit-roll, and Desperate Escape exception semantics are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers=(
                "No-equipment/no-option source rows are normalized; Skull Altar height "
                "was reviewed from internet sources, with a community 6.5-inch measurement "
                "and Battle Foam's 4.5-inch tray evidence for storage orientation. No known "
                "datasheet-level blockers remain."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Skull Cannon",
            datasheet_id="000001116",
            source_basis="PDF pages 34-35; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, and Skulls of the Fallen post-shoot "
                "hit-target forced Battle-shock are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="No known datasheet-level blockers.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Skullmaster",
            datasheet_id="000001456",
            source_basis="PDF pages 22-23; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Skullmaster's Fury charge-end led-unit "
                "Juggernaut's bladed horns Devastating Wounds grant, and Devastating Charge "
                "charge-end forced Battle-shock are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="No known datasheet-level blockers.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Skulltaker",
            datasheet_id="000001106",
            source_basis="PDF pages 18-19; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Lord of Decapitations Devastating Wounds grant, and The Shadow "
                "of Chaos, plus Skulls for Khorne Character hit/wound rerolls and destroyed "
                "Character CP gain, are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="No known datasheet-level blockers.",
        ),
    )


def _chaos_daemons_tzeentch_review_rows() -> tuple[DatasheetGroupReviewRow, ...]:
    return (
        DatasheetGroupReviewRow(
            datasheet="Blue Horrors",
            datasheet_id="000002583",
            source_basis=(
                "December App v1008, Blue Horrors, datasheet 000002583. "
                "PDF pages 52-53; supersedes Wahapedia."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Infiltrators, The Shadow of Chaos, and Sullen Malevolence "
                "Leadership modifier semantics are structured paths. "
                f"{CHAOS_DAEMONS_SPLIT_SUPPORTED_SEMANTICS}."
                " Exploding Horrors resolves sacrifice and mortal wounds."
            ),
            semantics_needed="None.",
            catalog_blockers="No known Split catalog blockers.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Burning Chariot",
            datasheet_id="000001128",
            source_basis="PDF pages 62-63; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, and Eldritch Flames post-shoot Benefit "
                "of Cover denial are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Changecaster",
            datasheet_id="000001462",
            source_basis="App v1008 and December pack pages 50-51.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, a led unit\u2019s ranged Sustained Hits 1 "
                "and the bearer\u2019s post-shoot Infantry Battle-shock selection."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains provisional.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Exalted Flamer",
            datasheet_id="000001126",
            source_basis="App v1008 and December pack pages 58-59.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Flames of Change chooses a qualifying bearer-hit target in ordinary Shooting, "
                "rolls on a 4+, and applies the aflame Move, Advance and Charge penalties. "
                "Manifestation of Destruction enforces both Warlord and Enhancement restrictions. "
                "Blazing Warpfire allows the advanced attached formation to shoot using "
                "Assault. The unled source cannot do so. Deep Strike and The Shadow of Chaos "
                "are structured."
            ),
            semantics_needed="None for the listed datasheet clauses.",
            catalog_blockers=(
                "The versioned Monster Mash Exalted package uses the official 75 x 42 mm oval "
                "and an unverified 50 mm height. Strict native mustering, deployment of the "
                "attached formation, restore and replay used this provisional record."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Fateskimmer",
            datasheet_id="000001463",
            source_basis="PDF pages 44-45; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Fateskimmer melee Lethal Hits grant, "
                "and Rider of Immaterial Winds turn-end reserves semantics are structured "
                "paths."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Flamers",
            datasheet_id="000001125",
            source_basis="PDF pages 56-57; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, and Bounding Leaps Fall Back and shoot "
                "semantics are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers=(
                "The existing Monster Mash provisional geometry covers the Flamer and "
                "Pyrocaster profiles and is retained by the Exalted roster variant."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Fluxmaster",
            datasheet_id="000001464",
            source_basis="December App v1008, Fluxmaster, datasheet 000001464.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, unit Stealth and the melee Hit penalty "
                "apply. Altered Reality changes one of this model's Hit rolls, Wound rolls "
                "or saving throws to an unmodified 6 once per battle round."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Kairos Fateweaver",
            datasheet_id="000001117",
            source_basis="December App v1008, Kairos Fateweaver, datasheet 000001117.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D6, The Shadow of Chaos, Greater Daemon of "
                "Tzeentch Shadow aura, Strategic Commander, Tactical Leader and "
                "One Head Looks Back non-cumulative Stratagem-cost increase are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="No known datasheet-level blockers.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Lord of Change",
            datasheet_id="000001120",
            source_basis=(
                "Exact-five reconciliation: official PDF pages 40-41; generator inputs "
                "pinned by hash."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D6, The Shadow of Chaos, Master of Magicks "
                "named weapon ability choice semantics, Greater Daemon of Tzeentch Shadow "
                "aura, and Daemon Lord of Tzeentch ranged Strength aura are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers=(
                "Base datasheet excludes the detachment-granted SHADOW LEGION keyword. "
                "Official base size is retained, but representative height evidence remains "
                "NEEDS_REVIEW and blocks physical-play certification."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Pink Horrors",
            datasheet_id="000002584",
            source_basis="December App v1008, Pink Horrors, datasheet 000002584.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Daemonic Icon Leadership, and "
                "Instrument of Chaos charge modifier semantics are structured paths. "
                f"{CHAOS_DAEMONS_SPLIT_SUPPORTED_SEMANTICS}."
            ),
            semantics_needed="None.",
            catalog_blockers="No known Split catalog blockers.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Screamers",
            datasheet_id="000001127",
            source_basis="PDF pages 60-61; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, and Slashing Dive are consumed. "
                "Slashing Dive uses the accepted Normal Move PathWitness."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height is available in the movement fixture.",
        ),
        DatasheetGroupReviewRow(
            datasheet="The Blue Scribes",
            datasheet_id="000001119",
            source_basis=(
                "December App v1008, The Blue Scribes, datasheet 000001119. "
                "PDF pages 48-49; supersedes Wahapedia."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Lone Operative, The Shadow of Chaos, and Psychic wound-roll "
                "modifier semantics are structured paths."
                " Sorcerous Barrages resolves variable mortal wounds."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="The Changeling",
            datasheet_id="000001118",
            source_basis="December App v1008, The Changeling, datasheet 000001118.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Lone Operative, Stealth, The Shadow of Chaos, Formless Horror "
                "before commitment and the Shooting-phase effects of Mischief and Confusion."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
    )


def _chaos_daemons_nurgle_review_rows() -> tuple[DatasheetGroupReviewRow, ...]:
    return (
        DatasheetGroupReviewRow(
            datasheet="Beasts of Nurgle",
            datasheet_id="000001134",
            source_basis="PDF pages 82-83; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                'Deadly Demise 1, Deep Strike, Scouts 6", and The Shadow of Chaos are '
                "known structured paths. Putrid Appendages has Devastating Wounds. "
                "Grotesque Regeneration restores the living model's "
                "lost wounds at the end of each phase through shared catalog RuleIR."
            ),
            semantics_needed="None for the listed rules.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Epidemius",
            datasheet_id="000001129",
            source_basis="App v1008 and December pack pages 72-73.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Leader, The Shadow of Chaos and the Balesword with Lethal Hits. "
                "Blessed by the Plague God grants a 4+ invulnerable save while leading. "
                "Tally of Pestilence counts qualifying model kills and resets at the owner's "
                "Command start on seven or more, subject to the CP gain cap."
            ),
            semantics_needed="None for the listed rules.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Feculent Gnarlmaw",
            datasheet_id="000001470",
            source_basis=(
                "July and September (v1.2) official faction packs, pages 86-87. "
                "The official pack supersedes Wahapedia."
            ),
            ir_coverage=_CHAOS_DAEMONS_PROVISIONAL_NATIVE_STATUS,
            supported_semantics=(
                "Native development catalog supports order-of-battle selection and "
                "Infiltrators deployment. Shroud of Flies uses the shared Stealth aura. "
                "Fortification uses the shared targeting, Hit-roll and Fall Back exceptions. "
                "Diseased Cover uses the existing Ballistic Skill cover modifier before the Hit "
                "roll when the same admitted Gnarlmaw screens every recipient reachable in the "
                "current pool from at least one model in the attacking unit. The projection "
                "uses live wounds and allocation history. It includes reachable later tiers "
                "and the follow-on groups after a legal Precision choice. Ordinary cover remains "
                "non-stacking, Ignores Cover applies, and saves receive no cover bonus."
            ),
            semantics_needed=(
                "Andrzej approved this development convention "
                "(Sentinel_ddba1a381e908191b7c48fa763eab182) "
                "for the Gnarlmaw's allocation-time wording. It carries no official errata or "
                "full certification. The existing allocation trace can record a model ID as "
                "`industrial_structures`; independently qualifying terrain takes precedence there."
            ),
            catalog_blockers=(
                "Andrzej's owner-approved 120 x 90 mm oval and 4.0-inch (101.6 mm) "
                "height represent the base-less Hull for native development gameplay. "
                "[Provisional geometry evidence]"
                "(../../data/source_audits/feculent_gnarlmaw_2026_11/geometry.json) "
                "confers no official base "
                "size, physical measurement, or physical-play certification."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Great Unclean One",
            datasheet_id="000001130",
            source_basis="App v1008 and December pack pages 66-67.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D6, Feel No Pain 6+, Strategic Commander, "
                "The Shadow of Chaos, the Nurgle Shadow and Toughness auras, Nurgle\u2019s Rot, "
                "the damaged hit penalty and weapon-specific Reverberating Summons."
            ),
            semantics_needed="None.",
            catalog_blockers="The 105 mm simulation height is an owner estimate.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Horticulous Slimux",
            datasheet_id="000001466",
            source_basis="December App v1008, Horticulous Slimux, datasheet 000001466.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Beast Handler charge rerolls while leading "
                "and the once-per-battle Heroic Intervention discount and extra use apply. "
                "Seed the Garden of Nurgle extends Shadow to the area at Movement end "
                "for the rest of the battle."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Nurglings",
            datasheet_id="000001133",
            source_basis="PDF pages 80-81; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Infiltrators, The Shadow of Chaos, and Mischief Makers melee "
                "hit modifier engagement-range aura are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Plague Drones",
            datasheet_id="000001135",
            source_basis="PDF pages 84-85; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Daemonic Icon Leadership, and "
                "Instrument of Chaos charge modifier semantics, plus Death's Heads "
                "post-shoot tracked target and friendly Nurgle Daemons wound reroll "
                "semantics, are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Plaguebearers",
            datasheet_id="000001132",
            source_basis=(
                "Exact-five reconciliation: official PDF pages 78-79; generator inputs "
                "pinned by hash."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Daemonic Icon Leadership, and "
                "Instrument of Chaos charge modifier semantics are consumed. Infected Outbreak "
                "uses the v1008 strict comparison at phase end, including after moving away."
            ),
            semantics_needed="None.",
            catalog_blockers=(
                "Base datasheet excludes the detachment-granted SHADOW LEGION keyword. "
                "Official base sizes are retained, but both the regular Plaguebearer and "
                "Plagueridden representative heights remain NEEDS_REVIEW and block "
                "physical-play certification."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Poxbringer",
            datasheet_id="000001467",
            source_basis="PDF pages 68-69; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Feel No Pain 5+, critical hits on a successful unmodified "
                "5+ while leading and the Feculent Despair Battle-shock aura are structured."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Rotigus",
            datasheet_id="000001465",
            source_basis="PDF pages 64-65; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D6, Feel No Pain 6+, The Shadow of Chaos, and "
                "Virulent Blessing damage modifier semantics, Greater Daemon of Nurgle Shadow "
                "aura, Deluge Move/OC aura, and targeted damage bonus semantics are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Sloppity Bilepiper",
            datasheet_id="000001468",
            source_basis="App v1008 and December pack pages 74-75.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Jolly Gutpipes grants the attached formation +1 Move and an optional Advance "
                "reroll. Nearby unled units get neither. A native Charge-to-Fight fixture "
                "exercises Disease of Mirth on either turn with an attached bearer. Each enemy "
                "rules unit within 6 inches of a living bearer takes one test per Aura, excluding "
                "Monster and Vehicle units."
            ),
            semantics_needed="None for the reviewed abilities.",
            catalog_blockers=(
                "Representative height and generated stock roster admission require separate "
                "evidence. The native fixture uses test-only heights."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Spoilpox Scrivener",
            datasheet_id="000001469",
            source_basis="PDF pages 70-71; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, melee Sustained Hits 1 grant, and "
                "led-model OC modifier semantics are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
    )


def _chaos_daemons_slaanesh_review_rows() -> tuple[DatasheetGroupReviewRow, ...]:
    return (
        DatasheetGroupReviewRow(
            datasheet="Contorted Epitome",
            datasheet_id="000001647",
            source_basis=(
                "December App v1008, Contorted Epitome, datasheet 000001647. "
                "PDF pages 98-99; supersedes Wahapedia."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Fights First, The Shadow of Chaos, and Swallow Energy Feel "
                "No Pain semantics are structured paths."
                " Horrible Fascination resolves disruption and backlash."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Daemonettes",
            datasheet_id="000001142",
            source_basis="App v1008 and December pack pages 106-107.",
            ir_coverage="All consumed",
            supported_semantics=(
                "A focused Charge-to-Fight fixture exercises Horrifying Beauty on either turn. "
                "Each distinct engaged enemy takes one Battle-shock test, with -1 to the roll "
                "only below half strength. December setup offers Deep Strike. Fights First "
                "follows the test. Distinct surviving Icon and Instrument bearers grant "
                "Leadership 6+ and +1 to Charge rolls respectively."
            ),
            semantics_needed="None for the reviewed abilities.",
            catalog_blockers=(
                "The ability fixture uses test-only heights. Monster Mash uses "
                "provisional profile heights for December deployment."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Fiends",
            datasheet_id="000001143",
            source_basis="PDF pages 108-109; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, and Soporific Musk Desperate Escape "
                "test and modifier semantics are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Hellflayers",
            datasheet_id="000001144",
            source_basis=(
                "PDF pages 102-103; supersedes Wahapedia and excludes singular row 000004101."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, and charge-completed melee Strength and "
                "Damage modifier semantics are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Infernal Enrapturess",
            datasheet_id="000001589",
            source_basis="40k.app v1008 and December pack pages 92-93.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Fights First, Leader, The Shadow of Chaos, Harmonic Alignment, "
                "Discordant Disruption, both Heartstring lyre profiles and Ravaging claws."
            ),
            semantics_needed="None for the listed rules.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Keeper of Secrets",
            datasheet_id="000001137",
            source_basis="PDF pages 90-91; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D6, The Shadow of Chaos, Mesmerising Form hit "
                "modifier, Shining Aegis save semantics, Greater Daemon of Slaanesh Shadow "
                "aura, and Daemon Lord of Slaanesh AP aura are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="No known catalog blocker.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Seekers",
            datasheet_id="000001145",
            source_basis="PDF pages 110-111; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                'Deep Strike, Scouts 9", The Shadow of Chaos, Unholy Speed Advance/Charge '
                "rerolls, Daemonic Icon Leadership, and Instrument of Chaos charge modifier."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Shalaxi Helbane",
            datasheet_id="000001648",
            source_basis="PDF pages 88-89; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D6, The Shadow of Chaos, No Prey Can Evade "
                "Advance/Charge rerolls, Monarch of the Hunt quarry rerolls, and Greater "
                "Daemon of Slaanesh Shadow aura are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Syll'esske",
            datasheet_id="000001649",
            source_basis="December App v1008, Syll'Esske, datasheet 000001649.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, Prince of Slaanesh on successful melee "
                "Wound rolls while leading, and the closest legal phase-end return on first death."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="The Masque of Slaanesh",
            datasheet_id="000001136",
            source_basis="PDF pages 94-95; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Fights First, Lone Operative, The Shadow of Chaos, and "
                "Dazzling Acrobatics charge-after-Advance/Fall Back semantics are "
                "structured paths; Eternal Dance fight-start selected-enemy wound modifier "
                "semantics are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Tormentbringer",
            datasheet_id="000004100",
            source_basis=(
                "December App v1008, Tormentbringer, datasheet 000004100. "
                "PDF pages 100-101; supersedes Wahapedia and older chariot row 000001141."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, The Shadow of Chaos, and Tormentbringer melee Sustained Hits "
                "1 aura grant semantics are structured paths."
                " Hysterical Frenzy allows eligible models to fight on death."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Tranceweaver",
            datasheet_id="000001138",
            source_basis="PDF pages 104-105; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Fights First, The Shadow of Chaos, and hit-reroll semantics "
                "are consumed, including objective-range conditional full hit rerolls, "
                "and Symphony of Pain battle-shocked target semantics."
            ),
            semantics_needed="None.",
            catalog_blockers="Representative height remains unreviewed outside this report.",
        ),
    )


def _chaos_daemons_undivided_review_rows() -> tuple[DatasheetGroupReviewRow, ...]:
    return (
        DatasheetGroupReviewRow(
            datasheet="Be'lakor",
            datasheet_id="000001148",
            source_basis=(
                "Historical exact-five PDF reconciliation pages 112-113; complete "
                "maintained App page observed 2026-11-04 now also corrects native "
                "DAMAGED 1-7 and removes unconditional SHADOW LEGION. Native attack "
                "regressions retain the legal Psychic modifier-ignore decision."
            ),
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D6, Stealth, The Shadow of Chaos, The Dark "
                "Master Shadow aura, Shadow Form source-backed battle-round choice, "
                "Wreathed in Shadows target restriction, Pall of Despair Battle-shock "
                "forced-test/healing hooks, Shadow Lord hit-reroll aura, and Supreme "
                "Commander mustering are consumed."
            ),
            semantics_needed="None.",
            catalog_blockers=(
                "Current-source DAMAGED 1-7 is enforced; the base datasheet excludes the "
                "detachment-granted SHADOW LEGION keyword. Reviewed representative height "
                "is included in the July roster catalog. Native selected-pool attacks and "
                "component JSON restoration do not certify full native army muster, ability "
                "lifecycles or facade replay: the native catalog has no admitted detachment."
            ),
        ),
        DatasheetGroupReviewRow(
            datasheet="Daemon Prince of Chaos",
            datasheet_id="000001149",
            source_basis="App v1008 and December pack pages 116-117.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D3, The Shadow of Chaos, Daemonic Lord target "
                "restriction, Prince of Darkness during ordinary and reaction shooting, "
                "Daemonic Allegiance mustering and characteristic and weapon modifiers, "
                "and Unholy Vigour\u2019s once-per-battle invulnerable save for one phase."
            ),
            semantics_needed="None.",
            catalog_blockers="No known catalog blocker.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Daemon Prince of Chaos with Wings",
            datasheet_id="000002758",
            source_basis="PDF pages 118-119; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D3, The Shadow of Chaos, Malefic Destruction "
                "Attacks modifier, mandatory Harbinger of Death named-weapon ability choice, "
                "and Daemonic Allegiance mustering and characteristic/weapon modifiers are "
                "consumed by generic IR."
            ),
            semantics_needed="None.",
            catalog_blockers="No known catalog blocker.",
        ),
        DatasheetGroupReviewRow(
            datasheet="Soul Grinder",
            datasheet_id="000001151",
            source_basis="PDF pages 114-115; supersedes Wahapedia.",
            ir_coverage="All consumed",
            supported_semantics=(
                "Deep Strike, Deadly Demise D3, The Shadow of Chaos, and the "
                "warpsword-to-warpclaw replacement option are known structured paths. "
                "Daemonic Allegiance mustering/equipment choice and Scuttling Walker "
                "model-group movement transit are consumed by generic engine paths."
            ),
            semantics_needed="None.",
            catalog_blockers="No known catalog blocker.",
        ),
    )


def _datasheet_label(row: DatasheetSupportRow) -> str:
    return f"{_markdown_text(row.datasheet_name)} (`{_markdown_text(row.datasheet_id)}`)"


def _resolve_datasheet_ability_coverage(
    ability_rows_by_id: Mapping[str, AbilityCoverageRow], coverage_row_id: str
) -> AbilityCoverageRow:
    coverage_row = ability_rows_by_id.get(coverage_row_id)
    if coverage_row is None:
        raise ValueError("Datasheet support detail row references unknown ability coverage.")
    return coverage_row


def _ability_detail_label(row: AbilityCoverageRow) -> str:
    return f"{_markdown_text(row.ability_name)} (`{_markdown_text(row.ability_id)}`)"


def _faction_interaction_cell(row: DatasheetSupportRow) -> str:
    if row.faction_interaction_status == DATASHEET_SUPPORT_NONE:
        return DATASHEET_SUPPORT_NONE
    if not row.detachment_ids:
        return row.faction_interaction_status
    return (
        f"{row.faction_interaction_status}; implemented detachment rules "
        f"{len(row.supported_detachment_ids)}/{len(row.detachment_ids)} "
        f"({_inline_code_list(row.supported_detachment_ids)})"
    )


def _datasheet_rollup_label(status: str) -> str:
    if status == DATASHEET_SUPPORT_FULL:
        return "Component-complete"
    if status == DATASHEET_SUPPORT_PLAYABLE:
        return "Structured; interaction gaps"
    return status


def _faction_detachment_rule_coverage_rows_markdown(
    rows: tuple[Phase17ECoverageRow, ...],
) -> list[str]:
    lines = [
        "",
        "## Detachment Rule Coverage Rows",
        "",
        (
            "These rows expose the underlying Phase17E source coverage and handler IDs. "
            "`generic_supported` is emitted only when the generator can build supported "
            "RuleIR from the exact rule text without unsupported diagnostics. Parsing and "
            "runtime execution remain separate: a row is fully complete only when its "
            "execution status is executable and it records runtime consumers. Use the support "
            "table above for the gameplay-support summary."
        ),
        "",
        (
            "| Detachment | Rule | Coverage row | Source support | Execution status | "
            "Handler / block | Runtime consumers | Source IDs |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(_required_text(row.detachment_name)),
                    _markdown_text(row.rule_name),
                    f"`{_markdown_text(row.descriptor_id)}`",
                    _coverage_status_text(row),
                    _coverage_execution_status_text(row),
                    _handler_or_block_text(row),
                    _inline_code_list(row.runtime_consumer_ids),
                    _inline_code_list(row.source_ids),
                )
            )
            + " |"
        )
    return lines


def _faction_pdf_record(faction_id: str) -> faction_coverage_2026_27.Phase17EFactionPdfRecord:
    for record in faction_coverage_2026_27.faction_pdf_records():
        if record.faction_id == faction_id:
            return record
    raise ValueError("Faction support Markdown row is missing PDF source coverage.")


def _faction_exact_rule_rows_markdown(
    title: str,
    rows: tuple[Phase17ECoverageRow, ...],
) -> list[str]:
    lines = [
        "",
        f"## {title}",
        "",
        (
            "`generic_supported` means the generator parsed the exact source text into "
            "supported RuleIR without unsupported diagnostics. That is IR coverage, not by "
            "itself complete gameplay support. A row is fully complete only when the separate "
            "execution status is executable and runtime consumers are recorded."
        ),
        "",
        (
            "| Detachment | Rule | Rule ID | Timing | Category | Source support | "
            "Execution status | Handler / block | Runtime consumers | Source IDs |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    if not rows:
        lines.append("| No exact source rows generated yet |  |  |  |  |  |  |  |  |  |")
        return lines
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(_required_text(row.detachment_name)),
                    _markdown_text(row.rule_name),
                    f"`{_markdown_text(_required_text(row.rule_id))}`",
                    _markdown_text(_required_text(row.timing_descriptor)),
                    _markdown_text(_required_text(row.rule_category)),
                    _coverage_status_text(row),
                    _coverage_execution_status_text(row),
                    _handler_or_block_text(row),
                    _inline_code_list(row.runtime_consumer_ids),
                    _inline_code_list(row.source_ids),
                )
            )
            + " |"
        )
    return lines


def _coverage_rows_for_kind(
    rows: tuple[Phase17ECoverageRow, ...],
    kind: Phase17ECoverageKind,
) -> tuple[Phase17ECoverageRow, ...]:
    return tuple(sorted((row for row in rows if row.coverage_kind is kind), key=_coverage_sort_key))


def _coverage_sort_key(row: Phase17ECoverageRow) -> tuple[str, str, str]:
    return (
        "" if row.detachment_id is None else row.detachment_id,
        row.rule_name.lower(),
        row.descriptor_id,
    )


def _coverage_status_text(row: Phase17ECoverageRow) -> str:
    if row.runtime_support_status is None:
        return f"`{row.status.value}`"
    return f"`{row.status.value}` / `{row.runtime_support_status.value}`"


def _coverage_execution_status_text(row: Phase17ECoverageRow) -> str:
    return f"`{_coverage_row_execution_record(row).execution_status.value}`"


def _handler_or_block_text(row: Phase17ECoverageRow) -> str:
    if row.handler_id is not None:
        return f"`{_markdown_text(row.handler_id)}`"
    if row.unsupported_reason is not None:
        return f"`{row.unsupported_reason.value}`"
    execution_record = _coverage_row_execution_record(row)
    if execution_record.block_reason is not None:
        return f"`{execution_record.block_reason.value}`"
    return ""


def _required_text(value: str | None) -> str:
    if value is None:
        raise ValueError("Faction support Markdown row is missing required text.")
    return value


def _runtime_hook_inventory_markdown(
    category_rows: list[AbilityCoverageCategoryRowPayload],
    *,
    ability_rows: list[AbilityCoverageRowPayload] | None = None,
) -> list[str]:
    lines = [
        "",
        "## Runtime Hook Inventory",
        "",
        (
            "This bottom inventory lists the hook, modifier, effect, handler, and runtime "
            "consumer IDs currently surfaced by generated ability rows, Core Stratagem "
            "records, or registered runtime-content contributions. Pregame mustering/list "
            "construction enforcement is reported in the Mustering / List Construction "
            "Support section instead of this phase/query inventory."
        ),
        "",
        "| Hook / consumer | Abilities / rules |",
        "| --- | --- |",
    ]
    for row in _runtime_hook_inventory_rows(category_rows, ability_rows=ability_rows):
        lines.append(
            "| "
            + " | ".join(
                (
                    f"`{_markdown_text(row.hook_id)}`",
                    _hook_ability_or_rule_labels_text(row.ability_or_rule_labels),
                )
            )
            + " |"
        )
    return lines


def _runtime_hook_inventory_rows(
    category_rows: list[AbilityCoverageCategoryRowPayload],
    *,
    ability_rows: list[AbilityCoverageRowPayload] | None = None,
) -> tuple[RuntimeHookInventoryRow, ...]:
    inventory: dict[str, set[str]] = {}
    for hook_id in catalog_rule_ir_registered_hook_ids():
        inventory.setdefault(hook_id, set())
    if ability_rows is None:
        for category_row in category_rows:
            for consumer_id in category_row["runtime_consumer_ids"]:
                for label in _category_runtime_consumer_labels(
                    category_row,
                    consumer_id=consumer_id,
                ):
                    _add_inventory_entry(inventory, hook_id=consumer_id, label=label)
    else:
        for ability_row in ability_rows:
            for consumer_id in ability_row["runtime_consumer_ids"]:
                label = _RUNTIME_ID_LABEL_OVERRIDES.get(consumer_id, ability_row["ability_name"])
                _add_inventory_entry(
                    inventory,
                    hook_id=consumer_id,
                    label=label,
                )

    labels_by_id = _runtime_content_labels_by_id()
    for record in eleventh_edition_core_stratagem_catalog_records():
        _add_inventory_entry(
            inventory,
            hook_id=record.definition.handler_id,
            label=record.definition.name,
        )
    for contribution in _runtime_content_contributions():
        _add_runtime_content_inventory_entries(
            inventory=inventory,
            contribution=contribution,
            labels_by_id=labels_by_id,
        )

    return tuple(
        RuntimeHookInventoryRow(
            hook_id=hook_id,
            ability_or_rule_labels=tuple(sorted(labels)),
        )
        for hook_id, labels in sorted(inventory.items())
    )


def _category_runtime_consumer_labels(
    row: AbilityCoverageCategoryRowPayload,
    *,
    consumer_id: str,
) -> tuple[str, ...]:
    label_override = _RUNTIME_ID_LABEL_OVERRIDES.get(consumer_id)
    if label_override is not None:
        return (label_override,)
    ability_names = tuple(row["ability_names"])
    if ability_names:
        return ability_names
    return (row["category_name"],)


def _runtime_content_labels_by_id() -> dict[str, set[str]]:
    labels_by_id: dict[str, set[str]] = {}
    for contribution in _runtime_content_contributions():
        for ability_record in contribution.ability_records:
            _add_inventory_entry(
                labels_by_id,
                hook_id=ability_record.definition.handler_id,
                label=ability_record.definition.name,
            )
        for stratagem_record in contribution.stratagem_records:
            _add_inventory_entry(
                labels_by_id,
                hook_id=stratagem_record.definition.handler_id,
                label=stratagem_record.definition.name,
            )
        for binding in contribution.enhancement_effect_bindings:
            _add_inventory_entry(
                labels_by_id,
                hook_id=binding.effect_id,
                label=_enhancement_label(binding.enhancement_id),
            )
    return labels_by_id


def _runtime_content_contributions() -> tuple[RuntimeContentContribution, ...]:
    module_paths = tuple(
        sorted(
            {
                row.module_path
                for row in generated_runtime_content_rows()
                if row.support_status is RuntimeContentSupportStatus.SUPPORTED
                and row.module_path is not None
            }
        )
    )
    contributions: list[RuntimeContentContribution] = []
    for module_path in module_paths:
        module = importlib.import_module(module_path)
        factory_candidate = module.__dict__.get("runtime_contribution")
        if not callable(factory_candidate):
            raise TypeError("Runtime content module must expose runtime_contribution().")
        factory = cast(Callable[[], RuntimeContentContribution], factory_candidate)
        contribution = factory()
        if type(contribution) is not RuntimeContentContribution:
            raise TypeError("Runtime content module returned invalid RuntimeContentContribution.")
        if contribution.contribution_id == DEFAULT_RUNTIME_CONTENT_CONTRIBUTION_ID:
            contribution = contribution.with_contribution_id(module.__name__)
        contributions.append(contribution)
    return tuple(contributions)


def _add_runtime_content_inventory_entries(
    *,
    inventory: dict[str, set[str]],
    contribution: RuntimeContentContribution,
    labels_by_id: Mapping[str, set[str]],
) -> None:
    for ability_record in contribution.ability_records:
        _add_inventory_entry(
            inventory,
            hook_id=ability_record.definition.handler_id,
            label=ability_record.definition.name,
        )
    for stratagem_record in contribution.stratagem_records:
        _add_inventory_entry(
            inventory,
            hook_id=stratagem_record.definition.handler_id,
            label=stratagem_record.definition.name,
        )
    _add_handler_bindings(
        inventory,
        (binding.handler_id for binding in contribution.ability_handler_bindings),
        labels_by_id,
    )
    _add_handler_bindings(
        inventory,
        (binding.handler_id for binding in contribution.stratagem_handler_bindings),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.subscription_id, binding.source_rule_id)
            for binding in contribution.event_subscriptions
        ),
        labels_by_id,
    )
    _add_handler_bindings(
        inventory,
        (binding.handler_id for binding in contribution.event_handler_bindings),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.battle_formation_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.battle_round_start_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        ((binding.hook_id, binding.source_id) for binding in contribution.turn_end_hook_bindings),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.command_phase_start_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.fight_phase_end_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.unit_destroyed_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.battle_shock_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.advance_eligibility_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.advance_move_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        ((binding.hook_id, binding.source_id) for binding in contribution.fall_back_hook_bindings),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.movement_end_surge_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.unit_move_completed_mortal_wound_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.mortal_wound_feel_no_pain_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.charge_declaration_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.shooting_target_restriction_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.charge_target_restriction_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.shooting_unit_selected_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.shooting_unit_selected_grant_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.shooting_end_surge_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.effect_id, binding.source_id)
            for binding in contribution.enhancement_effect_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.fight_activation_ability_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.fight_unit_selected_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.fight_unit_selected_grant_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.attack_sequence_completed_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.phase_end_objective_control_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.hook_id, binding.source_id)
            for binding in contribution.stratagem_cost_choice_hook_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.stratagem_cost_modifier_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.unit_characteristic_modifier_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.hit_roll_modifier_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.model_ability_grant_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.wound_roll_modifier_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.save_option_modifier_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.movement_budget_modifier_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.objective_control_modifier_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.charge_roll_modifier_bindings
        ),
        labels_by_id,
    )
    _add_hook_bindings(
        inventory,
        (
            (binding.modifier_id, binding.source_id)
            for binding in contribution.weapon_profile_modifier_bindings
        ),
        labels_by_id,
    )


def _add_hook_bindings(
    inventory: dict[str, set[str]],
    bindings: Iterable[tuple[str, str]],
    labels_by_id: Mapping[str, set[str]],
) -> None:
    for binding_id, source_id in bindings:
        for label in _runtime_binding_labels(
            identifier=binding_id,
            source_id=source_id,
            labels_by_id=labels_by_id,
        ):
            _add_inventory_entry(inventory, hook_id=binding_id, label=label)


def _add_handler_bindings(
    inventory: dict[str, set[str]],
    handler_ids: Iterable[str],
    labels_by_id: Mapping[str, set[str]],
) -> None:
    for handler_id in handler_ids:
        label_override = _RUNTIME_ID_LABEL_OVERRIDES.get(handler_id)
        labels_for_handler: set[str] | None
        if label_override is not None:
            labels_for_handler = {label_override}
        else:
            labels_for_handler = labels_by_id.get(handler_id)
            if labels_for_handler is None:
                labels_for_handler = {_label_from_identifier(handler_id)}
        for label in labels_for_handler:
            _add_inventory_entry(inventory, hook_id=handler_id, label=label)


def _runtime_binding_labels(
    *,
    identifier: str,
    source_id: str,
    labels_by_id: Mapping[str, set[str]],
) -> tuple[str, ...]:
    label_override = _RUNTIME_ID_LABEL_OVERRIDES.get(identifier)
    if label_override is not None:
        return (label_override,)
    labels = labels_by_id.get(identifier)
    if labels is not None:
        return tuple(sorted(labels))
    source_label = _RUNTIME_SOURCE_LABEL_OVERRIDES.get(source_id)
    if source_label is not None:
        return (source_label,)
    return (_label_from_identifier(identifier),)


def _add_inventory_entry(
    inventory: dict[str, set[str]],
    *,
    hook_id: str,
    label: str,
) -> None:
    if _is_mustering_report_id(hook_id):
        return
    inventory.setdefault(hook_id, set()).add(label)


def _is_mustering_report_id(identifier: str) -> bool:
    return identifier.startswith("army-mustering:")


def _hook_ability_or_rule_labels_text(labels: tuple[str, ...]) -> str:
    if not labels:
        return "No current generated rows"
    return "<br>".join(_markdown_text(label) for label in labels)


def _enhancement_label(enhancement_id: str) -> str:
    label = _RUNTIME_ID_LABEL_OVERRIDES.get(enhancement_id)
    if label is not None:
        return label
    return _label_from_identifier(enhancement_id)


def _label_from_identifier(identifier: str) -> str:
    token = identifier.split(":")[-1].replace("_", "-")
    words = tuple(word for word in token.split("-") if word)
    if not words:
        return identifier
    return " ".join(_title_word(word) for word in words)


def _title_word(word: str) -> str:
    upper_tokens = {
        "ap": "AP",
        "cp": "CP",
        "d3": "D3",
        "d6": "D6",
        "ir": "IR",
        "oc": "OC",
    }
    return upper_tokens.get(word, word.capitalize())


def _structured_support_sections_markdown() -> list[str]:
    lines = [
        "",
        "## Structured Support Sections",
        "",
        (
            "These sections organize the support matrix by the rule families adapters and "
            "engine owners usually reason about. `Full` means the current CORE V2 scope has "
            "engine/runtime support, documentation or contract coverage when adapter-visible, "
            "and focused tests. `Partial` means at least one known rule edge, generated "
            "source-row path, or runtime host remains incomplete. `None` means the source row "
            "and generated scaffold exist, but no semantic engine rule path is present."
        ),
    ]
    lines.extend(
        _support_section_markdown(
            "Core Keyword Abilities",
            (
                "Core keyword ability rows are source-backed through either semantic runtime "
                "handlers or phase-owned hosts that consume structured datasheet descriptors and "
                "canonical keywords."
            ),
            (
                SupportSectionRow(
                    "Deep Strike",
                    "Reserve declaration and placement hosts",
                    "Adapter contract, source-row registry, and architecture",
                    "Focused reserve, deployment, source-row, and replay tests",
                    "Full",
                    (
                        "The source row resolves through a phase-host handler while Reserve "
                        "declaration and setup placement consume the shared Deep Strike "
                        "datasheet/keyword classifier."
                    ),
                ),
                SupportSectionRow(
                    "Infiltrators",
                    "Deployment placement validation and enemy-distance gates",
                    "Adapter contract, source-row registry, and generated matrix",
                    "Focused keyword and descriptor-backed deployment tests",
                    "Full",
                    (
                        "Allows deployment outside the owning zone only when every attached "
                        "component has Infiltrators, then enforces more-than-8-inch enemy unit "
                        "and enemy deployment-zone distance gates."
                    ),
                ),
                SupportSectionRow(
                    "Scouts X",
                    (
                        "Pre-battle Scout Move, Scout reserve setup, and Dedicated "
                        "Transport Scout Move hosts"
                    ),
                    "Adapter contract and decision catalog",
                    "Focused pre-battle, setup smoke, and enhancement-grant tests",
                    "Full",
                    (
                        "Consumes structured Scouts descriptors for distance selection; "
                        "a SCOUTS keyword without a descriptor fails fast."
                    ),
                ),
                SupportSectionRow(
                    "Firing Deck X",
                    "Transport Shooting declaration and attack-pool source binding",
                    "Adapter contract, source-row registry, and generated matrix",
                    "Focused Transport resolver, Shooting declaration, and replay tests",
                    "Full",
                    (
                        "Consumes structured Firing Deck values, exposes eligible embarked "
                        "non-One-Shot ranged weapons, binds each contribution to source "
                        "unit/model evidence, and snapshots every embarked unit as ineligible "
                        "to shoot until turn end, including after disembarking."
                    ),
                ),
                SupportSectionRow(
                    "Leader",
                    "Muster-time attached-unit formation as leader components",
                    "Architecture, source-row registry, and adapter deployment contract",
                    "Focused mustering, attached rules-unit, deployment, and fight tests",
                    "Full",
                    (
                        "Consumes structured Leader declarations during army mustering, forms "
                        "first-class attached rules units, and preserves leader model ownership "
                        "through group-aware battlefield operations."
                    ),
                ),
                SupportSectionRow(
                    "Support",
                    "Muster-time attached-unit formation as support components",
                    "Architecture, source-row registry, and adapter deployment contract",
                    "Focused mustering, attached rules-unit, deployment, and transport tests",
                    "Full",
                    (
                        "Consumes structured Support declarations separately from Leader, "
                        "requires support units to attach legally, and preserves support model "
                        "ownership through attached rules-unit APIs."
                    ),
                ),
                SupportSectionRow(
                    "Deadly Demise X",
                    (
                        "Static source registration plus mandatory pre-removal "
                        "destruction-reaction resolver"
                    ),
                    "Architecture, source-row registry, and generated matrix",
                    "Focused descriptor, Shooting damage, FNP continuation, and replay tests",
                    "Full",
                    (
                        "Consumes structured Deadly Demise descriptors for fixed, D3, and D6 "
                        "mortal wounds; source-backed model registrations feed the existing "
                        "mandatory destruction-reaction path."
                    ),
                ),
                SupportSectionRow(
                    "Stealth",
                    "Model-complete Stealth through the shared Benefit of Cover query",
                    "Architecture, source-row registry, and generated matrix",
                    "Focused descriptor-backed Shooting target tests",
                    "Full",
                    (
                        "Consumes keyword or descriptor-backed Stealth on target rules units "
                        "only when every present model has it; grants share non-stacking Cover."
                    ),
                ),
                SupportSectionRow(
                    "Lone Operative",
                    "Shooting target range gate",
                    "Adapter contract, source-row registry, and generated matrix",
                    "Focused keyword and descriptor-backed Shooting target tests",
                    "Full",
                    (
                        "Blocks target selection outside 12 inches using the shared Shooting "
                        "candidate legality path and records the Lone Operative rule ID."
                    ),
                ),
                SupportSectionRow(
                    "Feel No Pain X+",
                    "Static per-model source registration plus shared lost-wound resolver",
                    "Adapter contract, source-row registry, and generated matrix",
                    "Focused descriptor, damage, mortal-wound, and replay tests",
                    "Full",
                    (
                        "Consumes structured Feel No Pain threshold descriptors and feeds the "
                        "existing normal damage, mortal-wound, Hazardous, Explosives, and "
                        "Deadly Demise FNP continuation paths."
                    ),
                ),
                SupportSectionRow(
                    "Fights First",
                    "Static fight-order source registration plus Fight phase ordering bands",
                    "Adapter contract, source-row registry, and generated matrix",
                    "Focused descriptor-backed Fight-order tests",
                    "Full",
                    (
                        "Registers battle-long Fights First sources from structured descriptors "
                        "or canonical keywords and consumes them through the shared activation "
                        "ordering state."
                    ),
                ),
            ),
        )
    )
    lines.extend(
        _support_section_markdown(
            "Core Rules",
            (
                "Core rule behavior is source-backed through canonical keywords, ruleset "
                "descriptors, or named runtime consumers, then consumed by Movement, Shooting "
                "target selection, attack resolution, and Stratagem effect hosts."
            ),
            (
                SupportSectionRow(
                    "TOWERING keyword",
                    "Terrain visibility exception and Plunging Fire eligibility",
                    "Ruleset descriptor, keyword lexicon, and generated matrix",
                    "Focused visibility/cover and Shooting declaration tests",
                    "Full",
                    (
                        "Consumes canonical TOWERING keywords in terrain line-of-sight "
                        "exception policy and lets TOWERING attackers claim Plunging Fire "
                        "against ground-level targets within 12 inches."
                    ),
                ),
                SupportSectionRow(
                    "TITANIC keyword",
                    ("Desperate Escape overflight exemption and Core Stratagem eligibility gates"),
                    "Source row, adapter contract, and generated matrix",
                    "Focused Fall Back/Desperate Escape and Fire Overwatch tests",
                    "Full",
                    (
                        "The source ability row registers TITANIC as a canonical keyword; "
                        "Movement treats FLY or TITANIC units as overflight-exempt for "
                        "Desperate Escape checks, and Fire Overwatch rejects TITANIC units "
                        "before CP spend."
                    ),
                ),
                SupportSectionRow(
                    "Hidden and Detection Range",
                    "Terrain visibility policy plus Shooting target detection gate",
                    (
                        "Project-authoritative 40k.app App-mirror evidence, source package, "
                        "architecture, and adapter contract"
                    ),
                    (
                        "Source-identity, ruleset descriptor, Shooting target, and Path of the "
                        "Outcast tests"
                    ),
                    "Full",
                    (
                        "The 11th Edition descriptor enables Hidden with a 15 inch detection "
                        "range, an eligible keyword and occupancy in a terrain area containing "
                        "one or more Light or Dense features, and hidden-status loss after "
                        "ranged attacks; "
                        "detection modifiers are consumed from "
                        "engine-owned persisting effects. Detection Range gates visibility "
                        "and does not independently prohibit Indirect Fire. The separate owner "
                        "transcription remains unverified historical provenance; certification "
                        "comes from source policy "
                        "core-rules-source-policy:40k-app-verbatim-official-app-mirror:2026-08-26."
                    ),
                ),
                SupportSectionRow(
                    "Plunging Fire",
                    "Shooting target evidence plus attack-sequence Ballistic Skill modifier",
                    "Ruleset descriptor, architecture, and generated matrix",
                    "Focused Shooting declaration, save, and fail-fast validation tests",
                    "Full",
                    (
                        "Adds `core-rules:plunging-fire` to accepted targeting evidence from "
                        "eligible terrain-floor or TOWERING range gates, then improves the "
                        "attack pool's Ballistic Skill in the shared attack sequence."
                    ),
                ),
                SupportSectionRow(
                    "Gone to Ground",
                    "Automatic Hidden detection penalty for Dense/Solid terrain",
                    "Ruleset descriptor, GameState history, adapter contract, and generated matrix",
                    "Focused Shooting target and ranged attack history tests",
                    "Full",
                    (
                        "Hidden models within an area containing a Dense feature, represented by "
                        "`LineOfSightPolicy.DENSE_COVER`, subtract 3 inches from effective "
                        "Detection Range when they are not fully visible because of intervening "
                        "Solid terrain and their unit has not made ranged attacks in the current "
                        "or previous player turn. Accepted shooting declarations record "
                        "`RangedAttackHistoryRecord`; no player choice, Stratagem use, CP spend, "
                        "or retired Go to Ground Stratagem is involved."
                    ),
                ),
            ),
        )
    )
    lines.extend(
        _support_section_markdown(
            "Wargear Keyword Abilities",
            (
                "Weapon and wargear keyword abilities are normalized into `WeaponKeyword` values "
                "or structured `AbilityDescriptor` records. Runtime code consumes these "
                "structured fields and does not parse raw rule text."
            ),
            _wargear_keyword_support_rows(),
        )
    )
    lines.extend(
        _support_section_markdown(
            "Core Stratagems",
            (
                "Core Stratagem rows are source-backed and route through the shared "
                "Stratagem contract."
            ),
            (
                SupportSectionRow(
                    "Command Re-roll, Insane Bravery, New Orders, Rapid Ingress",
                    "Named handlers",
                    "Adapter contract and architecture",
                    "Focused decision/CP/replay tests",
                    "Full",
                    "Core Command/Movement Stratagem slice.",
                ),
                SupportSectionRow(
                    "Smokescreen",
                    "Source-backed generic RuleIR and shared model-obscuration Cover query",
                    "Order 40 source package, adapter contract and scope record",
                    "Phase-start facade, geometry, source-drift, expiry and replay regressions",
                    "Full",
                    "Start of opponent Shooting phase; Cover for the selected SMOKE rules unit "
                    "and targets obscured by its present models. No Hit-roll penalty.",
                ),
                SupportSectionRow(
                    "Fire Overwatch, Explosives",
                    "Named handlers",
                    "Adapter contract and architecture",
                    "Focused Shooting and reaction-window tests",
                    "Full",
                    "Shooting-coupled Core Stratagem slice.",
                ),
                SupportSectionRow(
                    "Heroic Intervention, Counteroffensive, Crushing Impact, Epic Challenge",
                    "Named handlers",
                    "Adapter contract and architecture",
                    "Focused Charge/Fight Stratagem tests",
                    "Full",
                    "Charge/Fight Core Stratagem slice.",
                ),
            ),
        )
    )
    lines.extend(
        _support_section_markdown(
            "Faction Army Rules",
            "Faction army rules are grouped by faction-specific runtime consumers.",
            (
                SupportSectionRow(
                    "Chaos Daemons - The Shadow of Chaos",
                    "Named army-rule handler",
                    "Architecture and generated matrix",
                    "Focused faction runtime tests",
                    "Full",
                    "Current generated rows are `engine_consumed`.",
                ),
                SupportSectionRow(
                    "Adepta Sororitas - Acts of Faith",
                    "Battle-round-start and unit-destroyed Miracle dice hooks",
                    "Source coverage, generated matrix, and runtime inventory",
                    "Focused Miracle dice gain, spend, serialization, and fail-fast tests",
                    "Full",
                    (
                        "Implements the updated Miracle dice gaining section: one D6 at "
                        "the start of each battle round and one D6 each time a friendly "
                        "ADEPTA SORORITAS unit is destroyed, persisted in the Miracle "
                        "dice pool with fixed non-rerollable values."
                    ),
                ),
                SupportSectionRow(
                    "Adepta Sororitas - Relics of the Matriarchs",
                    "Battle-round relic selection plus source-backed aura/runtime consumers",
                    "Adapter contract, source coverage, generated matrix, and runtime inventory",
                    (
                        "Focused Relics selection, DAMAGED cap, movement, Advance, charge, "
                        "weapon-profile, source-backed reroll, Feel No Pain, and Acts of Faith "
                        "limit tests"
                    ),
                    "Full",
                    (
                        "Implements Triumph of Saint Katherine relic selection through the "
                        "shared battle-round decision path, including the DAMAGED profile's "
                        "one-relic cap and the selected relic effects used by live runtime "
                        "queries."
                    ),
                ),
                SupportSectionRow(
                    "Adeptus Custodes - Martial Ka'tah",
                    "Selected-to-fight stance grants plus melee weapon-profile modifier",
                    "Adapter contract, decision catalog, source coverage, and generated matrix",
                    (
                        "Focused grant, decision, runtime-modifier, source coverage, "
                        "and fail-fast tests"
                    ),
                    "Full",
                    (
                        "Implements Dacatarai and Rendax finite selected-to-fight options; "
                        "the accepted stance persists as a Fight phase effect and grants "
                        "[SUSTAINED HITS 1] or [LETHAL HITS] to melee weapon profiles."
                    ),
                ),
                SupportSectionRow(
                    "Adeptus Mechanicus - Doctrina Imperatives",
                    (
                        "Battle-round-start Imperative selection plus weapon-profile and "
                        "Protector melee hit-roll modifiers"
                    ),
                    "Adapter contract, source coverage, generated matrix, and runtime inventory",
                    (
                        "Focused battle-round selection, invalid-submission, attached-unit, "
                        "aura, and runtime-modifier tests"
                    ),
                    "Full",
                    (
                        "Implements Protector and Conqueror selections until the end of the "
                        "battle round for units with Doctrina Imperatives, including "
                        "ranged Heavy/Assault grants, BS/WS improvements, Protector melee "
                        "Hit-roll penalties, and Conqueror AP improvement with Battleline "
                        "or friendly Battleline proximity gates."
                    ),
                ),
                SupportSectionRow(
                    "Chaos Space Marines - Dark Pacts",
                    "Named army-rule handler",
                    "Adapter contract and generated matrix",
                    "Focused faction runtime tests",
                    "Full",
                    (
                        "Uses selected-to-shoot and selected-to-fight grant decisions for "
                        "Lethal Hits or Sustained Hits 1, including out-of-phase shooting, then "
                        "resolves the post-attack Leadership test, failed-test D3 mortal wounds, "
                        "and any mortal-wound Feel No Pain continuation through engine hooks."
                    ),
                ),
                SupportSectionRow(
                    "Death Guard - Nurgle's Gift",
                    "Named army-rule handler",
                    "Architecture and generated matrix",
                    "Focused faction runtime tests",
                    "Full",
                    "Includes contagion modifiers for supported characteristics and rolls.",
                ),
                SupportSectionRow(
                    "World Eaters - Blessings of Khorne",
                    "Named army-rule handler",
                    "Architecture and generated matrix",
                    "Focused faction runtime tests",
                    "Full",
                    "Includes battle-round selection and supported blessing effects.",
                ),
                SupportSectionRow(
                    "Orks - Waaagh!",
                    "Named army-rule handler",
                    "Adapter contract, decision catalog, architecture, and generated matrix",
                    (
                        "Focused command-phase, advance eligibility, weapon-profile, "
                        "save-option, and validation tests"
                    ),
                    "Full",
                    (
                        "Implements optional once-per-battle Command phase Waaagh! call, "
                        "active until the start of the next own Command phase, including "
                        "Advance-then-Charge eligibility, melee Strength/Attacks modifiers, "
                        "and a 5+ invulnerable save."
                    ),
                ),
                SupportSectionRow(
                    "Black Templars - Templar Vows",
                    "Named army-rule handler",
                    "Adapter contract, decision catalog, source coverage, and generated matrix",
                    "Focused vow selection, modifier, charge, Fall Back, and objective tests",
                    "Full",
                    (
                        "Implements battle-round Templar Vow selection, Abhor the Witch "
                        "Precision and PSYKER charge requirements, Accept Any Challenge "
                        "wound modifiers, Suffer Not the Unclean charge-after-Fall-Back, "
                        "and Uphold the Honour sticky objective control."
                    ),
                ),
                SupportSectionRow(
                    "Chaos Knights - Harbingers of Dread",
                    "Named army-rule handler",
                    "Adapter contract, decision catalog, source coverage, and generated matrix",
                    (
                        "Focused Dread selection, forced Battle-shock, mortal-wound, "
                        "runtime-modifier, source ID, and fail-fast tests"
                    ),
                    "Full",
                    (
                        "Implements battle-round Dread selections and 2D6 rolls, Deathly "
                        "Terror/Despair Leadership auras, Dismay forced below-starting "
                        "Battle-shock tests, Delirium D3 mortal wounds, Doom wound modifiers, "
                        "and the Darkness Stealth model grant. Delirium mortal-wound "
                        "Feel No Pain continuation is explicitly deferred and emits a typed "
                        "unsupported event without applying wounds."
                    ),
                ),
                SupportSectionRow(
                    "Imperial Knights - Code Chivalric",
                    "Named army-rule handler plus setup/timing/runtime modifier hosts",
                    "Adapter contract, decision catalog, source coverage, and generated matrix",
                    (
                        "Focused oath selection, fulfilment, modifier, reroll, "
                        "and source coverage tests"
                    ),
                    "Full",
                    (
                        "Implements source-backed Code Chivalric oath selection, the updated "
                        "Reap a Great Tally battle-round check, Honoured CP rewards, Martial "
                        "Valour rerolls, Eager movement and charge modifiers, and Legacy OC "
                        "and Leadership modifiers."
                    ),
                ),
                SupportSectionRow(
                    "Imperial Knights - Bondsman",
                    "Named Command phase handler plus model-scoped persisting-effect host",
                    "Adapter contract, decision catalog, generated matrix, and runtime inventory",
                    "Focused command-phase selection, range, Armiger, drift, and expiry tests",
                    "Full",
                    (
                        "Implements the Bondsman command-phase source/target selection rule: "
                        "each eligible Bondsman-tagged Imperial Knights model selects one "
                        "friendly ARMIGER model within 12 inches that is not already affected; "
                        "the selected named Bondsman ability is recorded as a model-scoped "
                        "persisting effect until the start of that player's next turn."
                    ),
                ),
                SupportSectionRow(
                    "Imperial Knights - Freeblades",
                    "Shared mustering/list-validation host",
                    "Generated matrix and mustering tests",
                    "Focused mustering tests",
                    "Full",
                    (
                        "Allows Imperium armies to include either one TITANIC Imperial "
                        "Knights model or up to three ARMIGER models; allied Freeblades "
                        "cannot be Warlords or receive Enhancements."
                    ),
                ),
                SupportSectionRow(
                    "Astra Militarum - Voice of Command",
                    "Named army-rule handler",
                    "Adapter contract, decision catalog, source coverage, and generated matrix",
                    "Focused command-phase, Battle-shock, and runtime-modifier tests",
                    "Full",
                    (
                        "Implements Command phase Order selection, order replacement, "
                        "Battle-shock order cleanup, and all six Order modifiers through "
                        "shared decision and modifier hosts."
                    ),
                ),
                SupportSectionRow(
                    "Emperor's Children - Thrill Seekers",
                    "Named army-rule handler",
                    "Architecture and generated matrix",
                    "Focused faction runtime tests",
                    "Full",
                    "Includes movement, charge, and shooting target restrictions.",
                ),
                SupportSectionRow(
                    "Grey Knights - Gate of Infinity",
                    "Named army-rule handler",
                    "Adapter contract, decision catalog, architecture, and generated matrix",
                    "Focused turn-end, reserves, cap, and attached-rules-unit tests",
                    "Full",
                    (
                        "Implements opponent Fight phase Gate of Infinity selections, "
                        "battle-size caps, complete choices, required next-Movement "
                        "Strategic Reserves arrival, and attached rules-unit component "
                        "validation."
                    ),
                ),
                SupportSectionRow(
                    "Space Marines - Oath of Moment and Space Marine Chapters",
                    "Named army-rule handler plus shared mustering/list-validation host",
                    (
                        "README, adapter contract, decision catalog, architecture, "
                        "and generated matrix"
                    ),
                    "Focused command-phase, reroll, wound-modifier, and mustering tests",
                    "Full",
                    (
                        "Implements Command phase Oath target selection, target-scoped "
                        "Hit-roll rerolls, Codex Space Marines Detachment Wound-roll "
                        "bonus gating, and Black Templars, Space Wolves, and Deathwatch "
                        "roster restrictions."
                    ),
                ),
                SupportSectionRow(
                    "T'au Empire - For the Greater Good",
                    "Shooting-phase-start faction-rule hook plus weapon-profile modifier",
                    "Adapter contract, decision catalog, source coverage, and generated matrix",
                    "Focused shooting-start, invalid-submission, and runtime-modifier tests",
                    "Full",
                    (
                        "Implements Observer/Spotted selections, target-centric Guided "
                        "Ballistic Skill improvement, and Markerlight [IGNORES COVER]. "
                        "Selected-shooter-specific Guided identity is deferred if future "
                        "rules require it."
                    ),
                ),
                SupportSectionRow(
                    "Thousand Sons - Cabal of Sorcerers",
                    (
                        "Shooting-phase-start faction-rule hook plus weapon-profile and "
                        "mortal-wound Feel No Pain hooks"
                    ),
                    "Adapter contract, decision catalog, source coverage, and generated matrix",
                    "Focused ritual, invalid-submission, movement, modifier, and wound tests",
                    "Full",
                    (
                        "Implements Shooting-start ritual selections, Psychic tests with "
                        "optional Channel the Warp perils, Destiny's Ruin hit rerolls, "
                        "Temporal Surge movement proposals and charge lockout, Doombolt "
                        "mortal wounds, and Twist of Fate AP modifiers."
                    ),
                ),
                SupportSectionRow(
                    "Genestealer Cults - Cult Ambush",
                    (
                        "Named army-rule handler plus faction-resource ledger, "
                        "destroyed-unit resurgence, marker placement, and marker ingress hosts"
                    ),
                    "Adapter contract, decision catalog, source coverage, and generated matrix",
                    (
                        "Focused setup, destroyed-unit, marker placement/removal, reserves, "
                        "ingress, invalid-submission, replay-safe record, and routing tests"
                    ),
                    "Full",
                    (
                        "Implements battle-size Resurgence points, optional destroyed-unit "
                        "replacement spending, Cult Ambush marker placement and removal, "
                        "marker-based ingress including battle round 1, Strategic Reserves "
                        "arrival, Rapid Ingress exclusion, and third-round auto-destroy "
                        "exemption."
                    ),
                ),
                SupportSectionRow(
                    "Tyranids - Shadow in the Warp and Synapse",
                    (
                        "Command-phase-start faction-rule hook plus Battle-shock and "
                        "weapon-profile modifiers"
                    ),
                    (
                        "README, adapter contract, decision catalog, source coverage, "
                        "and generated matrix"
                    ),
                    "Focused command-phase, Battle-shock, and runtime-modifier tests",
                    "Full",
                    (
                        "Implements once-per-battle Shadow in the Warp in either "
                        "player's Command phase, forced enemy Battle-shock tests, "
                        "Synapse 3D6 Battle-shock tests, Synapse-range Shadow "
                        "penalties, and melee Strength modifiers."
                    ),
                ),
                SupportSectionRow(
                    "Necrons - Reanimation Protocols",
                    "Named army-rule handler plus shared Healing Wounds resolver",
                    (
                        "README, adapter contract, decision catalog, architecture, "
                        "and generated matrix"
                    ),
                    "Focused command-phase healing, revival, and validation tests",
                    "Full",
                    (
                        "Implements Command phase rules-unit activation, source-backed "
                        "D3 healing, destroyed-model revival, attached rules-unit "
                        "identity, stale rules-unit rejection, and owning-player "
                        "healing selections."
                    ),
                ),
                SupportSectionRow(
                    "Leagues of Votann - Prioritised Efficiency",
                    "Named army-rule handler plus faction-resource ledger",
                    "README, generated matrix, and source coverage",
                    "Focused command-phase, scoring, mode, and runtime-modifier tests",
                    "Full",
                    (
                        "Implements deterministic Yield Point gains from Command phase "
                        "objective control, Hostile Acquisition and Fortify Takeover modes, "
                        "and mode-scoped Hit/Wound modifiers."
                    ),
                ),
                SupportSectionRow(
                    "Drukhari - Power from Pain",
                    "Named army-rule handler plus faction-resource ledger",
                    "README, faction integration note, adapter contract, and generated matrix",
                    "Focused faction runtime tests",
                    "Full",
                    (
                        "Implements Pain token gain at own Command phase start, enemy "
                        "unit destruction, and enemy Battle-shock failure, plus optional "
                        "Lithe Agility empowerment for Advance and Charge rerolls and "
                        "Hatred Eternal selected-to-shoot/selected-to-fight empowerment "
                        "for attack hit rerolls."
                    ),
                ),
                SupportSectionRow(
                    "Drukhari - Corsairs and Travelling Players",
                    "Shared mustering/list-validation host",
                    "README, faction integration note, and generated matrix",
                    "Focused mustering tests",
                    "Full",
                    (
                        "Allows non-DRUKHARI HARLEQUINS and ANHRATHE allies under "
                        "Incursion, Strike Force, and Onslaught caps; forbids allied "
                        "Warlords and Enhancements. No player-facing decision or phase "
                        "runtime hook is introduced."
                    ),
                ),
            ),
        )
    )
    lines.extend(_mustering_support_markdown(mustering_support_rows()))
    lines.extend(_faction_index_section_markdown())
    lines.extend(
        _support_section_markdown(
            "Datasheet Abilities",
            "Datasheet abilities remain separate from core, wargear, faction, and detachment rows.",
            (
                SupportSectionRow(
                    "Known datasheet ability text",
                    "Descriptors or generated IR where available",
                    "Generated matrix and coverage reports",
                    "Focused tests where implemented",
                    "Partial",
                    "Current unparsed rows remain under Unknown Abilities until classified.",
                ),
            ),
        )
    )
    return lines


def _faction_index_section_markdown() -> list[str]:
    coverage_rows = faction_coverage_2026_27.coverage_rows()
    lines = [
        "",
        "## Factions",
        "",
        (
            "Faction-specific Detachment Rule, Enhancement, and Stratagem rows are split "
            "into generated per-faction files under `docs/factions/`. Counts below separate "
            "implemented, partial, and source-only detachment rules. They do not claim that a "
            "whole faction, roster, mission, or full game is supported; selected-game claims "
            "come from the Phase 17O capability manifest."
        ),
        "",
        (
            "[Favoured of Khorne](factions/world-eaters.md#enhancements) is Supported across "
            "the v995 round-start, Skulls for the Skull Throne!, and Adamantine Avalanche "
            "Blessings pools, including eligible Idol and Bloodshed dice."
        ),
        "",
        (
            "| Faction | Detachments | Implemented | Partial | Source-only | "
            "Executable exact rules | File |"
        ),
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for faction_row in faction_detachments_2026_27.faction_rows():
        faction_rows = tuple(
            row for row in coverage_rows if row.faction_id == faction_row.faction_id
        )
        detachment_count = _coverage_kind_count(
            faction_rows,
            Phase17ECoverageKind.DETACHMENT_RULE,
        )
        support_rows = _detachment_rule_support_rows_for_faction(faction_row.faction_id)
        implemented_detachment_count = sum(row.overall == "Full" for row in support_rows)
        partial_detachment_count = sum(row.overall == "Partial" for row in support_rows)
        source_only_detachment_count = sum(row.overall == "None" for row in support_rows)
        engine_consumed_row_count = sum(
            1
            for row in faction_rows
            if row.coverage_kind in _FACTION_INDEX_ENGINE_CONSUMED_KINDS
            and _coverage_row_is_engine_consumed(row)
        )
        if faction_row.faction_id == EMPERORS_CHILDREN_FACTION_ID:
            engine_consumed_row_count += sum(_emperors_children_december_counts())
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(faction_row.name),
                    str(detachment_count),
                    str(implemented_detachment_count),
                    str(partial_detachment_count),
                    str(source_only_detachment_count),
                    str(engine_consumed_row_count),
                    f"[{_markdown_text(faction_row.faction_id)}](factions/{faction_row.faction_id}.md)",
                )
            )
            + " |"
        )
    return lines


def _coverage_kind_count(
    rows: tuple[Phase17ECoverageRow, ...],
    kind: Phase17ECoverageKind,
) -> int:
    return sum(1 for row in rows if row.coverage_kind is kind)


def _mustering_support_markdown(rows: tuple[MusteringSupportRow, ...]) -> list[str]:
    if type(rows) is not tuple:
        raise ValueError("Mustering support Markdown requires a tuple.")
    for row in rows:
        if type(row) is not MusteringSupportRow:
            raise ValueError("Mustering support Markdown requires MusteringSupportRow values.")
    lines = [
        "",
        "## Mustering / List Construction Support",
        "",
        (
            "This generated section reports pregame army-list rules enforced by "
            "`army_mustering.py`, `list_validation.py`, and army creation helpers. These "
            "rows are separate from the Runtime Hook Inventory, which is limited to "
            "phase/query hooks, modifiers, effects, handlers, and runtime consumers."
        ),
        "",
        (
            "| Rule | Rule ID | Source ID | Faction / allowed base factions | "
            "Enforcement surface | Support stage | Enforcement ID | Tests / evidence | Notes |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(row.display_name),
                    f"`{_markdown_text(row.rule_id)}`",
                    f"`{_markdown_text(row.source_id)}`",
                    _mustering_scope_text(row),
                    f"`{_markdown_text(row.enforcement_surface)}`",
                    f"`{_markdown_text(row.support_stage)}`",
                    f"`{_markdown_text(row.enforcement_id)}`",
                    _markdown_text(row.tests_evidence),
                    _markdown_text(row.notes),
                )
            )
            + " |"
        )
    return lines


def _mustering_scope_text(row: MusteringSupportRow) -> str:
    scope_parts: list[str] = []
    if row.faction_id is not None:
        scope_parts.append(f"faction {_inline_code_list((row.faction_id,))}")
    if row.allowed_base_faction_ids:
        scope_parts.append(f"allowed base {_inline_code_list(row.allowed_base_faction_ids)}")
    return "; ".join(scope_parts)


def _support_section_markdown(
    title: str,
    description: str,
    rows: tuple[SupportSectionRow, ...],
) -> list[str]:
    lines = [
        "",
        f"## {title}",
        "",
        description,
        "",
        "| Subject | Engine support | Documentation | Tests | Overall | Notes |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(row.subject),
                    _markdown_text(row.engine),
                    _markdown_text(row.documentation),
                    _markdown_text(row.tests),
                    _markdown_text(row.overall),
                    _markdown_text(row.notes),
                )
            )
            + " |"
        )
    return lines


def _detachment_rules_section_markdown() -> list[str]:
    lines = [
        "",
        "## Detachment Rules",
        "",
        (
            "Detachment rule support is source-row complete, but semantic engine support is "
            "only marked where the faction detachment module contributes gameplay hooks. "
            "Rows are grouped by faction through the `Faction` column."
        ),
        "",
        "| Faction | Detachment | Engine support | Documentation | Tests | Overall | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in _detachment_rule_support_rows():
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_text(row.faction),
                    _markdown_text(row.detachment),
                    _markdown_text(row.engine),
                    _markdown_text(row.documentation),
                    _markdown_text(row.tests),
                    _markdown_text(row.overall),
                    _markdown_text(row.notes),
                )
            )
            + " |"
        )
    return lines


def _emperors_children_december_counts() -> tuple[int, int, int]:
    if TYPE_CHECKING or __package__:
        from tools.emperors_children_support_report import december_card_counts
    else:
        from emperors_children_support_report import december_card_counts

    return december_card_counts()


def _emperors_children_december_support_rows() -> dict[tuple[str, str], SupportSectionRow]:
    return {
        (EMPERORS_CHILDREN_FACTION_ID, "peerless-bladesmen"): SupportSectionRow(
            subject="Peerless Bladesmen",
            engine="After a charge, select Lethal Hits or Sustained Hits 1 for that fight.",
            documentation="December v1008 opt-in",
            tests="Mandatory choice, melee scope and activation expiry",
            overall="Full",
            notes="Rise to the Challenge allows one optional bearer-only fight at phase end.",
        ),
        (EMPERORS_CHILDREN_FACTION_ID, "rapid-evisceration"): SupportSectionRow(
            subject="Rapid Evisceration",
            engine=(
                "Transport models and models that disembarked this turn reroll Hit "
                "and Wound rolls of 1."
            ),
            documentation="December v1008 opt-in",
            tests="Model and turn scope for Hit and Wound rerolls",
            overall="Full",
            notes="Ceaseless Onslaught requires a Normal move by the transport.",
        ),
        (EMPERORS_CHILDREN_FACTION_ID, "elegant-brutes"): SupportSectionRow(
            subject="Elegant Brutes",
            engine="Eager to Kill gives Terminators +1 to charge rolls after setup until turn end",
            documentation="December v1008 opt-in",
            tests="Setup, expiry and replay",
            overall="Full",
            notes="Opt-in only. Requires the December catalog.",
        ),
        (EMPERORS_CHILDREN_FACTION_ID, "frenzied-host"): SupportSectionRow(
            subject="Frenzied Host",
            engine=(
                "Frantic Focus grants Sustained Hits 1 to Battleline models' attacks until "
                "turn end when their Battleline unit is selected to Advance or Fall Back"
            ),
            documentation="December v1008 opt-in",
            tests="Both moves, attached model exclusion and expiry",
            overall="Full",
            notes="Opt-in only. No new HOST restriction.",
        ),
    }


def _chaos_daemons_mono_god_support_rows() -> dict[tuple[str, str], SupportSectionRow]:
    return {
        (CHAOS_DAEMONS_FACTION_ID, "legion-of-excess"): SupportSectionRow(
            subject="Legion of Excess",
            engine=(
                "Beguiling Aura charge eligibility and Seductive Gambit charge-completion choice"
            ),
            documentation="September source audit, execution records, and generated matrix",
            tests="Focused charge choice and replay tests plus official-layout two-round play",
            overall="Full",
            notes=(
                "Tracks the eligible Slaanesh source unit and applies the selected melee effects."
            ),
        ),
        (CHAOS_DAEMONS_FACTION_ID, "plague-legion"): SupportSectionRow(
            subject="Plague Legion",
            engine="Melancholic Miasma Command-phase Leadership test and Shadow of Chaos coverage",
            documentation="September source audit, execution records, and generated matrix",
            tests="Focused target, timing and replay tests plus official-layout two-round play",
            overall="Full",
            notes=(
                "Records the selected enemy, test cause and Leadership result in the native window."
            ),
        ),
        (CHAOS_DAEMONS_FACTION_ID, "scintillating-legion"): SupportSectionRow(
            subject="Scintillating Legion",
            engine="Fates in Flux start-of-battle grant and paid reroll windows",
            documentation="September source audit, execution records, and generated matrix",
            tests="Focused reroll, resource and replay tests plus official-layout two-round play",
            overall="Full",
            notes="Qualifies each pending roll and transfers the resource once on acceptance.",
        ),
    }


def _detachment_rule_support_rows() -> tuple[DetachmentRuleSupportRow, ...]:
    faction_names = {row.faction_id: row.name for row in faction_detachments_2026_27.faction_rows()}
    overrides = (
        _DETACHMENT_RULE_SUPPORT_OVERRIDES
        | _chaos_daemons_mono_god_support_rows()
        | _emperors_children_december_support_rows()
    )
    rows: list[DetachmentRuleSupportRow] = []
    for source_row in faction_detachments_2026_27.detachment_rows():
        override = overrides.get((source_row.faction_id, source_row.detachment_id))
        if override is None:
            notes = "No semantic detachment-rule hook is implemented."
            if source_row.faction_id == AELDARI_FACTION_ID:
                notes = aeldari_detachment_semantics_needed(source_row.detachment_id)
            if source_row.faction_id == EMPERORS_CHILDREN_FACTION_ID:
                notes = emperors_children_detachment_semantics_needed(source_row.detachment_id)
            rows.append(
                DetachmentRuleSupportRow(
                    faction_id=source_row.faction_id,
                    detachment_id=source_row.detachment_id,
                    faction=faction_names[source_row.faction_id],
                    detachment=source_row.name,
                    engine="Generated scaffold only",
                    documentation="Source row and generated module scaffold",
                    tests="Source-row/catalog coverage",
                    overall="None",
                    notes=notes,
                )
            )
        else:
            rows.append(
                DetachmentRuleSupportRow(
                    faction_id=source_row.faction_id,
                    detachment_id=source_row.detachment_id,
                    faction=faction_names[source_row.faction_id],
                    detachment=source_row.name,
                    engine=override.engine,
                    documentation=override.documentation,
                    tests=override.tests,
                    overall=override.overall,
                    notes=override.notes,
                )
            )
    return tuple(rows)


def _detachment_rule_support_rows_for_faction(
    faction_id: str,
) -> tuple[DetachmentRuleSupportRow, ...]:
    return tuple(
        sorted(
            (row for row in _detachment_rule_support_rows() if row.faction_id == faction_id),
            key=lambda row: (row.detachment.lower(), row.detachment_id),
        )
    )


def _detachment_rule_is_supported(row: DetachmentRuleSupportRow) -> bool:
    return row.overall == "Full"


def _detachment_rule_status_label(row: DetachmentRuleSupportRow) -> str:
    if row.overall == "Full":
        return "Implemented"
    if row.overall == "Partial":
        return "Partial"
    if row.overall == "None":
        return "Source-only"
    raise ValueError("Detachment rule support row has an unknown overall status.")


def _wargear_keyword_support_rows() -> tuple[SupportSectionRow, ...]:
    return (
        _full_wargear_row(
            "[ANTI-X Y+] / [ANTI-NON-X Y+]",
            "Critical Wound thresholds from structured descriptors",
            "Includes slash-separated keyword groups and missing-keyword gates.",
        ),
        _full_wargear_row(
            "[ASSAULT]",
            "Advance shooting eligibility and Assault-only declaration filtering",
            "Consumes movement-state evidence.",
        ),
        _full_wargear_row(
            "[BLAST]",
            "Attack-count bonus from target model count",
            "Uses shared attack-count resolution.",
        ),
        _full_wargear_row(
            "[CLEAVE X]",
            "Structured attack-generation helper",
            "Preserves source descriptor data.",
        ),
        _full_wargear_row(
            "[CLOSE-QUARTERS] / [PISTOL]",
            "Engagement-aware ranged declaration and targeting rules",
            "`[PISTOL]` is treated as an alias.",
        ),
        _full_wargear_row(
            "[DEVASTATING WOUNDS]",
            "Critical Wound to mortal-wound damage routing",
            "Runs through grouped damage and mortal-wound hosts.",
        ),
        _full_wargear_row(
            "[EXTRA ATTACKS]",
            "Additional melee declaration path",
            "Does not replace the model's primary melee weapon.",
        ),
        _full_wargear_row(
            "[HAZARDOUS]",
            "Post-attack Hazardous roll and mortal-wound routing",
            "Uses shared damage-allocation/FNP path.",
        ),
        _full_wargear_row(
            "[HEAVY]",
            "Stationary-gated Hit-roll modifier",
            (
                "Includes own-Shooting-phase, out-of-phase denial, engagement, movement, "
                "Advance/Fall Back, and setup-this-turn gates."
            ),
        ),
        _full_wargear_row(
            "[HUNTER X]",
            "Target eligibility gate",
            "Matches at least one listed target keyword.",
        ),
        _full_wargear_row(
            "[IGNORES COVER]",
            "Removes Benefit of Cover for the attack",
            "Applies across terrain, Stealth, Smokescreen, Indirect Fire, and other cover sources.",
        ),
        _full_wargear_row(
            "[INDIRECT FIRE]",
            "Indirect targeting restrictions and modifiers",
            (
                "Includes not-visible targets such as Hidden models outside Detection Range, "
                "plus the normal no-reroll restrictions."
            ),
        ),
        _full_wargear_row(
            "[LANCE]",
            "Charge-conditioned Wound-roll modifier",
            "Consumes charge-state evidence.",
        ),
        _full_wargear_row(
            "[LETHAL HITS]",
            "Critical Hit optional auto-wound decision",
            "Routes through the shared attack sequence.",
        ),
        _full_wargear_row(
            "[MELTA X]",
            "Range-conditioned Damage bonus",
            "Uses measured target range evidence.",
        ),
        _full_wargear_row(
            "[ONE SHOT]",
            "Battle-scoped weapon-use records in Shooting and Fight",
            "Returned destroyed models cannot reuse an already selected weapon.",
        ),
        _full_wargear_row(
            "[PRECISION]",
            "Attacker allocation-priority decision",
            "Uses visible eligible Character allocation groups.",
        ),
        _full_wargear_row(
            "[PSYCHIC]",
            "Psychic attack classification and modifier-ignore decision",
            "Psychic-only downstream rules consume `is_psychic_attack`.",
        ),
        _full_wargear_row(
            "[RAPID FIRE X]",
            "Range-conditioned attack-count bonus",
            "Uses measured target range evidence.",
        ),
        _full_wargear_row(
            "[SUSTAINED HITS X]",
            "Generated hits from Critical Hits",
            "Generated-hit wound contexts remain deterministic.",
        ),
        _full_wargear_row(
            "[TORRENT]",
            "Automatic Hit resolution",
            "Bypasses Hit rolls while preserving later attack sequence steps.",
        ),
        _full_wargear_row(
            "[TWIN-LINKED]",
            "Wound-roll reroll permission",
            "Consumes shared reroll semantics.",
        ),
    )


def _full_wargear_row(subject: str, engine: str, notes: str) -> SupportSectionRow:
    return SupportSectionRow(
        subject=subject,
        engine=engine,
        documentation="Architecture plus adapter contract/catalog when player-facing",
        tests="Focused unit and lifecycle tests",
        overall="Full",
        notes=notes,
    )


def _inline_code_list(values: Iterable[str]) -> str:
    values = tuple(values)
    if not values:
        return "None"
    return ", ".join(f"`{_markdown_text(value)}`" for value in values)


def _markdown_line_list(values: Iterable[str]) -> str:
    values = tuple(values)
    if not values:
        return "None"
    return "<br>".join(_markdown_text(value) for value in values)


def _source_kind_counts_text(values: dict[str, int]) -> str:
    if not values:
        return "None"
    return ", ".join(
        f"`{_markdown_text(source_kind)}`: {count}" for source_kind, count in sorted(values.items())
    )


def _ability_datasheet_pairs_text(
    values: list[AbilityCoverageAbilityDatasheetPairPayload],
) -> str:
    if not values:
        return "None"
    return "<br>".join(
        f"{_markdown_text(value['ability_name'])} ({_markdown_text(value['datasheet_name'])})"
        for value in values
    )


def _markdown_text(value: str) -> str:
    return value.replace("|", "\\|")


def _bridge_package_id() -> DataPackageId:
    return DataPackageId(
        namespace="core-v2",
        package_name="wahapedia-" + "1" + "0" + "e-bridge",
        version="phase17k-generated",
    )


def _catalog_package_id() -> DataPackageId:
    return DataPackageId(
        namespace="core-v2",
        package_name="chaos-daemons-bridge-catalog",
        version="phase17k-generated",
    )


def _catalog_version() -> CatalogVersion:
    return CatalogVersion.dated(
        version_id="warhammer-40000-11th-phase17k",
        source_date=date(2026, 6, 10),
    )


if __name__ == "__main__":
    main()
