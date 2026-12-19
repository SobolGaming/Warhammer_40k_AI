from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import cast
from urllib.parse import urlparse

import pytest
from tools.fetch_official_sources import load_official_source_manifest

from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_corsair_coterie_ir_support_2026_27 as corsair_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_path_of_the_outcast_ir_support_2026_27 as path_outcast_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_blood_legion_ir_support_2026_27 as blood_legion_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_court_of_the_phoenician_ir_support_2026_27 as court_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_coverage_2026_27 as faction_coverage_source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_daemonic_incursion_ir_support_2026_27 as daemonic_incursion_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_detachments_2026_27 as faction_detachment_source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_generic_ir_support_2026_27 as generic_ir_support_source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_lords_of_the_warp_ir_support_2026_27 as lords_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_subrules_2026_27 as faction_subrule_source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_warptide_ir_support_2026_27 as warptide_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    july_faction_packs_2026_07,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_coverage_2026_27 import (
    Phase17ECoverageKind,
    Phase17ECoverageRow,
    Phase17ECoverageStatus,
    Phase17EFactionCoverageError,
    Phase17EUnsupportedReason,
)

ROOT = Path(__file__).resolve().parents[2]
FACTION_PACK_MANIFEST = ROOT / "data" / "source_manifests" / "gw_11e_faction_packs.yaml"
PREDECESSOR_FACTION_PACK_MANIFEST = (
    ROOT / "data" / "source_manifests" / "gw_11e_faction_pack_predecessors_2026_06.yaml"
)
RAW_FACTION_PDF_DIR = ROOT / "data" / "raw" / "faction_packs"
BRIDGE_JSON_DIR = (
    ROOT
    / "data"
    / "source_snapshots"
    / "wahapedia"
    / ("1" + "0" + "th-edition")
    / "2026-06-14"
    / "json"
)
APPROVED_RUNTIME_ONLY_SOURCE_ROW_IDS = frozenset(
    (
        "stratagem:chaos-daemons:cavalcade-of-chaos:chaos-daemons:cavalcade-of-chaos:from-beyond-the-veil",
        "stratagem:chaos-daemons:cavalcade-of-chaos:chaos-daemons:cavalcade-of-chaos:inescapable-manifestations",
        "stratagem:chaos-daemons:cavalcade-of-chaos:chaos-daemons:cavalcade-of-chaos:warp-riders",
        "stratagem:chaos-daemons:lords-of-the-warp:chaos-daemons:lords-of-the-warp:bilious-blessing",
        "stratagem:chaos-daemons:lords-of-the-warp:chaos-daemons:lords-of-the-warp:call-to-murder",
        "stratagem:chaos-daemons:lords-of-the-warp:chaos-daemons:lords-of-the-warp:carnival-of-excess",
        "stratagem:chaos-daemons:lords-of-the-warp:chaos-daemons:lords-of-the-warp:skirling-magicks",
        "stratagem:chaos-daemons:warptide:chaos-daemons:warptide:daemonic-infestation",
        "stratagem:chaos-daemons:warptide:chaos-daemons:warptide:incorporeal-entities",
        "stratagem:chaos-daemons:warptide:chaos-daemons:warptide:soulseeing",
        "stratagem:emperors-children:spectacle-of-slaughter:000010901002",
        "stratagem:emperors-children:spectacle-of-slaughter:000010901003",
        "stratagem:emperors-children:spectacle-of-slaughter:000010901004",
    )
)
ASSASSINS_EYE_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:aeldari:detachment:path_of_the_outcast:assassins_eye_upgrade",
)
CAMOUFLAGED_SNIPERS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:aeldari:detachment:path_of_the_outcast:camouflaged_snipers_upgrade",
)
CORSAIR_ARCHRAIDER_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:archraider",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:archraider:lord_of_deceit",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:archraider:lord_of_deceit_choice",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:archraider:select_model",
)
CORSAIR_INFAMY_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:infamy",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:infamy:objective_control",
)
CORSAIR_VOIDSTONE_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:voidstone",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:voidstone:save_option",
)
CORSAIR_WEBWAY_PATHSTONE_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:webway_pathstone",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:webway_pathstone:deep_strike",
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:webway_pathstone:turn_end_reserves",
)
FADE_TO_DARKNESS_SOURCE_ROW_ID = "enhancement:chaos-daemons:shadow-legion:000009980004"
FADE_TO_DARKNESS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:"
    "enhancement:fade_to_darkness:turn-end-reserves",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:"
    "enhancement:fade_to_darkness:unit-destroyed",
)
LEAPING_SHADOWS_SOURCE_ROW_ID = "enhancement:chaos-daemons:shadow-legion:000009980002"
LEAPING_SHADOWS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:"
    "enhancement:leaping_shadows:scouts_9",
)
MANTLE_OF_GLOOM_SOURCE_ROW_ID = "enhancement:chaos-daemons:shadow-legion:000009980003"
MANTLE_OF_GLOOM_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:"
    "enhancement:mantle_of_gloom:objective-control",
)
MALICE_MADE_MANIFEST_SOURCE_ROW_ID = "enhancement:chaos-daemons:shadow-legion:000009980005"
MALICE_MADE_MANIFEST_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:enhancement:malice_made_manifest",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:"
    "enhancement:malice_made_manifest:mortal-wound-fnp",
)
DAEMONIC_INCURSION_ARGATH_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:"
    "enhancement:argath:melee-weapon-profile",
)
DAEMONIC_INCURSION_SOULSTEALER_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:"
    "enhancement:soulstealer:model-destroyed-heal",
)
DAEMONIC_INCURSION_ENDLESS_GIFT_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:"
    "enhancement:endless_gift:feel-no-pain-5",
)
DAEMONIC_INCURSION_EVERSTAVE_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:"
    "enhancement:everstave:ranged-weapon-profile",
)
GENERIC_CONDITIONAL_WEAPON_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        "enhancement:chaos-space-marines:renegade-warband:000010694003",
        "enhancement:imperial-knights:freeblade-company:000010755003",
        "enhancement:necrons:starshatter-arsenal:000009749003",
        "enhancement:orks:freebooter-krew:000010712003",
        "enhancement:orks:more-dakka:000009991002",
        "enhancement:orks:more-dakka:000009991003",
        "enhancement:space-marines:ceramite-sentinels:000010759004",
    }
)
GENERIC_GRANT_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        corsair_ir.ARCHRAIDER_SOURCE_ROW_ID,
        corsair_ir.INFAMY_SOURCE_ROW_ID,
        corsair_ir.VOIDSTONE_SOURCE_ROW_ID,
        corsair_ir.WEBWAY_PATHSTONE_SOURCE_ROW_ID,
        daemonic_incursion_ir.ARGATH_SOURCE_ROW_ID,
        daemonic_incursion_ir.ENDLESS_GIFT_SOURCE_ROW_ID,
        daemonic_incursion_ir.EVERSTAVE_SOURCE_ROW_ID,
        daemonic_incursion_ir.SOULSTEALER_SOURCE_ROW_ID,
        blood_legion_ir.GATEWAY_UNTO_DAMNATION_SOURCE_ROW_ID,
        path_outcast_ir.ASSASSINS_EYE_SOURCE_ROW_ID,
        path_outcast_ir.CAMOUFLAGED_SNIPERS_SOURCE_ROW_ID,
        FADE_TO_DARKNESS_SOURCE_ROW_ID,
        LEAPING_SHADOWS_SOURCE_ROW_ID,
        MALICE_MADE_MANIFEST_SOURCE_ROW_ID,
        MANTLE_OF_GLOOM_SOURCE_ROW_ID,
        warptide_ir.SOUL_HUNGRY_SLAUGHTERERS_SOURCE_ROW_ID,
        "enhancement:chaos-daemons:cavalcade-of-chaos:chaos-daemons:cavalcade-of-chaos:soul-shattering-charge-upgrade",
        "enhancement:emperors-children:court-of-the-phoenician:000010654002",
        "enhancement:emperors-children:court-of-the-phoenician:000010654004",
        "enhancement:emperors-children:spectacle-of-slaughter:000010900002",
        "enhancement:genestealer-cults:outlander-claw:000009079002",
        "enhancement:orks:more-dakka:000009991005",
        "enhancement:tyranids:warrior-bioform-onslaught:000009737005",
    }
)
GENERIC_MOVEMENT_DISTANCE_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        "enhancement:emperors-children:spectacle-of-slaughter:000010900003",
    }
)
GENERIC_CHARACTERISTIC_MODIFICATION_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        "enhancement:chaos-daemons:cavalcade-of-chaos:chaos-daemons:cavalcade-of-chaos:apocalyptic-steeds-upgrade",
        lords_ir.SWOLLEN_WITH_POWER_SOURCE_ROW_ID,
        warptide_ir.BANE_FORGED_WEAPONS_SOURCE_ROW_ID,
        "enhancement:emperors-children:court-of-the-phoenician:000010654005",
        "enhancement:necrons:cryptek-conclave:000010664004",
    }
)
GENERIC_COURT_OF_THE_PHOENICIAN_MIXED_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        "enhancement:emperors-children:court-of-the-phoenician:000010654003",
    }
)
GENERIC_DICE_ROLL_MODIFICATION_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        "enhancement:adeptus-custodes:talons-of-the-emperor:000008921004",
        "enhancement:adeptus-custodes:talons-of-the-emperor:000008921005",
        "enhancement:chaos-daemons:blood-legion:000009815004",
        "enhancement:chaos-space-marines:fellhammer-siege-host:000008976004",
        "enhancement:genestealer-cults:host-of-ascension:000009067005",
        "enhancement:leagues-of-votann:persecution-prospect:000010439002",
        "enhancement:necrons:obeisance-phalanx:000008550004",
        "enhancement:orks:more-dakka:000009991004",
    }
)
GENERIC_AURA_WEAPON_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        blood_legion_ir.SLAUGHTERTHIRST_SOURCE_ROW_ID,
    }
)
GENERIC_SELECTED_TO_FIGHT_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        blood_legion_ir.FURYS_CAGE_SOURCE_ROW_ID,
    }
)
GENERIC_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    {
        *GENERIC_CONDITIONAL_WEAPON_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS,
        *GENERIC_GRANT_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS,
        *GENERIC_MOVEMENT_DISTANCE_ENHANCEMENT_SOURCE_ROW_IDS,
        *GENERIC_CHARACTERISTIC_MODIFICATION_ENHANCEMENT_SOURCE_ROW_IDS,
        *GENERIC_DICE_ROLL_MODIFICATION_ENHANCEMENT_SOURCE_ROW_IDS,
        *GENERIC_AURA_WEAPON_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS,
        *GENERIC_SELECTED_TO_FIGHT_ENHANCEMENT_SOURCE_ROW_IDS,
        *GENERIC_COURT_OF_THE_PHOENICIAN_MIXED_ENHANCEMENT_SOURCE_ROW_IDS,
    }
)
GENERIC_ENGINE_CONSUMED_ENHANCEMENT_RUNTIME_CONSUMERS_BY_SOURCE_ROW_ID = {
    blood_legion_ir.FURYS_CAGE_SOURCE_ROW_ID: blood_legion_ir.FURYS_CAGE_RUNTIME_CONSUMER_IDS,
    corsair_ir.ARCHRAIDER_SOURCE_ROW_ID: CORSAIR_ARCHRAIDER_RUNTIME_CONSUMERS,
    corsair_ir.INFAMY_SOURCE_ROW_ID: CORSAIR_INFAMY_RUNTIME_CONSUMERS,
    corsair_ir.VOIDSTONE_SOURCE_ROW_ID: CORSAIR_VOIDSTONE_RUNTIME_CONSUMERS,
    corsair_ir.WEBWAY_PATHSTONE_SOURCE_ROW_ID: CORSAIR_WEBWAY_PATHSTONE_RUNTIME_CONSUMERS,
    path_outcast_ir.ASSASSINS_EYE_SOURCE_ROW_ID: ASSASSINS_EYE_RUNTIME_CONSUMERS,
    path_outcast_ir.CAMOUFLAGED_SNIPERS_SOURCE_ROW_ID: CAMOUFLAGED_SNIPERS_RUNTIME_CONSUMERS,
    daemonic_incursion_ir.ARGATH_SOURCE_ROW_ID: DAEMONIC_INCURSION_ARGATH_RUNTIME_CONSUMERS,
    daemonic_incursion_ir.ENDLESS_GIFT_SOURCE_ROW_ID: (
        DAEMONIC_INCURSION_ENDLESS_GIFT_RUNTIME_CONSUMERS
    ),
    daemonic_incursion_ir.EVERSTAVE_SOURCE_ROW_ID: DAEMONIC_INCURSION_EVERSTAVE_RUNTIME_CONSUMERS,
    daemonic_incursion_ir.SOULSTEALER_SOURCE_ROW_ID: (
        DAEMONIC_INCURSION_SOULSTEALER_RUNTIME_CONSUMERS
    ),
    FADE_TO_DARKNESS_SOURCE_ROW_ID: FADE_TO_DARKNESS_RUNTIME_CONSUMERS,
    LEAPING_SHADOWS_SOURCE_ROW_ID: LEAPING_SHADOWS_RUNTIME_CONSUMERS,
    MALICE_MADE_MANIFEST_SOURCE_ROW_ID: MALICE_MADE_MANIFEST_RUNTIME_CONSUMERS,
    MANTLE_OF_GLOOM_SOURCE_ROW_ID: MANTLE_OF_GLOOM_RUNTIME_CONSUMERS,
    warptide_ir.SOUL_HUNGRY_SLAUGHTERERS_SOURCE_ROW_ID: (
        warptide_ir.SOUL_HUNGRY_SLAUGHTERERS_COST_MODIFIER_ID,
    ),
}
GENERIC_DETACHMENT_RULE_KEYS = frozenset(
    {
        ("chaos-daemons", "blood-legion"),
        ("chaos-daemons", "daemonic-incursion"),
        ("chaos-daemons", "shadow-legion"),
        ("chaos-daemons", "cavalcade-of-chaos"),
        ("chaos-daemons", "lords-of-the-warp"),
        ("chaos-daemons", "warptide"),
        ("emperors-children", "court-of-the-phoenician"),
        ("emperors-children", "mercurial-host"),
        ("emperors-children", "spectacle-of-slaughter"),
        ("orks", "more-dakka"),
    }
)
GENERIC_STRATAGEM_SOURCE_ROW_IDS = frozenset(
    {
        corsair_ir.CLOAK_AND_SHADOW_SOURCE_ROW_ID,
        corsair_ir.INTO_THE_BREACH_SOURCE_ROW_ID,
        corsair_ir.LETHAL_RUSE_SOURCE_ROW_ID,
        corsair_ir.OUTCAST_AMBUSH_SOURCE_ROW_ID,
        corsair_ir.PIRATES_DUE_SOURCE_ROW_ID,
        corsair_ir.VENGEFUL_SORROW_SOURCE_ROW_ID,
        path_outcast_ir.CASTING_BACK_THE_VEIL_SOURCE_ROW_ID,
        path_outcast_ir.ELDRITCH_SUPPRESSION_SOURCE_ROW_ID,
        path_outcast_ir.NOMADS_OF_THE_HIDDEN_WAY_SOURCE_ROW_ID,
        "stratagem:astra-militarum:steel-hammer:000010788005",
        "stratagem:chaos-daemons:cavalcade-of-chaos:chaos-daemons:cavalcade-of-chaos:from-beyond-the-veil",
        "stratagem:chaos-daemons:cavalcade-of-chaos:chaos-daemons:cavalcade-of-chaos:inescapable-manifestations",
        "stratagem:chaos-daemons:cavalcade-of-chaos:chaos-daemons:cavalcade-of-chaos:warp-riders",
        "stratagem:emperors-children:court-of-the-phoenician:000010655002",
        "stratagem:emperors-children:court-of-the-phoenician:000010655003",
        "stratagem:emperors-children:court-of-the-phoenician:000010655004",
        "stratagem:emperors-children:court-of-the-phoenician:000010655005",
        "stratagem:emperors-children:court-of-the-phoenician:000010655006",
        "stratagem:emperors-children:court-of-the-phoenician:000010655007",
        "stratagem:emperors-children:spectacle-of-slaughter:000010901002",
        "stratagem:emperors-children:spectacle-of-slaughter:000010901003",
        "stratagem:emperors-children:spectacle-of-slaughter:000010901004",
        "stratagem:orks:more-dakka:000009992002",
        "stratagem:orks:more-dakka:000009992003",
        "stratagem:orks:more-dakka:000009992004",
        "stratagem:orks:more-dakka:000009992005",
        "stratagem:orks:more-dakka:000009992006",
        "stratagem:orks:more-dakka:000009992007",
        *lords_ir.LORDS_OF_THE_WARP_STRATAGEM_SOURCE_ROW_IDS,
        *warptide_ir.WARPTIDE_STRATAGEM_SOURCE_ROW_IDS,
    }
    | set(generic_ir_support_source.supported_daemonic_incursion_stratagem_source_row_ids())
    | set(generic_ir_support_source.supported_shadow_legion_stratagem_source_row_ids())
    | set(generic_ir_support_source.supported_incoming_ap_modifier_stratagem_source_row_ids())
)
COURT_OF_THE_PHOENICIAN_GENERIC_DESCRIPTOR_IDS = frozenset(
    {
        "phase17e:emperors-children:court-of-the-phoenician:rule",
        "phase17e:enhancement:emperors-children:court-of-the-phoenician:000010654002",
        "phase17e:enhancement:emperors-children:court-of-the-phoenician:000010654003",
        "phase17e:enhancement:emperors-children:court-of-the-phoenician:000010654004",
        "phase17e:enhancement:emperors-children:court-of-the-phoenician:000010654005",
        "phase17e:stratagem:emperors-children:court-of-the-phoenician:000010655002",
        "phase17e:stratagem:emperors-children:court-of-the-phoenician:000010655003",
        "phase17e:stratagem:emperors-children:court-of-the-phoenician:000010655004",
        "phase17e:stratagem:emperors-children:court-of-the-phoenician:000010655005",
        "phase17e:stratagem:emperors-children:court-of-the-phoenician:000010655006",
        "phase17e:stratagem:emperors-children:court-of-the-phoenician:000010655007",
    }
)
BLOOD_LEGION_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:blood_legion:murdercall",
    "warhammer_40000_11th:chaos_daemons:detachment:blood_legion:blood_tainted",
)
DAEMONIC_INCURSION_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:warp_rifts",
)
SHADOW_LEGION_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "murderers-cowl:advance-eligibility",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "shadows-caress:snap-target-restriction",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "disciples-of-belakor:shooting:lethal_hits",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "disciples-of-belakor:shooting:sustained_hits_1",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "disciples-of-belakor:fight:lethal_hits",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "disciples-of-belakor:fight:sustained_hits_1",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "disciples-of-belakor:attack-sequence-completed",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "disciples-of-belakor:mortal-wound-fnp",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:penumbral-puppetry:hit-roll",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:gloam-rot:wound-roll",
    "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule:"
    "disciples-of-belakor:weapon-profile",
)
CHAOS_DAEMONS_DETACHMENT_RULE_RUNTIME_CONSUMERS_BY_KEY: dict[tuple[str, str], tuple[str, ...]] = {}
GENERIC_DETACHMENT_RULE_RUNTIME_CONSUMERS_BY_KEY = {
    ("chaos-daemons", "blood-legion"): BLOOD_LEGION_RUNTIME_CONSUMERS,
    ("chaos-daemons", "daemonic-incursion"): DAEMONIC_INCURSION_RUNTIME_CONSUMERS,
    ("emperors-children", "mercurial-host"): ("catalog-ir:advance-roll-reroll",),
}
AELDARI_BATTLE_FOCUS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:aeldari:army_rule:fade_back",
    "warhammer_40000_11th:aeldari:army_rule:flitting_shadows",
    "warhammer_40000_11th:aeldari:army_rule:opportunity_seized",
    "warhammer_40000_11th:aeldari:army_rule:star_engines",
    "warhammer_40000_11th:aeldari:army_rule:sudden_strike",
    "warhammer_40000_11th:aeldari:army_rule:swift_as_the_wind",
)
ADEPTA_SORORITAS_ACTS_OF_FAITH_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:adepta_sororitas:army_rule:acts_of_faith:battle-round-start",
    "warhammer_40000_11th:adepta_sororitas:army_rule:acts_of_faith:unit-destroyed",
    "warhammer_40000_11th:adepta_sororitas:triumph_of_saint_katherine:"
    "relics_of_the_matriarchs:battle-round-start",
    "warhammer_40000_11th:adepta_sororitas:triumph_of_saint_katherine:"
    "relics_of_the_matriarchs:bloody-rose:weapon-profile",
    "warhammer_40000_11th:adepta_sororitas:triumph_of_saint_katherine:"
    "relics_of_the_matriarchs:fiery-heart:advance",
    "warhammer_40000_11th:adepta_sororitas:triumph_of_saint_katherine:"
    "relics_of_the_matriarchs:fiery-heart:charge",
    "warhammer_40000_11th:adepta_sororitas:triumph_of_saint_katherine:"
    "relics_of_the_matriarchs:fiery-heart:movement",
)
ADEPTUS_CUSTODES_MARTIAL_KATAH_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:adeptus_custodes:army_rule:martial_katah:dacatarai",
    "warhammer_40000_11th:adeptus_custodes:army_rule:martial_katah:rendax",
    "warhammer_40000_11th:adeptus_custodes:army_rule:martial_katah:weapon-profile",
)
ADEPTUS_MECHANICUS_DOCTRINA_IMPERATIVES_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:adeptus_mechanicus:army_rule:doctrina_imperatives",
    "warhammer_40000_11th:adeptus_mechanicus:army_rule:doctrina_imperatives:"
    "protector:melee-hit-roll",
    "warhammer_40000_11th:adeptus_mechanicus:army_rule:doctrina_imperatives:weapon-profile",
)
ASTRA_MILITARUM_VOICE_OF_COMMAND_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command",
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:battle-shock",
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:movement",
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:objective-control",
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:save-option",
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:unit-characteristic",
    "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command:weapon-profile",
)
CHAOS_DAEMONS_DAEMONIC_MANIFESTATION_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_daemons:army_rule:shadow_of_chaos:july_2026",
)
CHAOS_KNIGHTS_HARBINGERS_OF_DREAD_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_knights:army_rule:harbingers_of_dread",
    "warhammer_40000_11th:chaos_knights:army_rule:harbingers_of_dread:battle-shock",
    "warhammer_40000_11th:chaos_knights:army_rule:harbingers_of_dread:darkness:ability-grant",
    "warhammer_40000_11th:chaos_knights:army_rule:harbingers_of_dread:doom:wound-roll",
    "warhammer_40000_11th:chaos_knights:army_rule:harbingers_of_dread:leadership",
)
CHAOS_SPACE_MARINES_DARK_PACTS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:chaos_space_marines:army_rule:dark_pacts:attack_sequence_completed",
    "warhammer_40000_11th:chaos_space_marines:army_rule:dark_pacts:fight:lethal_hits",
    "warhammer_40000_11th:chaos_space_marines:army_rule:dark_pacts:fight:sustained_hits_1",
    "warhammer_40000_11th:chaos_space_marines:army_rule:dark_pacts:mortal_wound_feel_no_pain",
    "warhammer_40000_11th:chaos_space_marines:army_rule:dark_pacts:shooting:lethal_hits",
    "warhammer_40000_11th:chaos_space_marines:army_rule:dark_pacts:shooting:sustained_hits_1",
    "warhammer_40000_11th:chaos_space_marines:army_rule:dark_pacts:weapon_profile_modifier",
)
DEATH_GUARD_NURGLES_GIFT_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:death_guard:army_rule:nurgles_gift",
    "warhammer_40000_11th:death_guard:army_rule:nurgles_gift:armour-save-option",
    "warhammer_40000_11th:death_guard:army_rule:nurgles_gift:leadership",
    "warhammer_40000_11th:death_guard:army_rule:nurgles_gift:melee-hit-roll",
    "warhammer_40000_11th:death_guard:army_rule:nurgles_gift:movement-budget",
    "warhammer_40000_11th:death_guard:army_rule:nurgles_gift:objective-control",
    "warhammer_40000_11th:death_guard:army_rule:nurgles_gift:toughness",
)
DRUKHARI_POWER_FROM_PAIN_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:battle-shock-failed",
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:command-phase-start",
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:enemy-unit-destroyed",
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:hatred-eternal-fight",
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:hatred-eternal-shooting",
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:lithe-agility-advance",
    "warhammer_40000_11th:drukhari:army_rule:power_from_pain:lithe-agility-charge",
)
EMPERORS_CHILDREN_THRILL_SEEKERS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:emperors_children:army_rule:thrill_seekers:advance-eligibility",
    "warhammer_40000_11th:emperors_children:army_rule:thrill_seekers:charge-target-restriction",
    "warhammer_40000_11th:emperors_children:army_rule:thrill_seekers:fall-back-eligibility",
    "warhammer_40000_11th:emperors_children:army_rule:thrill_seekers:shooting-target-restriction",
)
GREY_KNIGHTS_GATE_OF_INFINITY_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:grey_knights:army_rule:gate_of_infinity",
)
GENESTEALER_CULTS_CULT_AMBUSH_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:genestealer_cults:army_rule:cult_ambush",
    "warhammer_40000_11th:genestealer_cults:army_rule:cult_ambush:initial_resurgence",
    "warhammer_40000_11th:genestealer_cults:army_rule:cult_ambush:marker_ingress",
    "warhammer_40000_11th:genestealer_cults:army_rule:cult_ambush:unit_destroyed",
)
IMPERIAL_KNIGHTS_CODE_CHIVALRIC_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:eager:charge-roll",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:eager:movement-budget",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:enemy-unit-destroyed",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:end-battle-round",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:end-turn",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:legacy:leadership",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:legacy:objective-control",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:martial-valour:fight",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:martial-valour:shooting",
    "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric:oath-selection",
)
LEAGUES_OF_VOTANN_PRIORITISED_EFFICIENCY_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:leagues_of_votann:army_rule:prioritised_efficiency:command-phase-start",
    "warhammer_40000_11th:leagues_of_votann:army_rule:prioritised_efficiency:hit-roll",
    "warhammer_40000_11th:leagues_of_votann:army_rule:prioritised_efficiency:wound-roll",
)
NECRONS_REANIMATION_PROTOCOLS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:necrons:army_rule:reanimation_protocols",
)
ORKS_WAAAGH_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:orks:army_rule:waaagh",
    "warhammer_40000_11th:orks:army_rule:waaagh:advance-eligibility",
    "warhammer_40000_11th:orks:army_rule:waaagh:invulnerable-save",
    "warhammer_40000_11th:orks:army_rule:waaagh:weapon-profile",
)
TAU_EMPIRE_FOR_THE_GREATER_GOOD_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:tau_empire:army_rule:for_the_greater_good",
    "warhammer_40000_11th:tau_empire:army_rule:for_the_greater_good:weapon-profile",
)
THOUSAND_SONS_CABAL_OF_SORCERERS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:thousand_sons:army_rule:cabal_of_sorcerers",
    "warhammer_40000_11th:thousand_sons:army_rule:cabal_of_sorcerers:mortal-wound-feel-no-pain",
    "warhammer_40000_11th:thousand_sons:army_rule:cabal_of_sorcerers:weapon-profile",
)
TYRANIDS_SHADOW_IN_THE_WARP_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:tyranids:army_rule:shadow_in_the_warp",
    "warhammer_40000_11th:tyranids:army_rule:shadow_in_the_warp:battle-shock",
    "warhammer_40000_11th:tyranids:army_rule:shadow_in_the_warp:synapse:weapon-profile",
)
BLACK_TEMPLARS_TEMPLAR_VOWS_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:black_templars:army_rule:templar_vows",
    "warhammer_40000_11th:black_templars:army_rule:templar_vows:abhor_the_witch:charge-declaration",
    "warhammer_40000_11th:black_templars:army_rule:templar_vows:abhor_the_witch:charge-targets",
    "warhammer_40000_11th:black_templars:army_rule:templar_vows:abhor_the_witch:melee-precision",
    "warhammer_40000_11th:black_templars:army_rule:templar_vows:accept_any_challenge:wound-roll",
    "warhammer_40000_11th:black_templars:army_rule:templar_vows:suffer_not_the_unclean:fall-back",
    "warhammer_40000_11th:black_templars:army_rule:templar_vows:"
    "uphold_the_honour:objective-control",
)
SPACE_MARINES_OATH_OF_MOMENT_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:space_marines:army_rule:oath_of_moment",
    "warhammer_40000_11th:space_marines:army_rule:oath_of_moment:wound-roll",
)
WORLD_EATERS_BLESSINGS_OF_KHORNE_RUNTIME_CONSUMERS = (
    "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne",
    "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne:rage_fuelled_invigoration",
    "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne:total_carnage",
    "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne:"
    "unbridled_bloodlust:charge_roll",
    "warhammer_40000_11th:world_eaters:army_rule:blessings_of_khorne:weapon-profile-keywords",
)
FACTION_ARMY_RULE_NAMES_BY_FACTION_ID = {
    "adepta-sororitas": "Acts of Faith",
    "adeptus-custodes": "Martial Ka'tah",
    "adeptus-mechanicus": "Doctrina Imperatives",
    "aeldari": "Battle Focus",
    "astra-militarum": "Voice of Command",
    "black-templars": "Templar Vows",
    "chaos-daemons": "Daemonic Manifestation",
    "chaos-knights": "Harbingers of Dread",
    "chaos-space-marines": "Dark Pacts",
    "death-guard": "Nurgle's Gift",
    "drukhari": "Power from Pain",
    "emperors-children": "Thrill Seekers",
    "genestealer-cults": "Cult Ambush",
    "grey-knights": "Gate of Infinity",
    "imperial-knights": "Code Chivalric",
    "leagues-of-votann": "Prioritised Efficiency",
    "necrons": "Reanimation Protocols",
    "orks": "Waaagh!",
    "space-marines": "Oath of Moment",
    "tau-empire": "For the Greater Good",
    "thousand-sons": "Cabal of Sorcerers",
    "tyranids": "Shadow in the Warp / Synapse",
    "world-eaters": "Blessings of Khorne",
}
FACTION_ARMY_RULE_RUNTIME_CONSUMERS_BY_FACTION_ID = {
    "adepta-sororitas": ADEPTA_SORORITAS_ACTS_OF_FAITH_RUNTIME_CONSUMERS,
    "adeptus-custodes": ADEPTUS_CUSTODES_MARTIAL_KATAH_RUNTIME_CONSUMERS,
    "adeptus-mechanicus": ADEPTUS_MECHANICUS_DOCTRINA_IMPERATIVES_RUNTIME_CONSUMERS,
    "aeldari": AELDARI_BATTLE_FOCUS_RUNTIME_CONSUMERS,
    "astra-militarum": ASTRA_MILITARUM_VOICE_OF_COMMAND_RUNTIME_CONSUMERS,
    "black-templars": BLACK_TEMPLARS_TEMPLAR_VOWS_RUNTIME_CONSUMERS,
    "chaos-daemons": CHAOS_DAEMONS_DAEMONIC_MANIFESTATION_RUNTIME_CONSUMERS,
    "chaos-knights": CHAOS_KNIGHTS_HARBINGERS_OF_DREAD_RUNTIME_CONSUMERS,
    "chaos-space-marines": CHAOS_SPACE_MARINES_DARK_PACTS_RUNTIME_CONSUMERS,
    "death-guard": DEATH_GUARD_NURGLES_GIFT_RUNTIME_CONSUMERS,
    "drukhari": DRUKHARI_POWER_FROM_PAIN_RUNTIME_CONSUMERS,
    "emperors-children": EMPERORS_CHILDREN_THRILL_SEEKERS_RUNTIME_CONSUMERS,
    "genestealer-cults": GENESTEALER_CULTS_CULT_AMBUSH_RUNTIME_CONSUMERS,
    "grey-knights": GREY_KNIGHTS_GATE_OF_INFINITY_RUNTIME_CONSUMERS,
    "imperial-knights": IMPERIAL_KNIGHTS_CODE_CHIVALRIC_RUNTIME_CONSUMERS,
    "leagues-of-votann": LEAGUES_OF_VOTANN_PRIORITISED_EFFICIENCY_RUNTIME_CONSUMERS,
    "necrons": NECRONS_REANIMATION_PROTOCOLS_RUNTIME_CONSUMERS,
    "orks": ORKS_WAAAGH_RUNTIME_CONSUMERS,
    "space-marines": SPACE_MARINES_OATH_OF_MOMENT_RUNTIME_CONSUMERS,
    "tau-empire": TAU_EMPIRE_FOR_THE_GREATER_GOOD_RUNTIME_CONSUMERS,
    "thousand-sons": THOUSAND_SONS_CABAL_OF_SORCERERS_RUNTIME_CONSUMERS,
    "tyranids": TYRANIDS_SHADOW_IN_THE_WARP_RUNTIME_CONSUMERS,
    "world-eaters": WORLD_EATERS_BLESSINGS_OF_KHORNE_RUNTIME_CONSUMERS,
}


def test_phase17e_payload_is_deterministic_json_safe_and_round_trips() -> None:
    package = faction_coverage_source.phase17e_coverage_package()
    payload = package.to_payload()

    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    assert " object at 0x" not in encoded
    assert (
        payload["source_payload_checksum_sha256"]
        == (
            faction_coverage_source.source_package_identity_payload()[
                "source_payload_checksum_sha256"
            ]
        )
    )
    assert faction_coverage_source.Phase17ECoveragePackage.from_payload(payload) == package

    stale_payload = payload.copy()
    stale_payload["source_payload_checksum_sha256"] = "0" * 64
    with pytest.raises(Phase17EFactionCoverageError, match="checksum is stale"):
        faction_coverage_source.Phase17ECoveragePackage.from_payload(stale_payload)


def test_phase17e_exact_subrule_source_payloads_are_deterministic_and_validated() -> None:
    enhancement = next(
        row for row in faction_subrule_source.enhancement_rows() if row.runtime_consumer_ids
    )
    stratagem = next(
        row for row in faction_subrule_source.stratagem_rows() if row.runtime_consumer_ids
    )
    enhancement_payload = enhancement.to_payload()
    stratagem_payload = stratagem.to_payload()
    payload = {
        "identity": faction_subrule_source.source_package_identity_payload(),
        "enhancement": enhancement_payload,
        "stratagem": stratagem_payload,
    }

    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    assert " object at 0x" not in encoded
    assert enhancement.source_id in enhancement_payload["source_ids"]
    assert stratagem.source_id in stratagem_payload["source_ids"]
    assert faction_subrule_source.SourceEnhancementRow.from_payload(enhancement_payload) == (
        enhancement
    )
    assert faction_subrule_source.SourceStratagemRow.from_payload(stratagem_payload) == stratagem

    with pytest.raises(ValueError, match="points"):
        replace(enhancement, points=-1)

    with pytest.raises(ValueError, match="must not be empty"):
        replace(enhancement, source_ids=())

    with pytest.raises(ValueError, match="command_point_cost"):
        replace(stratagem, command_point_cost=-1)

    with pytest.raises(ValueError, match="must be unique"):
        replace(stratagem, runtime_consumer_ids=("duplicate", "duplicate"))


def test_phase17e_exact_subrule_source_audit_accounts_for_every_bridge_input_row() -> None:
    skipped_rows = faction_subrule_source.skipped_bridge_rows()
    runtime_only_rows = faction_subrule_source.runtime_only_rows()
    identity = faction_subrule_source.source_package_identity_payload()
    emitted_bridge_source_ids = {
        source_id
        for row in faction_subrule_source.enhancement_rows()
        for source_id in row.source_ids
        if ":bridge-source-row:" in source_id
    }
    emitted_bridge_source_ids.update(
        source_id
        for row in faction_subrule_source.stratagem_rows()
        for source_id in row.source_ids
        if ":bridge-source-row:" in source_id
    )
    skipped_bridge_source_ids = {
        _bridge_source_id(row.table, row.bridge_source_row_id) for row in skipped_rows
    }
    bridge_input_source_ids = {
        _bridge_source_id(table, source_row_id)
        for table in ("Enhancements", "Stratagems")
        for source_row_id in _bridge_source_row_ids(table)
    }

    assert identity["skipped_bridge_row_count"] == str(len(skipped_rows))
    assert identity["runtime_only_row_count"] == str(len(runtime_only_rows))
    assert len(skipped_rows) == 692
    assert Counter(row.skip_reason for row in skipped_rows) == Counter(
        {
            "missing_owner_fields": 28,
            "owner_not_in_current_source_package": 653,
            "superseded_by_current_source": 5,
            "unsupported_source_type": 6,
        }
    )
    assert emitted_bridge_source_ids.isdisjoint(skipped_bridge_source_ids)
    assert emitted_bridge_source_ids.union(skipped_bridge_source_ids) == bridge_input_source_ids
    assert all(
        row.skip_reason in faction_subrule_source.APPROVED_SKIPPED_BRIDGE_REASONS
        for row in skipped_rows
    )
    assert all(
        (row.derived_faction_id, row.derived_detachment_id)
        not in {
            (detachment.faction_id, detachment.detachment_id)
            for detachment in faction_detachment_source.detachment_rows()
        }
        for row in skipped_rows
        if row.skip_reason == "owner_not_in_current_source_package"
    )
    assert all(
        faction_subrule_source.SourceSkippedBridgeRow.from_payload(row.to_payload()) == row
        for row in skipped_rows[:3]
    )
    assert {row.source_row_id for row in runtime_only_rows} == APPROVED_RUNTIME_ONLY_SOURCE_ROW_IDS
    assert all(
        row.provenance_reason in faction_subrule_source.APPROVED_RUNTIME_ONLY_PROVENANCE_REASONS
        for row in runtime_only_rows
    )
    assert all(
        faction_subrule_source.SourceRuntimeOnlyRow.from_payload(row.to_payload()) == row
        for row in runtime_only_rows
    )


def test_phase17e_aeldari_exact_subrules_match_current_july_inventory() -> None:
    enhancements = tuple(
        row for row in faction_subrule_source.enhancement_rows() if row.faction_id == "aeldari"
    )
    stratagems = tuple(
        row for row in faction_subrule_source.stratagem_rows() if row.faction_id == "aeldari"
    )

    assert len(enhancements) == 52
    assert len(stratagems) == 78
    detachment_ids = {row.detachment_id for row in enhancements} | {
        row.detachment_id for row in stratagems
    }
    assert len(detachment_ids) == 15
    infamy_rows = tuple(row for row in enhancements if row.name == "Infamy (Aura)")
    assert len(infamy_rows) == 1
    assert infamy_rows[0].points == 25
    assert infamy_rows[0].runtime_support_status.value == "engine_consumed"
    assert any(
        source_id.startswith("gw-11e-mfm-2026-07:") for source_id in infamy_rows[0].source_ids
    )
    assert {
        row.name for row in enhancements if row.runtime_support_status.value == "engine_consumed"
    } == {
        "Archraider",
        "Infamy (Aura)",
        "Voidstone",
        "Webway Pathstone",
        "Assassins' Eye (Upgrade)",
        "Camouflaged Snipers (Upgrade)",
    }
    assert {row.name for row in enhancements}.isdisjoint(
        {"Guileful Strategist", "Harmonisation Matrix"}
    )
    assert {row.name for row in stratagems}.isdisjoint(
        {"Anti-Grav Repulsion", "Cloudstrike", "Swift Deployment"}
    )
    assert {row.name for row in stratagems if row.detachment_id == "fateful-performance"} == {
        "Deceptive Feint",
        "Exit the Stage",
        "Heroes' Fall",
    }
    assert {row.name for row in stratagems if row.detachment_id == "twilight-flickers"} == {
        "Captivating Performance",
        "Phantasmal Mirage",
        "Presaged Rehearsal",
    }
    assert not any(
        row.faction_id == "aeldari" for row in faction_subrule_source.runtime_only_rows()
    )


def test_phase17e_exact_subrules_skip_unsupported_wahapedia_source_types() -> None:
    emitted_bridge_source_ids = {
        source_id
        for row in faction_subrule_source.enhancement_rows()
        for source_id in row.source_ids
        if ":bridge-source-row:" in source_id
    }
    emitted_bridge_source_ids.update(
        source_id
        for row in faction_subrule_source.stratagem_rows()
        for source_id in row.source_ids
        if ":bridge-source-row:" in source_id
    )
    skipped_unsupported_source_ids = {
        _bridge_source_id(row.table, row.bridge_source_row_id)
        for row in faction_subrule_source.skipped_bridge_rows()
        if row.skip_reason == "unsupported_source_type"
    }
    unsupported_source_ids = _unsupported_detachment_subrule_bridge_source_ids()
    expected_current_owner_collisions = {
        _bridge_source_id("Enhancements", "000009547002"),
        _bridge_source_id("Enhancements", "000009547003"),
        _bridge_source_id("Stratagems", "000009548002"),
        _bridge_source_id("Stratagems", "000009548003"),
        _bridge_source_id("Stratagems", "000009548004"),
        _bridge_source_id("Stratagems", "000009548005"),
    }

    assert unsupported_source_ids
    assert expected_current_owner_collisions <= unsupported_source_ids
    assert skipped_unsupported_source_ids == expected_current_owner_collisions
    assert emitted_bridge_source_ids.isdisjoint(unsupported_source_ids)
    assert _bridge_source_id("Stratagems", "000009548005") in skipped_unsupported_source_ids
    assert _bridge_source_id("Enhancements", "000009547003") in skipped_unsupported_source_ids


def test_phase17e_manifest_records_match_official_source_manifest() -> None:
    manifest_entries = load_official_source_manifest(FACTION_PACK_MANIFEST)
    entries_by_package_id = {entry.package_id: entry for entry in manifest_entries}
    records_by_package_id = {
        record.package_id: record for record in faction_coverage_source.faction_pdf_records()
    }

    assert len(manifest_entries) == len(faction_detachment_source.faction_rows())
    assert set(records_by_package_id) == set(entries_by_package_id)
    for package_id, record in records_by_package_id.items():
        entry = entries_by_package_id[package_id]
        assert record.title == entry.title
        assert record.source_date == entry.source_date
        assert record.sha256 == entry.sha256
        assert record.bytes == entry.expected_bytes
        assert record.pdf_filename == PurePosixPath(urlparse(entry.source_url).path).name
        assert entry.local_cache_path is not None
        assert record.pdf_filename == PurePosixPath(entry.local_cache_path).name


def test_phase17e_loads_every_seeded_faction_and_detachment() -> None:
    package = faction_coverage_source.phase17e_coverage_package()
    faction_rows = faction_detachment_source.faction_rows()
    detachment_rows = faction_detachment_source.detachment_rows()
    rows_by_kind = _rows_by_kind(package.coverage_rows)
    pdf_by_faction_id = {record.faction_id: record for record in package.pdf_records}

    assert set(pdf_by_faction_id) == {row.faction_id for row in faction_rows}
    assert len(rows_by_kind[Phase17ECoverageKind.FACTION_ARMY_RULE]) == len(faction_rows)
    assert len(rows_by_kind[Phase17ECoverageKind.DATASHEET_INTAKE]) == len(faction_rows)
    assert len(rows_by_kind[Phase17ECoverageKind.DETACHMENT_RULE]) == len(detachment_rows)
    assert rows_by_kind[Phase17ECoverageKind.DETACHMENT_ENHANCEMENT_DESCRIPTORS] == []
    assert rows_by_kind[Phase17ECoverageKind.DETACHMENT_STRATAGEM_DESCRIPTORS] == []
    assert len(rows_by_kind[Phase17ECoverageKind.DETACHMENT_ENHANCEMENT]) == len(
        faction_subrule_source.enhancement_rows()
    )
    assert len(rows_by_kind[Phase17ECoverageKind.DETACHMENT_STRATAGEM]) == len(
        faction_subrule_source.stratagem_rows()
    )

    army_rule_rows = {
        row.faction_id: row for row in rows_by_kind[Phase17ECoverageKind.FACTION_ARMY_RULE]
    }
    datasheet_rows = {
        row.faction_id: row for row in rows_by_kind[Phase17ECoverageKind.DATASHEET_INTAKE]
    }
    detachment_rule_rows = _detachment_row_map(rows_by_kind[Phase17ECoverageKind.DETACHMENT_RULE])

    for faction_row in faction_rows:
        pdf_record = pdf_by_faction_id[faction_row.faction_id]
        army_row = army_rule_rows[faction_row.faction_id]
        datasheet_row = datasheet_rows[faction_row.faction_id]

        assert faction_row.source_id in army_row.source_ids
        assert pdf_record.source_id in army_row.source_ids
        if faction_row.faction_id in FACTION_ARMY_RULE_RUNTIME_CONSUMERS_BY_FACTION_ID:
            army_rule_runtime_consumers: tuple[str, ...] = (
                FACTION_ARMY_RULE_RUNTIME_CONSUMERS_BY_FACTION_ID[faction_row.faction_id]
            )
            assert army_row.status is Phase17ECoverageStatus.IMPLEMENTED
            assert army_row.runtime_support_status is not None
            assert army_row.runtime_support_status.value == "engine_consumed"
            assert army_row.runtime_consumer_ids == tuple(sorted(army_rule_runtime_consumers))
            assert army_row.handler_id == army_rule_runtime_consumers[0]
        else:
            assert army_row.status is Phase17ECoverageStatus.NAMED_HANDLER_REQUIRED
            assert army_row.runtime_support_status is None
            assert army_row.runtime_consumer_ids == ()
            assert army_row.handler_id == f"phase17e:faction:{faction_row.faction_id}:army-rule"
        assert faction_row.source_id in datasheet_row.source_ids
        assert pdf_record.source_id in datasheet_row.source_ids
        assert datasheet_row.unsupported_reason is (
            Phase17EUnsupportedReason.DATASHEET_INTAKE_REQUIRES_GENERATED_SOURCE_ROWS
        )

    for detachment_row in detachment_rows:
        key = (detachment_row.faction_id, detachment_row.detachment_id)
        pdf_record = pdf_by_faction_id[detachment_row.faction_id]
        coverage_row = detachment_rule_rows[key]
        assert detachment_row.source_id in coverage_row.source_ids
        assert pdf_record.source_id in coverage_row.source_ids
        assert coverage_row.detachment_name == detachment_row.name
        assert coverage_row.force_disposition_id == detachment_row.force_disposition_id
        assert coverage_row.detachment_point_cost == detachment_row.detachment_point_cost
        assert coverage_row.is_new_for_eleventh is detachment_row.is_new_for_eleventh
        if key in CHAOS_DAEMONS_DETACHMENT_RULE_RUNTIME_CONSUMERS_BY_KEY:
            detachment_runtime_consumers: tuple[str, ...] = (
                CHAOS_DAEMONS_DETACHMENT_RULE_RUNTIME_CONSUMERS_BY_KEY[key]
            )
            assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
            assert coverage_row.runtime_support_status is not None
            assert coverage_row.runtime_support_status.value == "engine_consumed"
            assert coverage_row.runtime_consumer_ids == tuple(sorted(detachment_runtime_consumers))
            assert coverage_row.handler_id == detachment_runtime_consumers[0]
        elif key in GENERIC_DETACHMENT_RULE_KEYS:
            generic_runtime_consumers = GENERIC_DETACHMENT_RULE_RUNTIME_CONSUMERS_BY_KEY.get(
                key,
                (),
            )
            assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
            if generic_runtime_consumers:
                assert coverage_row.runtime_support_status is not None
                assert coverage_row.runtime_support_status.value == "engine_consumed"
            else:
                assert coverage_row.runtime_support_status is None
            assert coverage_row.runtime_consumer_ids == tuple(sorted(generic_runtime_consumers))
            assert coverage_row.handler_id is None
            assert coverage_row.rule_ir_hash == (
                generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
                    coverage_row.descriptor_id
                )
            )
        elif key == ("aeldari", "twilight-flickers"):
            assert coverage_row.status is Phase17ECoverageStatus.NATIVE_RUNTIME_BOUND
            assert coverage_row.handler_id is None
            assert coverage_row.runtime_consumer_ids == (
                "warhammer_40000_11th:aeldari:twilight_flickers:dance_of_distortion:stealth",
            )
        else:
            assert coverage_row.status is Phase17ECoverageStatus.NAMED_HANDLER_REQUIRED
            assert coverage_row.runtime_support_status is None
            assert coverage_row.runtime_consumer_ids == ()
            assert coverage_row.handler_id == (
                f"phase17e:detachment:{detachment_row.detachment_id}:rule"
            )


def test_phase17e_exact_enhancement_and_stratagem_rows_cover_source_catalog() -> None:
    package = faction_coverage_source.phase17e_coverage_package()
    rows_by_kind = _rows_by_kind(package.coverage_rows)
    pdf_by_faction_id = {record.faction_id: record for record in package.pdf_records}
    detachment_rows_by_owner_id = {
        (row.faction_id, row.detachment_id): row
        for row in faction_detachment_source.detachment_rows()
    }

    enhancement_rows = {
        (row.faction_id, row.detachment_id, row.rule_id): row
        for row in rows_by_kind[Phase17ECoverageKind.DETACHMENT_ENHANCEMENT]
    }
    stratagem_rows = {
        (row.faction_id, row.detachment_id, row.rule_id): row
        for row in rows_by_kind[Phase17ECoverageKind.DETACHMENT_STRATAGEM]
    }

    assert set(enhancement_rows) == {
        (row.faction_id, row.detachment_id, row.enhancement_id)
        for row in faction_subrule_source.enhancement_rows()
    }
    assert set(stratagem_rows) == {
        (row.faction_id, row.detachment_id, row.stratagem_id)
        for row in faction_subrule_source.stratagem_rows()
    }

    for enhancement_source_row in faction_subrule_source.enhancement_rows():
        coverage_row = enhancement_rows[
            (
                enhancement_source_row.faction_id,
                enhancement_source_row.detachment_id,
                enhancement_source_row.enhancement_id,
            )
        ]
        detachment_row = detachment_rows_by_owner_id[
            (enhancement_source_row.faction_id, enhancement_source_row.detachment_id)
        ]
        runtime_support_status = enhancement_source_row.runtime_support_status.value
        runtime_consumer_ids = enhancement_source_row.runtime_consumer_ids
        if (
            enhancement_source_row.source_row_id
            in GENERIC_COURT_OF_THE_PHOENICIAN_MIXED_ENHANCEMENT_SOURCE_ROW_IDS
        ):
            exalted_patron = july_faction_packs_2026_07.exalted_patron()
            runtime_support_status = "engine_consumed"
            runtime_consumer_ids = tuple(exalted_patron.runtime_consumer_ids)
        _assert_exact_subrule_coverage_matches_source(
            coverage_row=coverage_row,
            source_ids=enhancement_source_row.all_source_ids,
            rule_id=enhancement_source_row.enhancement_id,
            rule_name=enhancement_source_row.name,
            timing_descriptor=enhancement_source_row.timing_descriptor,
            rule_category=enhancement_source_row.category,
            runtime_support_status=runtime_support_status,
            runtime_consumer_ids=runtime_consumer_ids,
            detachment_source_id=detachment_row.source_id,
            pdf_source_id=pdf_by_faction_id[enhancement_source_row.faction_id].source_id,
        )

    for stratagem_source_row in faction_subrule_source.stratagem_rows():
        coverage_row = stratagem_rows[
            (
                stratagem_source_row.faction_id,
                stratagem_source_row.detachment_id,
                stratagem_source_row.stratagem_id,
            )
        ]
        detachment_row = detachment_rows_by_owner_id[
            (stratagem_source_row.faction_id, stratagem_source_row.detachment_id)
        ]
        _assert_exact_subrule_coverage_matches_source(
            coverage_row=coverage_row,
            source_ids=stratagem_source_row.all_source_ids,
            rule_id=stratagem_source_row.stratagem_id,
            rule_name=stratagem_source_row.name,
            timing_descriptor=stratagem_source_row.timing_descriptor,
            rule_category=stratagem_source_row.category,
            runtime_support_status=stratagem_source_row.runtime_support_status.value,
            runtime_consumer_ids=stratagem_source_row.runtime_consumer_ids,
            detachment_source_id=detachment_row.source_id,
            pdf_source_id=pdf_by_faction_id[stratagem_source_row.faction_id].source_id,
        )


def test_phase17e_fade_to_darkness_exact_row_is_generic_rule_ir_supported() -> None:
    source_row = next(
        row
        for row in faction_subrule_source.enhancement_rows()
        if row.source_row_id == FADE_TO_DARKNESS_SOURCE_ROW_ID
    )
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.DETACHMENT_ENHANCEMENT
        and row.faction_id == "chaos-daemons"
        and row.detachment_id == "shadow-legion"
        and row.rule_id == "000009980004"
    )

    assert source_row.name == "Fade to Darkness"
    assert source_row.runtime_support_status.value == "engine_consumed"
    assert source_row.runtime_consumer_ids == FADE_TO_DARKNESS_RUNTIME_CONSUMERS
    assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == FADE_TO_DARKNESS_RUNTIME_CONSUMERS
    assert coverage_row.handler_id is None
    assert coverage_row.rule_ir_hash == (
        generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
            coverage_row.descriptor_id
        )
    )


def test_phase17e_leaping_shadows_exact_row_is_generic_rule_ir_supported() -> None:
    source_row = next(
        row
        for row in faction_subrule_source.enhancement_rows()
        if row.source_row_id == LEAPING_SHADOWS_SOURCE_ROW_ID
    )
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.DETACHMENT_ENHANCEMENT
        and row.faction_id == "chaos-daemons"
        and row.detachment_id == "shadow-legion"
        and row.rule_id == "000009980002"
    )

    assert source_row.name == "Leaping Shadows"
    assert source_row.runtime_support_status.value == "engine_consumed"
    assert source_row.runtime_consumer_ids == LEAPING_SHADOWS_RUNTIME_CONSUMERS
    assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == LEAPING_SHADOWS_RUNTIME_CONSUMERS
    assert coverage_row.handler_id is None
    assert coverage_row.rule_ir_hash == (
        generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
            coverage_row.descriptor_id
        )
    )


def test_phase17e_mantle_of_gloom_exact_row_is_generic_rule_ir_supported() -> None:
    source_row = next(
        row
        for row in faction_subrule_source.enhancement_rows()
        if row.source_row_id == MANTLE_OF_GLOOM_SOURCE_ROW_ID
    )
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.DETACHMENT_ENHANCEMENT
        and row.faction_id == "chaos-daemons"
        and row.detachment_id == "shadow-legion"
        and row.rule_id == "000009980003"
    )

    assert source_row.name == "Mantle of Gloom (Aura)"
    assert source_row.runtime_support_status.value == "engine_consumed"
    assert source_row.runtime_consumer_ids == MANTLE_OF_GLOOM_RUNTIME_CONSUMERS
    assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == MANTLE_OF_GLOOM_RUNTIME_CONSUMERS
    assert coverage_row.handler_id is None
    assert coverage_row.rule_ir_hash == (
        generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
            coverage_row.descriptor_id
        )
    )


def test_phase17e_malice_made_manifest_exact_row_is_generic_rule_ir_supported() -> None:
    source_row = next(
        row
        for row in faction_subrule_source.enhancement_rows()
        if row.source_row_id == MALICE_MADE_MANIFEST_SOURCE_ROW_ID
    )
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.DETACHMENT_ENHANCEMENT
        and row.faction_id == "chaos-daemons"
        and row.detachment_id == "shadow-legion"
        and row.rule_id == "000009980005"
    )

    assert source_row.name == "Malice Made Manifest"
    assert source_row.runtime_support_status.value == "engine_consumed"
    assert source_row.runtime_consumer_ids == MALICE_MADE_MANIFEST_RUNTIME_CONSUMERS
    assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == MALICE_MADE_MANIFEST_RUNTIME_CONSUMERS
    assert coverage_row.handler_id is None
    assert coverage_row.rule_ir_hash == (
        generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
            coverage_row.descriptor_id
        )
    )


@pytest.mark.parametrize(
    ("source_row_id", "rule_id", "name", "runtime_consumers"),
    [
        (
            corsair_ir.ARCHRAIDER_SOURCE_ROW_ID,
            corsair_ir.ARCHRAIDER_ENHANCEMENT_ID,
            "Archraider",
            CORSAIR_ARCHRAIDER_RUNTIME_CONSUMERS,
        ),
        (
            corsair_ir.INFAMY_SOURCE_ROW_ID,
            corsair_ir.INFAMY_ENHANCEMENT_ID,
            "Infamy (Aura)",
            CORSAIR_INFAMY_RUNTIME_CONSUMERS,
        ),
        (
            corsair_ir.VOIDSTONE_SOURCE_ROW_ID,
            corsair_ir.VOIDSTONE_ENHANCEMENT_ID,
            "Voidstone",
            CORSAIR_VOIDSTONE_RUNTIME_CONSUMERS,
        ),
        (
            corsair_ir.WEBWAY_PATHSTONE_SOURCE_ROW_ID,
            corsair_ir.WEBWAY_PATHSTONE_ENHANCEMENT_ID,
            "Webway Pathstone",
            CORSAIR_WEBWAY_PATHSTONE_RUNTIME_CONSUMERS,
        ),
    ],
)
def test_phase17e_corsair_coterie_rows_are_generic_rule_ir_supported(
    source_row_id: str,
    rule_id: str,
    name: str,
    runtime_consumers: tuple[str, ...],
) -> None:
    source_row = next(
        row
        for row in faction_subrule_source.enhancement_rows()
        if row.source_row_id == source_row_id
    )
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.descriptor_id == f"phase17e:{source_row_id}"
    )

    assert source_row.name == name
    assert source_row.enhancement_id == rule_id
    assert source_row.runtime_support_status.value == "engine_consumed"
    assert source_row.runtime_consumer_ids == runtime_consumers
    assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == runtime_consumers
    assert coverage_row.handler_id is None
    assert coverage_row.rule_ir_hash == (
        generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
            coverage_row.descriptor_id
        )
    )


@pytest.mark.parametrize(
    ("detachment_id", "rule_name", "runtime_consumers"),
    [
        (
            "daemonic-incursion",
            "Daemonic Incursion detachment rule",
            DAEMONIC_INCURSION_RUNTIME_CONSUMERS,
        ),
    ],
)
def test_phase17e_chaos_daemons_detachment_rule_is_engine_consumed(
    detachment_id: str,
    rule_name: str,
    runtime_consumers: tuple[str, ...],
) -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.DETACHMENT_RULE
        and row.faction_id == "chaos-daemons"
        and row.detachment_id == detachment_id
    )

    assert coverage_row.rule_name == rule_name
    assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == tuple(sorted(runtime_consumers))
    assert coverage_row.handler_id is None
    assert coverage_row.rule_ir_hash == (
        generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
            coverage_row.descriptor_id
        )
    )


@pytest.mark.parametrize(
    ("detachment_id", "rule_name", "runtime_consumers"),
    [
        ("blood-legion", "Blood Legion detachment rule", BLOOD_LEGION_RUNTIME_CONSUMERS),
        ("shadow-legion", "Shadow Legion detachment rule", ()),
    ],
)
def test_phase17e_chaos_daemons_detachment_rule_is_generic_rule_ir_supported(
    detachment_id: str,
    rule_name: str,
    runtime_consumers: tuple[str, ...],
) -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.DETACHMENT_RULE
        and row.faction_id == "chaos-daemons"
        and row.detachment_id == detachment_id
    )

    assert coverage_row.rule_name == rule_name
    assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    if runtime_consumers:
        assert coverage_row.runtime_support_status is not None
        assert coverage_row.runtime_support_status.value == "engine_consumed"
    else:
        assert coverage_row.runtime_support_status is None
    assert coverage_row.runtime_consumer_ids == tuple(sorted(runtime_consumers))
    assert coverage_row.handler_id is None
    assert coverage_row.rule_ir_hash == (
        generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
            coverage_row.descriptor_id
        )
    )


def test_phase17e_leagues_of_votann_army_rule_is_engine_consumed() -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.faction_id == "leagues-of-votann"
    )

    assert coverage_row.descriptor_id == "phase17e:leagues-of-votann:army-rule"
    assert coverage_row.rule_name == "Prioritised Efficiency"
    assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == tuple(
        sorted(LEAGUES_OF_VOTANN_PRIORITISED_EFFICIENCY_RUNTIME_CONSUMERS)
    )
    assert coverage_row.handler_id == LEAGUES_OF_VOTANN_PRIORITISED_EFFICIENCY_RUNTIME_CONSUMERS[0]


def test_phase17e_black_templars_army_rule_is_engine_consumed() -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.faction_id == "black-templars"
    )

    assert coverage_row.descriptor_id == "phase17e:black-templars:army-rule"
    assert coverage_row.rule_name == "Templar Vows"
    assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == tuple(
        sorted(BLACK_TEMPLARS_TEMPLAR_VOWS_RUNTIME_CONSUMERS)
    )
    assert coverage_row.handler_id == BLACK_TEMPLARS_TEMPLAR_VOWS_RUNTIME_CONSUMERS[0]


def test_phase17e_adepta_sororitas_army_rule_is_engine_consumed() -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.faction_id == "adepta-sororitas"
    )

    assert coverage_row.descriptor_id == "phase17e:adepta-sororitas:army-rule"
    assert coverage_row.rule_name == "Acts of Faith"
    assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == tuple(
        sorted(ADEPTA_SORORITAS_ACTS_OF_FAITH_RUNTIME_CONSUMERS)
    )
    assert coverage_row.handler_id == ADEPTA_SORORITAS_ACTS_OF_FAITH_RUNTIME_CONSUMERS[0]
    assert (
        faction_coverage_source.FACTION_ARMY_RULE_NAMES_BY_FACTION_ID["adepta-sororitas"]
        == "Acts of Faith"
    )
    assert (
        faction_coverage_source.FACTION_ARMY_RULE_RUNTIME_CONSUMER_IDS_BY_FACTION_ID[
            "adepta-sororitas"
        ]
        == ADEPTA_SORORITAS_ACTS_OF_FAITH_RUNTIME_CONSUMERS
    )


def test_phase17e_astra_militarum_army_rule_is_engine_consumed() -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.faction_id == "astra-militarum"
    )

    assert coverage_row.descriptor_id == "phase17e:astra-militarum:army-rule"
    assert coverage_row.rule_name == "Voice of Command"
    assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == tuple(
        sorted(ASTRA_MILITARUM_VOICE_OF_COMMAND_RUNTIME_CONSUMERS)
    )
    assert coverage_row.handler_id == ASTRA_MILITARUM_VOICE_OF_COMMAND_RUNTIME_CONSUMERS[0]
    assert (
        faction_coverage_source.FACTION_ARMY_RULE_NAMES_BY_FACTION_ID["astra-militarum"]
        == "Voice of Command"
    )
    assert (
        faction_coverage_source.FACTION_ARMY_RULE_RUNTIME_CONSUMER_IDS_BY_FACTION_ID[
            "astra-militarum"
        ]
        == ASTRA_MILITARUM_VOICE_OF_COMMAND_RUNTIME_CONSUMERS
    )


def test_phase17e_tau_empire_army_rule_is_engine_consumed() -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.faction_id == "tau-empire"
    )

    assert coverage_row.descriptor_id == "phase17e:tau-empire:army-rule"
    assert coverage_row.rule_name == "For the Greater Good"
    assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == tuple(
        sorted(TAU_EMPIRE_FOR_THE_GREATER_GOOD_RUNTIME_CONSUMERS)
    )
    assert coverage_row.handler_id == TAU_EMPIRE_FOR_THE_GREATER_GOOD_RUNTIME_CONSUMERS[0]
    assert (
        faction_coverage_source.FACTION_ARMY_RULE_NAMES_BY_FACTION_ID["tau-empire"]
        == "For the Greater Good"
    )
    assert (
        faction_coverage_source.FACTION_ARMY_RULE_RUNTIME_CONSUMER_IDS_BY_FACTION_ID["tau-empire"]
        == TAU_EMPIRE_FOR_THE_GREATER_GOOD_RUNTIME_CONSUMERS
    )


def test_phase17e_imperial_knights_army_rule_is_engine_consumed() -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.faction_id == "imperial-knights"
    )

    assert coverage_row.descriptor_id == "phase17e:imperial-knights:army-rule"
    assert coverage_row.rule_name == "Code Chivalric"
    assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == tuple(
        sorted(IMPERIAL_KNIGHTS_CODE_CHIVALRIC_RUNTIME_CONSUMERS)
    )
    assert coverage_row.handler_id == IMPERIAL_KNIGHTS_CODE_CHIVALRIC_RUNTIME_CONSUMERS[0]
    assert (
        faction_coverage_source.FACTION_ARMY_RULE_NAMES_BY_FACTION_ID["imperial-knights"]
        == "Code Chivalric"
    )
    assert (
        faction_coverage_source.FACTION_ARMY_RULE_RUNTIME_CONSUMER_IDS_BY_FACTION_ID[
            "imperial-knights"
        ]
        == IMPERIAL_KNIGHTS_CODE_CHIVALRIC_RUNTIME_CONSUMERS
    )


@pytest.mark.parametrize(
    ("faction_id", "rule_name", "runtime_consumers"),
    tuple(
        (
            faction_id,
            FACTION_ARMY_RULE_NAMES_BY_FACTION_ID[faction_id],
            runtime_consumers,
        )
        for faction_id, runtime_consumers in (
            FACTION_ARMY_RULE_RUNTIME_CONSUMERS_BY_FACTION_ID.items()
        )
    ),
    ids=tuple(FACTION_ARMY_RULE_RUNTIME_CONSUMERS_BY_FACTION_ID),
)
def test_phase17e_source_backed_army_rule_is_engine_consumed(
    faction_id: str,
    rule_name: str,
    runtime_consumers: tuple[str, ...],
) -> None:
    coverage_row = next(
        row
        for row in faction_coverage_source.coverage_rows()
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.faction_id == faction_id
    )

    expected_descriptor_id = f"phase17e:{faction_id}:army-rule"
    if faction_id == "chaos-daemons":
        expected_descriptor_id = (
            july_faction_packs_2026_07.daemonic_manifestation().phase17e_descriptor_id
        )
    assert coverage_row.descriptor_id == expected_descriptor_id
    assert coverage_row.rule_name == rule_name
    assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == "engine_consumed"
    assert coverage_row.runtime_consumer_ids == tuple(sorted(runtime_consumers))
    assert coverage_row.handler_id == next(iter(sorted(runtime_consumers)))


def test_phase17e_hit_target_cover_denial_stratagem_is_generic_supported() -> None:
    source_row_id = "stratagem:astra-militarum:steel-hammer:000010788005"
    descriptor_id = "phase17e:stratagem:astra-militarum:steel-hammer:000010788005"
    coverage_row = next(
        row for row in faction_coverage_source.coverage_rows() if row.descriptor_id == descriptor_id
    )
    rule_ir = generic_ir_support_source.generic_rule_ir_by_coverage_descriptor_id(descriptor_id)

    assert set(
        generic_ir_support_source.supported_hit_target_cover_denial_stratagem_source_row_ids()
    ) == {source_row_id}
    assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    assert coverage_row.rule_ir_hash == rule_ir.ir_hash()
    assert coverage_row.rule_ir_hash == (
        generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(descriptor_id)
    )


def test_phase17e_exact_incoming_ap_modifier_rows_are_generic_supported() -> None:
    source_row_ids = set(
        generic_ir_support_source.supported_incoming_ap_modifier_stratagem_source_row_ids()
    )
    source_rows = {row.source_row_id: row for row in faction_subrule_source.stratagem_rows()}
    coverage_rows = {row.descriptor_id: row for row in faction_coverage_source.coverage_rows()}

    assert len(source_row_ids) == 29
    assert (
        sum(
            source_row_id.startswith("stratagem:space-marines:") for source_row_id in source_row_ids
        )
        == 15
    )
    assert {source_rows[source_row_id].name for source_row_id in source_row_ids} == {
        "ADDITIONAL ARMOUR",
        "ARMOUR OF ABHORRENCE",
        "ARMOUR OF CONTEMPT",
        "BEASTHIDE MANIFESTATION",
        "CONTEMPTUOUS DISREGARD",
        "HELLFORGED CONSTRUCTION",
        "HEX-MARKED ARMOUR",
        "HULKING BRUTES",
        "LET DUTY BE YOUR SHIELD",
        "REINFORCED HIVE NODE",
        "SHIELD OF AVERSION",
        "TRUESILVER ARMOUR",
        "UNFAILINGLY OBDURATE",
        "VOID HARDENED",
    }
    for source_row_id in source_row_ids:
        descriptor_id = f"phase17e:{source_row_id}"
        coverage_row = coverage_rows[descriptor_id]
        rule_ir = generic_ir_support_source.generic_rule_ir_by_coverage_descriptor_id(descriptor_id)

        assert coverage_row.rule_name == source_rows[source_row_id].name
        assert coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
        assert coverage_row.rule_ir_hash == rule_ir.ir_hash()
        assert rule_ir.is_supported


def test_phase17e_coverage_report_groups_supported_and_approved_unsupported_rows() -> None:
    package = faction_coverage_source.phase17e_coverage_package()
    faction_count = len(faction_detachment_source.faction_rows())
    detachment_count = len(faction_detachment_source.detachment_rows())
    enhancement_rows = faction_subrule_source.enhancement_rows()
    stratagem_rows = faction_subrule_source.stratagem_rows()
    implemented_exact_count = sum(
        1
        for row in enhancement_rows
        if row.runtime_consumer_ids and row.source_row_id not in GENERIC_ENHANCEMENT_SOURCE_ROW_IDS
    ) + sum(
        1
        for row in stratagem_rows
        if row.runtime_consumer_ids and row.source_row_id not in GENERIC_STRATAGEM_SOURCE_ROW_IDS
    )
    implemented_army_rule_count = len(FACTION_ARMY_RULE_RUNTIME_CONSUMERS_BY_FACTION_ID)
    implemented_detachment_rule_count = len(CHAOS_DAEMONS_DETACHMENT_RULE_RUNTIME_CONSUMERS_BY_KEY)
    source_only_exact_count = len(enhancement_rows) + len(stratagem_rows) - implemented_exact_count
    generic_supported_count = (
        len(GENERIC_ENHANCEMENT_SOURCE_ROW_IDS)
        + len(GENERIC_DETACHMENT_RULE_KEYS)
        + len(GENERIC_STRATAGEM_SOURCE_ROW_IDS)
    )
    status_counts = package.status_counts()

    assert status_counts[Phase17ECoverageStatus.IMPLEMENTED.value] == (
        implemented_army_rule_count + implemented_exact_count + implemented_detachment_rule_count
    )
    assert status_counts[Phase17ECoverageStatus.GENERIC_SUPPORTED.value] == (
        generic_supported_count
    )
    assert status_counts[Phase17ECoverageStatus.NAMED_HANDLER_REQUIRED.value] == (
        (faction_count - implemented_army_rule_count)
        + (detachment_count - implemented_detachment_rule_count)
        + source_only_exact_count
        - generic_supported_count
    )
    assert status_counts[Phase17ECoverageStatus.UNSUPPORTED.value] == faction_count
    unsupported_count = status_counts[Phase17ECoverageStatus.UNSUPPORTED.value]
    assert len(package.unsupported_rows()) == unsupported_count
    assert package.unapproved_unsupported_rows() == ()
    assert all(row.is_approved_unsupported for row in package.unsupported_rows())


def test_phase17e_generic_enhancements_are_template_family_bounded() -> None:
    package = faction_coverage_source.phase17e_coverage_package()
    generic_rows = tuple(
        row
        for row in package.coverage_rows
        if row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
        and row.coverage_kind is Phase17ECoverageKind.DETACHMENT_ENHANCEMENT
    )
    rows_by_source_row_id = {
        row.descriptor_id.removeprefix("phase17e:"): row for row in generic_rows
    }

    assert (
        set(
            generic_ir_support_source.supported_conditional_weapon_ability_enhancement_source_row_ids()
        )
        == GENERIC_CONDITIONAL_WEAPON_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS
    )
    assert (
        set(generic_ir_support_source.supported_grant_ability_enhancement_source_row_ids())
        == GENERIC_GRANT_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS
    )
    assert (
        set(generic_ir_support_source.supported_movement_distance_enhancement_source_row_ids())
        == GENERIC_MOVEMENT_DISTANCE_ENHANCEMENT_SOURCE_ROW_IDS
    )
    assert (
        set(
            generic_ir_support_source.supported_characteristic_modification_enhancement_source_row_ids()
        )
        == GENERIC_CHARACTERISTIC_MODIFICATION_ENHANCEMENT_SOURCE_ROW_IDS
    )
    assert (
        set(generic_ir_support_source.supported_dice_roll_modification_enhancement_source_row_ids())
        == GENERIC_DICE_ROLL_MODIFICATION_ENHANCEMENT_SOURCE_ROW_IDS
    )
    assert (
        set(generic_ir_support_source.supported_aura_weapon_ability_enhancement_source_row_ids())
        == GENERIC_AURA_WEAPON_ABILITY_ENHANCEMENT_SOURCE_ROW_IDS
    )
    assert (
        set(
            generic_ir_support_source.supported_court_of_the_phoenician_mixed_enhancement_source_row_ids()
        )
        == GENERIC_COURT_OF_THE_PHOENICIAN_MIXED_ENHANCEMENT_SOURCE_ROW_IDS
    )
    assert (
        set(generic_ir_support_source.supported_generic_enhancement_source_row_ids())
        == GENERIC_ENHANCEMENT_SOURCE_ROW_IDS
    )
    assert set(rows_by_source_row_id) == GENERIC_ENHANCEMENT_SOURCE_ROW_IDS
    for source_row_id, row in rows_by_source_row_id.items():
        assert row.coverage_kind is Phase17ECoverageKind.DETACHMENT_ENHANCEMENT
        assert row.handler_id is None
        assert row.runtime_support_status is not None
        if source_row_id in GENERIC_ENGINE_CONSUMED_ENHANCEMENT_RUNTIME_CONSUMERS_BY_SOURCE_ROW_ID:
            assert row.runtime_support_status.value == "engine_consumed"
            assert (
                row.runtime_consumer_ids
                == (
                    GENERIC_ENGINE_CONSUMED_ENHANCEMENT_RUNTIME_CONSUMERS_BY_SOURCE_ROW_ID[
                        source_row_id
                    ]
                )
            )
        elif source_row_id in GENERIC_COURT_OF_THE_PHOENICIAN_MIXED_ENHANCEMENT_SOURCE_ROW_IDS:
            assert row.runtime_support_status.value == "engine_consumed"
            assert row.runtime_consumer_ids == tuple(
                july_faction_packs_2026_07.exalted_patron().runtime_consumer_ids
            )
        else:
            assert row.runtime_support_status.value == "source_only"
            assert row.runtime_consumer_ids == ()
        descriptor_id = f"phase17e:{source_row_id}"
        expected_rule_ir_hash = (
            july_faction_packs_2026_07.exalted_patron().rule_ir().ir_hash()
            if source_row_id in GENERIC_COURT_OF_THE_PHOENICIAN_MIXED_ENHANCEMENT_SOURCE_ROW_IDS
            else generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
                descriptor_id
            )
        )
        assert row.rule_ir_hash == expected_rule_ir_hash


def test_phase17e_court_of_the_phoenician_rows_are_generic_rule_ir_supported() -> None:
    rows_by_descriptor_id = {
        row.descriptor_id: row for row in faction_coverage_source.coverage_rows()
    }

    assert set(court_ir.supported_coverage_descriptor_ids()) == (
        COURT_OF_THE_PHOENICIAN_GENERIC_DESCRIPTOR_IDS
    )
    assert set(rows_by_descriptor_id) >= COURT_OF_THE_PHOENICIAN_GENERIC_DESCRIPTOR_IDS
    for descriptor_id in COURT_OF_THE_PHOENICIAN_GENERIC_DESCRIPTOR_IDS:
        assert court_ir.coverage_rule_ir_payload_by_descriptor_id(descriptor_id) is not None
        assert court_ir.coverage_rule_ir_hash_by_descriptor_id(descriptor_id) is not None

        row = rows_by_descriptor_id[descriptor_id]
        assert row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
        assert row.faction_id == "emperors-children"
        assert row.detachment_id == "court-of-the-phoenician"
        assert row.handler_id is None
        expected_rule_ir_hash = (
            july_faction_packs_2026_07.exalted_patron().rule_ir().ir_hash()
            if descriptor_id == "phase17e:enhancement:emperors-children:"
            "court-of-the-phoenician:000010654003"
            else generic_ir_support_source.generic_rule_ir_hash_by_coverage_descriptor_id(
                descriptor_id
            )
        )
        assert row.rule_ir_hash == expected_rule_ir_hash


def test_phase17e_coverage_rows_reject_unapproved_or_incomplete_status_shapes() -> None:
    package = faction_coverage_source.phase17e_coverage_package()
    named_handler_row = next(
        row
        for row in package.coverage_rows
        if row.status is Phase17ECoverageStatus.NAMED_HANDLER_REQUIRED
    )
    implemented_army_rule_row = next(
        row
        for row in package.coverage_rows
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.status is Phase17ECoverageStatus.IMPLEMENTED
    )
    unsupported_row = package.unsupported_rows()[0]

    with pytest.raises(Phase17EFactionCoverageError, match="require handler_id"):
        replace(named_handler_row, handler_id=None)

    with pytest.raises(Phase17EFactionCoverageError, match="require rule_ir_hash"):
        replace(named_handler_row, status=Phase17ECoverageStatus.GENERIC_SUPPORTED)

    with pytest.raises(Phase17EFactionCoverageError, match="require handler_id"):
        replace(implemented_army_rule_row, handler_id=None)

    with pytest.raises(Phase17EFactionCoverageError, match="cannot include exact"):
        replace(implemented_army_rule_row, rule_id="unexpected-exact-rule-id")

    with pytest.raises(Phase17EFactionCoverageError, match="requires runtime consumers"):
        replace(implemented_army_rule_row, runtime_consumer_ids=())

    with pytest.raises(Phase17EFactionCoverageError, match="require runtime support"):
        replace(implemented_army_rule_row, runtime_support_status=None)

    with pytest.raises(Phase17EFactionCoverageError, match="Only unsupported"):
        replace(
            named_handler_row,
            unsupported_reason=(
                Phase17EUnsupportedReason.DATASHEET_INTAKE_REQUIRES_GENERATED_SOURCE_ROWS
            ),
        )

    with pytest.raises(Phase17EFactionCoverageError, match="require a reason"):
        replace(unsupported_row, unsupported_reason=None)


def test_phase17e_coverage_rows_reject_malformed_runtime_shape_tokens() -> None:
    package = faction_coverage_source.phase17e_coverage_package()
    named_handler_row = next(
        row
        for row in package.coverage_rows
        if row.status is Phase17ECoverageStatus.NAMED_HANDLER_REQUIRED
    )
    implemented_army_rule_row = next(
        row
        for row in package.coverage_rows
        if row.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE
        and row.status is Phase17ECoverageStatus.IMPLEMENTED
    )
    generic_detachment_row = next(
        row
        for row in package.coverage_rows
        if row.coverage_kind is Phase17ECoverageKind.DETACHMENT_RULE
        and row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED
    )
    exact_runtime_row = next(
        row
        for row in package.coverage_rows
        if row.coverage_kind in _EXACT_SUBRULE_TEST_KINDS and row.runtime_support_status is not None
    )
    datasheet_row = next(
        row
        for row in package.coverage_rows
        if row.coverage_kind is Phase17ECoverageKind.DATASHEET_INTAKE
    )
    unsupported_row = package.unsupported_rows()[0]

    with pytest.raises(Phase17EFactionCoverageError, match="Unsupported Phase17E coverage kind"):
        replace(named_handler_row, coverage_kind=cast(Phase17ECoverageKind, "unknown-kind"))

    with pytest.raises(Phase17EFactionCoverageError, match="Unsupported Phase17E coverage status"):
        replace(named_handler_row, status=cast(Phase17ECoverageStatus, "unknown-status"))

    with pytest.raises(
        Phase17EFactionCoverageError,
        match="Unsupported Phase17E unsupported reason",
    ):
        replace(
            unsupported_row,
            unsupported_reason=cast(Phase17EUnsupportedReason, "unknown-reason"),
        )

    with pytest.raises(
        Phase17EFactionCoverageError,
        match="Unsupported Phase17E runtime support status",
    ):
        replace(
            implemented_army_rule_row,
            runtime_support_status=cast(
                faction_subrule_source.SourceSubruleRuntimeStatus,
                "unknown-runtime-status",
            ),
        )

    with pytest.raises(Phase17EFactionCoverageError, match="source_ids must be a tuple"):
        replace(named_handler_row, source_ids=cast(tuple[str, ...], ["source"]))

    with pytest.raises(Phase17EFactionCoverageError, match="source_ids must be unique"):
        replace(named_handler_row, source_ids=("duplicate-source", "duplicate-source"))

    with pytest.raises(Phase17EFactionCoverageError, match="Exact subrule coverage"):
        replace(exact_runtime_row, runtime_support_status=None)

    with pytest.raises(Phase17EFactionCoverageError, match="Detachment rule coverage"):
        replace(generic_detachment_row, rule_id="unexpected-exact-rule-id")

    with pytest.raises(Phase17EFactionCoverageError, match="requires runtime consumers"):
        replace(generic_detachment_row, runtime_consumer_ids=())

    with pytest.raises(Phase17EFactionCoverageError, match="require runtime support"):
        replace(generic_detachment_row, runtime_support_status=None)

    with pytest.raises(Phase17EFactionCoverageError, match="Only exact subrule coverage"):
        replace(datasheet_row, rule_id="unexpected-rule-id")

    with pytest.raises(Phase17EFactionCoverageError, match="detachment_point_cost must be"):
        replace(generic_detachment_row, detachment_point_cost=0)


def test_phase17e_local_raw_faction_pdfs_match_manifest_when_present() -> None:
    present_pdf_filenames: set[str]
    present_pdf_filenames = (
        {path.name for path in RAW_FACTION_PDF_DIR.glob("*.pdf")}
        if RAW_FACTION_PDF_DIR.exists()
        else set()
    )
    if not present_pdf_filenames:
        pytest.skip("No local raw faction PDFs are present.")
    records_by_filename = {
        record.pdf_filename: record for record in faction_coverage_source.faction_pdf_records()
    }
    predecessor_entries_by_filename = {
        PurePosixPath(entry.local_cache_path).name: entry
        for entry in load_official_source_manifest(PREDECESSOR_FACTION_PACK_MANIFEST)
        if entry.local_cache_path is not None
    }
    declared_pdf_filenames = records_by_filename.keys() | predecessor_entries_by_filename.keys()
    unknown_pdf_filenames = present_pdf_filenames.difference(declared_pdf_filenames)
    assert not unknown_pdf_filenames

    for pdf_filename in sorted(present_pdf_filenames):
        record = records_by_filename.get(pdf_filename)
        if record is not None:
            expected_bytes = record.bytes
            expected_sha256 = record.sha256
        else:
            predecessor_entry = predecessor_entries_by_filename[pdf_filename]
            if predecessor_entry.expected_bytes is None:
                raise AssertionError("Predecessor faction-pack source must declare bytes.")
            expected_bytes = predecessor_entry.expected_bytes
            expected_sha256 = predecessor_entry.sha256
        pdf_path = RAW_FACTION_PDF_DIR / pdf_filename
        assert pdf_path.is_file()
        pdf_data = pdf_path.read_bytes()
        assert len(pdf_data) == expected_bytes
        assert hashlib.sha256(pdf_data).hexdigest() == expected_sha256


def _bridge_source_row_ids(table: str) -> set[str]:
    raw_payload = json.loads((BRIDGE_JSON_DIR / f"{table}.json").read_text(encoding="utf-8"))
    if type(raw_payload) is not dict:
        raise AssertionError("bridge source payload must be a JSON object")
    payload = cast(dict[str, object], raw_payload)
    raw_rows = payload["rows"]
    if type(raw_rows) is not list:
        raise AssertionError("bridge source payload rows must be a list")
    source_row_ids: set[str] = set()
    for raw_row in cast(list[object], raw_rows):
        if type(raw_row) is not dict:
            raise AssertionError("bridge source payload row must be a JSON object")
        row = cast(dict[str, object], raw_row)
        source_row_id = row["source_row_id"]
        if type(source_row_id) is not str:
            raise AssertionError("bridge source_row_id must be a string")
        source_row_ids.add(source_row_id)
    return source_row_ids


def _unsupported_detachment_subrule_bridge_source_ids() -> set[str]:
    unsupported_detachment_ids = _unsupported_detachment_bridge_ids()
    return {
        _bridge_source_id(table, source_row_id)
        for table in ("Enhancements", "Stratagems")
        for source_row_id in _bridge_source_row_ids_for_detachments(
            table=table,
            detachment_ids=unsupported_detachment_ids,
        )
    }


def _unsupported_detachment_bridge_ids() -> set[str]:
    raw_payload = json.loads((BRIDGE_JSON_DIR / "Detachments.json").read_text(encoding="utf-8"))
    if type(raw_payload) is not dict:
        raise AssertionError("bridge Detachments payload must be a JSON object")
    payload = cast(dict[str, object], raw_payload)
    raw_rows = payload["rows"]
    if type(raw_rows) is not list:
        raise AssertionError("bridge Detachments payload rows must be a list")
    detachment_ids: set[str] = set()
    for raw_row in cast(list[object], raw_rows):
        if type(raw_row) is not dict:
            raise AssertionError("bridge Detachments row must be a JSON object")
        row = cast(dict[str, object], raw_row)
        raw_fields = row["fields"]
        if type(raw_fields) is not dict:
            raise AssertionError("bridge Detachments row fields must be a JSON object")
        fields = cast(dict[str, object], raw_fields)
        detachment_id = fields["id"]
        source_type = fields["type"]
        if type(detachment_id) is not str or type(source_type) is not str:
            raise AssertionError("bridge Detachments id and type must be strings")
        if _has_unsupported_source_marker(source_type):
            detachment_ids.add(detachment_id)
    return detachment_ids


def _bridge_source_row_ids_for_detachments(
    *,
    table: str,
    detachment_ids: set[str],
) -> set[str]:
    raw_payload = json.loads((BRIDGE_JSON_DIR / f"{table}.json").read_text(encoding="utf-8"))
    if type(raw_payload) is not dict:
        raise AssertionError("bridge source payload must be a JSON object")
    payload = cast(dict[str, object], raw_payload)
    raw_rows = payload["rows"]
    if type(raw_rows) is not list:
        raise AssertionError("bridge source payload rows must be a list")
    source_row_ids: set[str] = set()
    for raw_row in cast(list[object], raw_rows):
        if type(raw_row) is not dict:
            raise AssertionError("bridge source payload row must be a JSON object")
        row = cast(dict[str, object], raw_row)
        source_row_id = row["source_row_id"]
        raw_fields = row["fields"]
        if type(source_row_id) is not str or type(raw_fields) is not dict:
            raise AssertionError("bridge source row id and fields must be valid")
        fields = cast(dict[str, object], raw_fields)
        detachment_id = fields["detachment_id"]
        if type(detachment_id) is not str:
            raise AssertionError("bridge source detachment_id must be a string")
        if detachment_id in detachment_ids:
            source_row_ids.add(source_row_id)
    return source_row_ids


def _has_unsupported_source_marker(value: str) -> bool:
    normalized = value.casefold()
    return any(
        marker in normalized
        for marker in (
            "board action",
            "boarding action",
            "crusade",
            "forge world",
            "kill team",
            "legend",
        )
    )


def _bridge_source_id(table: str, source_row_id: str) -> str:
    return (
        f"gw-11e-phase17e-exact-faction-subrules-2026-27:bridge-source-row:{table}:{source_row_id}"
    )


def _rows_by_kind(
    rows: tuple[Phase17ECoverageRow, ...],
) -> dict[Phase17ECoverageKind, list[Phase17ECoverageRow]]:
    rows_by_kind: dict[Phase17ECoverageKind, list[Phase17ECoverageRow]] = {
        kind: [] for kind in Phase17ECoverageKind
    }
    for row in rows:
        rows_by_kind[row.coverage_kind].append(row)
    return rows_by_kind


_EXACT_SUBRULE_TEST_KINDS = frozenset(
    (
        Phase17ECoverageKind.DETACHMENT_ENHANCEMENT,
        Phase17ECoverageKind.DETACHMENT_STRATAGEM,
    )
)


def _detachment_row_map(
    rows: list[Phase17ECoverageRow],
) -> dict[tuple[str, str], Phase17ECoverageRow]:
    mapped_rows: dict[tuple[str, str], Phase17ECoverageRow] = {}
    for row in rows:
        assert row.detachment_id is not None
        mapped_rows[(row.faction_id, row.detachment_id)] = row
    return mapped_rows


def _assert_exact_subrule_coverage_matches_source(
    *,
    coverage_row: Phase17ECoverageRow,
    source_ids: tuple[str, ...],
    rule_id: str,
    rule_name: str,
    timing_descriptor: str,
    rule_category: str,
    runtime_support_status: str,
    runtime_consumer_ids: tuple[str, ...],
    detachment_source_id: str,
    pdf_source_id: str,
) -> None:
    assert coverage_row.rule_id == rule_id
    assert coverage_row.rule_name == rule_name
    assert coverage_row.timing_descriptor == timing_descriptor
    assert coverage_row.rule_category == rule_category
    assert coverage_row.runtime_support_status is not None
    assert coverage_row.runtime_support_status.value == runtime_support_status
    assert coverage_row.runtime_consumer_ids == runtime_consumer_ids
    assert all(source_id in coverage_row.source_ids for source_id in source_ids)
    assert detachment_source_id in coverage_row.source_ids
    assert pdf_source_id in coverage_row.source_ids
    if coverage_row.status is Phase17ECoverageStatus.GENERIC_SUPPORTED:
        assert coverage_row.handler_id is None
        assert coverage_row.rule_ir_hash is not None
    elif runtime_consumer_ids:
        assert coverage_row.status is Phase17ECoverageStatus.IMPLEMENTED
        assert coverage_row.handler_id == runtime_consumer_ids[0]
    else:
        assert coverage_row.status is Phase17ECoverageStatus.NAMED_HANDLER_REQUIRED
