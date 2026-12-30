from __future__ import annotations

import argparse
import ast
import difflib
import keyword
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_detachments_2026_27,
)

ROOT = Path(__file__).resolve().parents[1]
EDITION_ROOT = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "faction_content" / "warhammer_40000_11th"
)
GENERATED_MANIFEST_PATH = EDITION_ROOT / "generated_manifest.py"
BASE_IMPORT_PATH = "warhammer40k_core.engine.faction_content.warhammer_40000_11th"
GENERATOR_RELATIVE_PATH = "tools/generate_faction_content_scaffold.py"
AGENT_OWNED_FACTION_FILENAMES = ("army_rule.py",)
AGENT_OWNED_DETACHMENT_FILENAMES = ("rule.py", "enhancements.py", "stratagems.py")
PLACEHOLDER_MARKER = (
    "# Generated scaffold placeholder. Remove this marker when implementing semantics."
)
CHAOS_SPACE_MARINES_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.chaos_space_marines.army_rule"
CHAOS_KNIGHTS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.chaos_knights.army_rule"
SPACE_MARINES_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.space_marines.army_rule"
NECRONS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.necrons.army_rule"
GREY_KNIGHTS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.grey_knights.army_rule"
LEAGUES_OF_VOTANN_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.leagues_of_votann.army_rule"
ASTRA_MILITARUM_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.astra_militarum.army_rule"
ORKS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.orks.army_rule"
BLACK_TEMPLARS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.black_templars.army_rule"
ADEPTA_SORORITAS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.adepta_sororitas.army_rule"
ADEPTUS_CUSTODES_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.adeptus_custodes.army_rule"
ADEPTUS_MECHANICUS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.adeptus_mechanicus.army_rule"
TAU_EMPIRE_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.tau_empire.army_rule"
THOUSAND_SONS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.thousand_sons.army_rule"
IMPERIAL_KNIGHTS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.imperial_knights.army_rule"
TYRANIDS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.tyranids.army_rule"
GENESTEALER_CULTS_ARMY_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.genestealer_cults.army_rule"
CHAOS_DAEMONS_DATASHEETS_MODULE_PATH = f"{BASE_IMPORT_PATH}.chaos_daemons.datasheets"
SHADOW_LEGION_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.shadow_legion.rule"
SHADOW_LEGION_ENHANCEMENTS_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.shadow_legion.enhancements"
)
SHADOW_LEGION_STRATAGEMS_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.shadow_legion.stratagems"
)
DAEMONIC_INCURSION_RULE_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.daemonic_incursion.rule"
)
DAEMONIC_INCURSION_ENHANCEMENTS_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.daemonic_incursion.enhancements"
)
DAEMONIC_INCURSION_STRATAGEMS_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.daemonic_incursion.stratagems"
)
BLOOD_LEGION_RULE_MODULE_PATH = f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.blood_legion.rule"
BLOOD_LEGION_ENHANCEMENTS_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.blood_legion.enhancements"
)
CAVALCADE_OF_CHAOS_RULE_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.cavalcade_of_chaos.rule"
)
WARPTIDE_MODULE_PATH = f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.warptide"
LORDS_OF_THE_WARP_MODULE_PATH = f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.lords_of_the_warp"
SPECTACLE_OF_SLAUGHTER_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.spectacle_of_slaughter"
)
COURT_OF_THE_PHOENICIAN_MODULE_PATH = (
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.court_of_the_phoenician"
)
IMPLEMENTED_CONTRIBUTION_IDS_BY_MODULE_PATH = {
    f"{BASE_IMPORT_PATH}.imperial_agents.detachments.ordo_malleus_daemon_hunters.rule": (
        "warhammer_40000_11th:imperial_agents:detachment:ordo_malleus_daemon_hunters:rule:attack-ones"
    ),
    f"{BASE_IMPORT_PATH}.leagues_of_votann.detachments.hearthguard_covenant.rule": (
        "phase17e:leagues-of-votann:hearthguard-covenant:rule:ranged-wound-ones"
    ),
    f"{BASE_IMPORT_PATH}.aeldari.detachments.twilight_flickers.rule": (
        "warhammer_40000_11th:aeldari:detachment:twilight_flickers:rule"
    ),
    f"{BASE_IMPORT_PATH}.aeldari.detachments.twilight_flickers.enhancements": (
        "warhammer_40000_11th:aeldari:twilight_flickers:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.aeldari.detachments.twilight_flickers.stratagems": (
        "warhammer_40000_11th:aeldari:twilight_flickers:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.peerless_bladesmen.stratagems": (
        "40k-app-v1008:emperors-children:peerless-bladesmen:deft-parry"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.peerless_bladesmen.rule": (
        "40k-app-v1008:emperors-children:peerless-bladesmen:exquisite-swordsmanship"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.peerless_bladesmen.enhancements": (
        "40k-app-v1008:emperors-children:peerless-bladesmen:distortion"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.rapid_evisceration.stratagems": (
        "40k-app-v1008:emperors-children:rapid-evisceration:ceaseless-onslaught"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.rapid_evisceration.rule": (
        "40k-app-v1008:emperors-children:rapid-evisceration:mechanised-murder"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.elegant_brutes.rule": (
        "40k-app-v1008:emperors-children:elegant-brutes:eager-to-kill"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.elegant_brutes.enhancements": (
        "40k-app-v1008:emperors-children:elegant-brutes:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.elegant_brutes.stratagems": (
        "40k-app-v1008:emperors-children:elegant-brutes:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.frenzied_host.rule": (
        "40k-app-v1008:emperors-children:frenzied-host:frantic-focus"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.frenzied_host.enhancements": (
        "40k-app-v1008:emperors-children:frenzied-host:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.emperors_children.detachments.frenzied_host.stratagems": (
        "40k-app-v1008:emperors-children:frenzied-host:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.berzerker_warband.enhancements": (
        "warhammer_40000_11th:world_eaters:detachment:berzerker_warband:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.berzerker_warband.rule": (
        "warhammer_40000_11th:world_eaters:detachment:berzerker_warband:rule"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.berzerker_warband.stratagems": (
        "warhammer_40000_11th:world_eaters:detachment:berzerker_warband:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.brazen_engines.enhancements": (
        "warhammer_40000_11th:world_eaters:detachment:brazen_engines:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.brazen_engines.rule": (
        "warhammer_40000_11th:world_eaters:detachment:brazen_engines:rule"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.brazen_engines.stratagems": (
        "warhammer_40000_11th:world_eaters:detachment:brazen_engines:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.butchers_of_khorne.enhancements": (
        "warhammer_40000_11th:world_eaters:detachment:butchers_of_khorne:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.butchers_of_khorne.rule": (
        "warhammer_40000_11th:world_eaters:detachment:butchers_of_khorne:rule"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.butchers_of_khorne.stratagems": (
        "warhammer_40000_11th:world_eaters:detachment:butchers_of_khorne:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.cult_of_blood.enhancements": (
        "warhammer_40000_11th:world_eaters:detachment:cult_of_blood:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.cult_of_blood.rule": (
        "warhammer_40000_11th:world_eaters:detachment:cult_of_blood:rule"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.cult_of_blood.stratagems": (
        "warhammer_40000_11th:world_eaters:detachment:cult_of_blood:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.goretrack_onslaught.enhancements": (
        "warhammer_40000_11th:world_eaters:detachment:goretrack_onslaught:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.goretrack_onslaught.rule": (
        "warhammer_40000_11th:world_eaters:detachment:goretrack_onslaught:rule"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.goretrack_onslaught.stratagems": (
        "warhammer_40000_11th:world_eaters:detachment:goretrack_onslaught:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.khorne_daemonkin.enhancements": (
        "warhammer_40000_11th:world_eaters:detachment:khorne_daemonkin:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.possessed_slaughterband.enhancements": (
        "warhammer_40000_11th:world_eaters:detachment:possessed_slaughterband:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.possessed_slaughterband.rule": (
        "warhammer_40000_11th:world_eaters:detachment:possessed_slaughterband:rule"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.possessed_slaughterband.stratagems": (
        "warhammer_40000_11th:world_eaters:detachment:possessed_slaughterband:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.vessels_of_wrath.enhancements": (
        "warhammer_40000_11th:world_eaters:detachment:vessels_of_wrath:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.vessels_of_wrath.rule": (
        "warhammer_40000_11th:world_eaters:detachment:vessels_of_wrath:rule"
    ),
    f"{BASE_IMPORT_PATH}.world_eaters.detachments.vessels_of_wrath.stratagems": (
        "warhammer_40000_11th:world_eaters:detachment:vessels_of_wrath:stratagems"
    ),
    CHAOS_SPACE_MARINES_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:chaos_space_marines:army_rule:dark_pacts"
    ),
    CHAOS_KNIGHTS_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:chaos_knights:army_rule:harbingers_of_dread"
    ),
    SPACE_MARINES_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:space_marines:army_rule:oath_of_moment"
    ),
    NECRONS_ARMY_RULE_MODULE_PATH: ("warhammer_40000_11th:necrons:army_rule:reanimation_protocols"),
    GREY_KNIGHTS_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:grey_knights:army_rule:gate_of_infinity"
    ),
    LEAGUES_OF_VOTANN_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:leagues_of_votann:army_rule:prioritised_efficiency"
    ),
    ASTRA_MILITARUM_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:astra_militarum:army_rule:voice_of_command"
    ),
    ORKS_ARMY_RULE_MODULE_PATH: "warhammer_40000_11th:orks:army_rule:waaagh",
    BLACK_TEMPLARS_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:black_templars:army_rule:templar_vows"
    ),
    ADEPTA_SORORITAS_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:adepta_sororitas:army_rule:acts_of_faith"
    ),
    ADEPTUS_CUSTODES_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:adeptus_custodes:army_rule:martial_katah"
    ),
    ADEPTUS_MECHANICUS_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:adeptus_mechanicus:army_rule:doctrina_imperatives"
    ),
    TAU_EMPIRE_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:tau_empire:army_rule:for_the_greater_good"
    ),
    THOUSAND_SONS_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:thousand_sons:army_rule:cabal_of_sorcerers"
    ),
    IMPERIAL_KNIGHTS_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:imperial_knights:army_rule:code_chivalric"
    ),
    TYRANIDS_ARMY_RULE_MODULE_PATH: ("warhammer_40000_11th:tyranids:army_rule:shadow_in_the_warp"),
    f"{BASE_IMPORT_PATH}.genestealer_cults.detachments.host_of_ascension.stratagems": (
        "40k-app-v1008:genestealer-cults:host-of-ascension:stratagems"
    ),
    GENESTEALER_CULTS_ARMY_RULE_MODULE_PATH: (
        "warhammer_40000_11th:genestealer_cults:army_rule:cult_ambush"
    ),
    CHAOS_DAEMONS_DATASHEETS_MODULE_PATH: "warhammer_40000_11th:chaos_daemons:datasheets",
    SHADOW_LEGION_RULE_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:rule"
    ),
    SHADOW_LEGION_ENHANCEMENTS_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:enhancements"
    ),
    SHADOW_LEGION_STRATAGEMS_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:stratagems"
    ),
    DAEMONIC_INCURSION_RULE_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:rule:warp_rifts"
    ),
    DAEMONIC_INCURSION_ENHANCEMENTS_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:enhancements"
    ),
    DAEMONIC_INCURSION_STRATAGEMS_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:daemonic_incursion:stratagems"
    ),
    BLOOD_LEGION_RULE_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:blood_legion:rule"
    ),
    BLOOD_LEGION_ENHANCEMENTS_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:blood_legion:enhancements"
    ),
    CAVALCADE_OF_CHAOS_RULE_MODULE_PATH: (
        "warhammer_40000_11th:chaos_daemons:detachment:cavalcade_of_chaos:rule"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.legion_of_excess.rule": (
        "warhammer_40000_11th:chaos_daemons:detachment:legion_of_excess:rule"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.legion_of_excess.enhancements": (
        "warhammer_40000_11th:chaos_daemons:detachment:legion_of_excess:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.legion_of_excess.stratagems": (
        "warhammer_40000_11th:chaos_daemons:detachment:legion_of_excess:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.plague_legion.rule": (
        "warhammer_40000_11th:chaos_daemons:detachment:plague_legion:rule"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.plague_legion.enhancements": (
        "warhammer_40000_11th:chaos_daemons:detachment:plague_legion:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.plague_legion.stratagems": (
        "warhammer_40000_11th:chaos_daemons:detachment:plague_legion:stratagems"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.scintillating_legion.rule": (
        "warhammer_40000_11th:chaos_daemons:detachment:scintillating_legion:rule"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.scintillating_legion.enhancements": (
        "warhammer_40000_11th:chaos_daemons:detachment:scintillating_legion:enhancements"
    ),
    f"{BASE_IMPORT_PATH}.chaos_daemons.detachments.scintillating_legion.stratagems": (
        "warhammer_40000_11th:chaos_daemons:detachment:scintillating_legion:stratagems"
    ),
    f"{WARPTIDE_MODULE_PATH}.manifest": (
        "warhammer_40000_11th:chaos_daemons:detachment:warptide:manifest"
    ),
    f"{WARPTIDE_MODULE_PATH}.rule": ("warhammer_40000_11th:chaos_daemons:detachment:warptide:rule"),
    f"{WARPTIDE_MODULE_PATH}.enhancements": (
        "warhammer_40000_11th:chaos_daemons:detachment:warptide:enhancements"
    ),
    f"{WARPTIDE_MODULE_PATH}.stratagems": (
        "warhammer_40000_11th:chaos_daemons:detachment:warptide:stratagems"
    ),
    f"{LORDS_OF_THE_WARP_MODULE_PATH}.manifest": (
        "warhammer_40000_11th:chaos_daemons:detachment:lords_of_the_warp:manifest"
    ),
    f"{LORDS_OF_THE_WARP_MODULE_PATH}.rule": (
        "warhammer_40000_11th:chaos_daemons:detachment:lords_of_the_warp:rule"
    ),
    f"{LORDS_OF_THE_WARP_MODULE_PATH}.enhancements": (
        "warhammer_40000_11th:chaos_daemons:detachment:lords_of_the_warp:enhancements"
    ),
    f"{LORDS_OF_THE_WARP_MODULE_PATH}.stratagems": (
        "warhammer_40000_11th:chaos_daemons:detachment:lords_of_the_warp:stratagems"
    ),
    f"{SPECTACLE_OF_SLAUGHTER_MODULE_PATH}.manifest": (
        "warhammer_40000_11th:emperors_children:detachment:spectacle_of_slaughter:manifest:rule_ir"
    ),
    f"{SPECTACLE_OF_SLAUGHTER_MODULE_PATH}.rule": (
        "warhammer_40000_11th:emperors_children:detachment:spectacle_of_slaughter:rule:generic_ir"
    ),
    f"{SPECTACLE_OF_SLAUGHTER_MODULE_PATH}.enhancements": (
        "warhammer_40000_11th:emperors_children:detachment:"
        "spectacle_of_slaughter:enhancements:rule_ir"
    ),
    f"{SPECTACLE_OF_SLAUGHTER_MODULE_PATH}.stratagems": (
        "warhammer_40000_11th:emperors_children:detachment:"
        "spectacle_of_slaughter:stratagems:rule_ir"
    ),
    f"{COURT_OF_THE_PHOENICIAN_MODULE_PATH}.manifest": (
        "warhammer_40000_11th:emperors_children:detachment:court_of_the_phoenician:manifest:rule_ir"
    ),
    f"{COURT_OF_THE_PHOENICIAN_MODULE_PATH}.rule": (
        "warhammer_40000_11th:emperors_children:detachment:court_of_the_phoenician:rule:rule_ir"
    ),
    f"{COURT_OF_THE_PHOENICIAN_MODULE_PATH}.enhancements": (
        "warhammer_40000_11th:emperors_children:detachment:"
        "court_of_the_phoenician:enhancements:rule_ir"
    ),
    f"{COURT_OF_THE_PHOENICIAN_MODULE_PATH}.stratagems": (
        "warhammer_40000_11th:emperors_children:detachment:"
        "court_of_the_phoenician:stratagems:rule_ir"
    ),
}
CURRENT_FACTION_MODULE_FILENAMES_BY_FACTION_ID = {
    "chaos-daemons": "july_2026",
    "emperors-children": "july_2026",
    "thousand-sons": "july_2026",
}


@dataclass(frozen=True, slots=True)
class GeneratedFile:
    path: Path
    content: str


def expected_generator_owned_files() -> tuple[GeneratedFile, ...]:
    files: list[GeneratedFile] = [
        GeneratedFile(path=GENERATED_MANIFEST_PATH, content=_generated_manifest_content())
    ]
    for faction_row in faction_detachments_2026_27.faction_rows():
        faction_module = module_name_for_id(faction_row.faction_id)
        faction_dir = EDITION_ROOT / faction_module
        files.extend(
            (
                GeneratedFile(path=faction_dir / "__init__.py", content=_package_init_content()),
                GeneratedFile(
                    path=faction_dir / "manifest.py",
                    content=_faction_manifest_content(
                        faction_module=faction_module,
                    ),
                ),
                GeneratedFile(
                    path=faction_dir / "detachments" / "__init__.py",
                    content=_package_init_content(),
                ),
            )
        )
    for detachment_row in faction_detachments_2026_27.detachment_rows():
        faction_module = module_name_for_id(detachment_row.faction_id)
        detachment_module = module_name_for_id(detachment_row.detachment_id)
        detachment_dir = EDITION_ROOT / faction_module / "detachments" / detachment_module
        files.extend(
            (
                GeneratedFile(path=detachment_dir / "__init__.py", content=_package_init_content()),
                GeneratedFile(
                    path=detachment_dir / "manifest.py",
                    content=_detachment_manifest_content(
                        faction_module=faction_module,
                        detachment_module=detachment_module,
                    ),
                ),
            )
        )
    return tuple(sorted(files, key=lambda generated_file: generated_file.path.as_posix()))


def expected_agent_owned_files() -> tuple[GeneratedFile, ...]:
    files: list[GeneratedFile] = []
    for faction_row in faction_detachments_2026_27.faction_rows():
        faction_module = module_name_for_id(faction_row.faction_id)
        faction_dir = EDITION_ROOT / faction_module
        for filename in AGENT_OWNED_FACTION_FILENAMES:
            role = filename.removesuffix(".py")
            files.append(
                GeneratedFile(
                    path=faction_dir / filename,
                    content=_agent_runtime_module_content(
                        contribution_id=f"warhammer_40000_11th:{faction_module}:{role}:scaffold"
                    ),
                )
            )
    for detachment_row in faction_detachments_2026_27.detachment_rows():
        faction_module = module_name_for_id(detachment_row.faction_id)
        detachment_module = module_name_for_id(detachment_row.detachment_id)
        detachment_dir = EDITION_ROOT / faction_module / "detachments" / detachment_module
        for filename in AGENT_OWNED_DETACHMENT_FILENAMES:
            role = filename.removesuffix(".py")
            files.append(
                GeneratedFile(
                    path=detachment_dir / filename,
                    content=_agent_runtime_module_content(
                        contribution_id=(
                            "warhammer_40000_11th:"
                            f"{faction_module}:detachment:{detachment_module}:{role}:scaffold"
                        )
                    ),
                )
            )
    return tuple(sorted(files, key=lambda generated_file: generated_file.path.as_posix()))


def expected_generated_files() -> tuple[GeneratedFile, ...]:
    return tuple(
        sorted(
            (*expected_generator_owned_files(), *expected_agent_owned_files()),
            key=lambda generated_file: generated_file.path.as_posix(),
        )
    )


def scaffold_runtime_module_paths() -> tuple[str, ...]:
    module_paths: list[str] = []
    for faction_row in faction_detachments_2026_27.faction_rows():
        faction_module = module_name_for_id(faction_row.faction_id)
        module_paths.extend(
            (
                f"{BASE_IMPORT_PATH}.{faction_module}.manifest",
                f"{BASE_IMPORT_PATH}.{faction_module}.army_rule",
            )
        )
    for detachment_row in faction_detachments_2026_27.detachment_rows():
        faction_module = module_name_for_id(detachment_row.faction_id)
        detachment_module = module_name_for_id(detachment_row.detachment_id)
        base = f"{BASE_IMPORT_PATH}.{faction_module}.detachments.{detachment_module}"
        module_paths.extend(
            (
                f"{base}.manifest",
                f"{base}.rule",
                f"{base}.enhancements",
                f"{base}.stratagems",
            )
        )
    return tuple(sorted(module_paths))


def contribution_id_for_module_path(module_path: str) -> str:
    implemented_contribution_id = IMPLEMENTED_CONTRIBUTION_IDS_BY_MODULE_PATH.get(module_path)
    if implemented_contribution_id is not None:
        return implemented_contribution_id
    prefix = f"{BASE_IMPORT_PATH}."
    if not module_path.startswith(prefix):
        raise ValueError("Scaffold module path must be inside the 11th Edition runtime package.")
    parts = module_path.removeprefix(prefix).split(".")
    if len(parts) == 2:
        faction_module, role = parts
        if role == "manifest":
            return f"warhammer_40000_11th:{faction_module}:faction_manifest:scaffold"
        if role == "army_rule":
            return f"warhammer_40000_11th:{faction_module}:army_rule:scaffold"
    if len(parts) == 4 and parts[1] == "detachments":
        faction_module, detachment_module, role = parts[0], parts[2], parts[3]
        return (
            f"warhammer_40000_11th:{faction_module}:detachment:{detachment_module}:{role}:scaffold"
        )
    raise ValueError(f"Unrecognized scaffold module path: {module_path}.")


def module_name_for_id(identifier: str) -> str:
    module_name = identifier.replace("-", "_")
    if module_name.isidentifier() and not keyword.iskeyword(module_name):
        return module_name
    return f"content_{module_name}"


def current_faction_module_path_for_id(faction_id: str) -> str:
    faction_module = module_name_for_id(faction_id)
    module_filename = CURRENT_FACTION_MODULE_FILENAMES_BY_FACTION_ID.get(faction_id, "manifest")
    return f"{BASE_IMPORT_PATH}.{faction_module}.{module_filename}"


def write_expected_files(*, force: bool = False) -> None:
    for generated_file in expected_generator_owned_files():
        generated_file.path.parent.mkdir(parents=True, exist_ok=True)
        generated_file.path.write_text(generated_file.content, encoding="utf-8", newline="\n")
    for generated_file in expected_agent_owned_files():
        generated_file.path.parent.mkdir(parents=True, exist_ok=True)
        if (
            force
            or not generated_file.path.exists()
            or PLACEHOLDER_MARKER in generated_file.path.read_text(encoding="utf-8")
        ):
            generated_file.path.write_text(generated_file.content, encoding="utf-8", newline="\n")


def stale_generated_files() -> tuple[str, ...]:
    stale: list[str] = []
    for generated_file in expected_generator_owned_files():
        current = (
            generated_file.path.read_text(encoding="utf-8") if generated_file.path.exists() else ""
        )
        if current != generated_file.content:
            stale.append(generated_file.path.relative_to(ROOT).as_posix())
    for generated_file in expected_agent_owned_files():
        export_error = _agent_owned_file_export_error(generated_file.path)
        if export_error is not None:
            relative_path = generated_file.path.relative_to(ROOT).as_posix()
            stale.append(f"{relative_path}: {export_error}")
    stale.extend(orphaned_generated_placeholder_files())
    return tuple(stale)


def diff_stale_files() -> str:
    chunks: list[str] = []
    for generated_file in expected_generator_owned_files():
        current = (
            generated_file.path.read_text(encoding="utf-8") if generated_file.path.exists() else ""
        )
        if current == generated_file.content:
            continue
        relative_path = generated_file.path.relative_to(ROOT).as_posix()
        chunks.extend(
            difflib.unified_diff(
                current.splitlines(),
                generated_file.content.splitlines(),
                fromfile=f"{relative_path}:current",
                tofile=f"{relative_path}:expected",
                lineterm="",
            )
        )
    return "\n".join(chunks)


def orphaned_generated_placeholder_files() -> tuple[str, ...]:
    expected_paths = {generated_file.path for generated_file in expected_agent_owned_files()}
    orphaned: list[str] = []
    if not EDITION_ROOT.exists():
        return ()
    for path in sorted(EDITION_ROOT.rglob("*.py")):
        if path in expected_paths:
            continue
        if PLACEHOLDER_MARKER in path.read_text(encoding="utf-8"):
            orphaned.append(path.relative_to(ROOT).as_posix())
    return tuple(orphaned)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate source-backed 11th Edition faction runtime scaffolds."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if generated scaffold files are stale without writing them.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite agent-owned scaffold files even after the placeholder marker is removed.",
    )
    args = parser.parse_args(argv)

    if args.check:
        stale = stale_generated_files()
        if stale:
            print("Generated faction runtime scaffold is stale:")
            for path in stale:
                print(f"- {path}")
            diff = diff_stale_files()
            if diff:
                print(diff)
            return 1
        return 0

    write_expected_files(force=args.force)
    return 0


def _package_init_content() -> str:
    return _generated_header()


def _agent_runtime_module_content(*, contribution_id: str) -> str:
    return (
        f"{_generated_header()}\n"
        "from warhammer40k_core.engine.faction_content.bundle import "
        "RuntimeContentContribution\n"
        "\n"
        f"{PLACEHOLDER_MARKER}\n"
        "\n"
        f"{_contribution_id_assignment(contribution_id)}\n"
        "\n"
        "\n"
        "def runtime_contribution() -> RuntimeContentContribution:\n"
        '    """Runtime load scaffold only.\n'
        "\n"
        "    Semantic execution must be supplied by source-backed RuleIR,\n"
        "    named handlers, event subscriptions, ability records, or Stratagem\n"
        "    handler bindings in implementation PRs.\n"
        '    """\n'
        "    return RuntimeContentContribution(contribution_id=CONTRIBUTION_ID)\n"
    )


def _faction_manifest_content(*, faction_module: str) -> str:
    contribution_id = f"warhammer_40000_11th:{faction_module}:faction_manifest:scaffold"
    datasheet_import = (
        "from .datasheets import runtime_contribution as datasheet_contribution\n"
        if faction_module == "chaos_daemons"
        else ""
    )
    contributions = (
        "        contributions=(army_rule_contribution(), datasheet_contribution()),\n"
        if faction_module == "chaos_daemons"
        else "        contributions=(army_rule_contribution(),),\n"
    )
    return (
        f"{_generated_header()}\n"
        "from warhammer40k_core.engine.faction_content.bundle import (\n"
        "    RuntimeContentContribution,\n"
        "    combine_runtime_content_contributions,\n"
        ")\n"
        "\n"
        "from .army_rule import runtime_contribution as army_rule_contribution\n"
        f"{datasheet_import}"
        "\n"
        f"{_contribution_id_assignment(contribution_id)}\n"
        "\n"
        "\n"
        "def runtime_contribution() -> RuntimeContentContribution:\n"
        "    return combine_runtime_content_contributions(\n"
        "        contribution_id=CONTRIBUTION_ID,\n"
        f"{contributions}"
        "    )\n"
    )


def _detachment_manifest_content(*, faction_module: str, detachment_module: str) -> str:
    contribution_id = contribution_id_for_module_path(
        f"{BASE_IMPORT_PATH}.{faction_module}.detachments.{detachment_module}.manifest"
    )
    return (
        f"{_generated_header()}\n"
        "from warhammer40k_core.engine.faction_content.bundle import (\n"
        "    RuntimeContentContribution,\n"
        "    combine_runtime_content_contributions,\n"
        ")\n"
        "\n"
        "from .enhancements import runtime_contribution as enhancements_contribution\n"
        "from .rule import runtime_contribution as rule_contribution\n"
        "from .stratagems import runtime_contribution as stratagems_contribution\n"
        "\n"
        f"{_contribution_id_assignment(contribution_id)}\n"
        "\n"
        "\n"
        "def runtime_contribution() -> RuntimeContentContribution:\n"
        "    return combine_runtime_content_contributions(\n"
        "        contribution_id=CONTRIBUTION_ID,\n"
        "        contributions=(\n"
        "            rule_contribution(),\n"
        "            enhancements_contribution(),\n"
        "            stratagems_contribution(),\n"
        "        ),\n"
        "    )\n"
    )


def _generated_manifest_content() -> str:
    current_faction_module_paths = "\n".join(
        (
            f'    "{row.faction_id}": f"{{_BASE}}.'
            f"{module_name_for_id(row.faction_id)}."
            f'{CURRENT_FACTION_MODULE_FILENAMES_BY_FACTION_ID.get(row.faction_id, "manifest")}",'
        )
        for row in faction_detachments_2026_27.faction_rows()
    )
    return (
        f"{_generated_header()}\n"
        "import keyword\n"
        "from collections.abc import Mapping\n"
        "from dataclasses import dataclass\n"
        "from types import MappingProxyType\n"
        "\n"
        "from warhammer40k_core.engine.faction_content.manifest import (\n"
        "    RuntimeContentManifestRow,\n"
        "    RuntimeContentModuleFamily,\n"
        "    RuntimeContentSemanticStatus,\n"
        "    RuntimeContentSupportStatus,\n"
        ")\n"
        "from warhammer40k_core.engine.phase import GameLifecycleError\n"
        "from warhammer40k_core.rules.source_packages.warhammer_40000_11th impo"
        "rt (\n"
        "    faction_detachments_2026_27,\n"
        "    faction_execution_2026_27,\n"
        ")\n"
        "\n"
        f'_BASE = "{BASE_IMPORT_PATH}"\n'
        "_SOURCE_IDENTITY = faction_execution_2026_27.source_package_identity_p"
        "ayload()\n"
        '_SOURCE_PACKAGE_ID = _SOURCE_IDENTITY["source_package_id"]\n'
        '_SOURCE_PACKAGE_HASH = _SOURCE_IDENTITY["source_payload_checksum_sha25'
        '6"]\n'
        "_EXECUTION_RECORDS = faction_execution_2026_27.execution_records()\n"
        "_CURRENT_FACTION_MODULE_PATHS = {\n"
        f"{current_faction_module_paths}\n"
        "}\n"
        "\n"
        "\n"
        "@dataclass(frozen=True, slots=True)\n"
        "class _ExecutionRecordIndex:\n"
        "    by_owner: Mapping[\n"
        "        tuple[str, str | None],\n"
        "        tuple[faction_execution_2026_27.Phase17FExecutionRecord, ...],"
        "\n"
        "    ]\n"
        "    by_rule: Mapping[\n"
        "        tuple[str, str | None, str | None, str],\n"
        "        tuple[faction_execution_2026_27.Phase17FExecutionRecord, ...],"
        "\n"
        "    ]\n"
        "    by_execution_id: Mapping[str, tuple[faction_execution_2026_27.Phas"
        "e17FExecutionRecord, ...]]\n"
        "\n"
        "\n"
        "def _execution_record_index(\n"
        "    records: tuple[faction_execution_2026_27.Phase17FExecutionRecord, "
        "...],\n"
        ") -> _ExecutionRecordIndex:\n"
        "    owners: dict[\n"
        "        tuple[str, str | None], list[faction_execution_2026_27.Phase17"
        "FExecutionRecord]\n"
        "    ] = {}\n"
        "    rules: dict[\n"
        "        tuple[str, str | None, str | None, str],\n"
        "        list[faction_execution_2026_27.Phase17FExecutionRecord],\n"
        "    ] = {}\n"
        "    execution_ids: dict[str, list[faction_execution_2026_27.Phase17FEx"
        "ecutionRecord]] = {}\n"
        "    for record in records:\n"
        "        owners.setdefault((record.faction_id, record.detachment_id), ["
        "]).append(record)\n"
        "        rules.setdefault(\n"
        "            (record.faction_id, record.detachment_id, record.rule_id, "
        "record.coverage_kind.value),\n"
        "            [],\n"
        "        ).append(record)\n"
        "        execution_ids.setdefault(record.execution_id, []).append(recor"
        "d)\n"
        "    return _ExecutionRecordIndex(\n"
        "        by_owner=MappingProxyType({key: tuple(values) for key, values "
        "in owners.items()}),\n"
        "        by_rule=MappingProxyType({key: tuple(values) for key, values i"
        "n rules.items()}),\n"
        "        by_execution_id=MappingProxyType(\n"
        "            {key: tuple(values) for key, values in execution_ids.items"
        "()}\n"
        "        ),\n"
        "    )\n"
        "\n"
        "\n"
        "def generated_runtime_content_rows() -> tuple[RuntimeContentManifestRo"
        "w, ...]:\n"
        "    execution_index = _execution_record_index(_EXECUTION_RECORDS)\n"
        "    return (\n"
        "        *tuple(\n"
        "            _faction_row(execution_index, row) for row in faction_deta"
        "chments_2026_27.faction_rows()\n"
        "        ),\n"
        "        *tuple(\n"
        "            _detachment_row(execution_index, row)\n"
        "            for row in faction_detachments_2026_27.detachment_rows()\n"
        "        ),\n"
        "        *_subrule_rows(execution_index),\n"
        "        *_pilot_runtime_content_rows(\n"
        "            execution_index,\n"
        "        ),\n"
        "    )\n"
        "\n"
        "\n"
        "def _faction_row(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        "    row: faction_detachments_2026_27.SourceFactionRow,\n"
        ") -> RuntimeContentManifestRow:\n"
        "    execution_record_ids = _execution_ids_for(\n"
        "        execution_index,\n"
        "        faction_id=row.faction_id,\n"
        "        detachment_id=None,\n"
        "    )\n"
        "    return _row(\n"
        "        execution_index,\n"
        "        content_id=row.faction_id,\n"
        "        family=RuntimeContentModuleFamily.FACTION,\n"
        "        source_ids=_source_ids_for(execution_index, faction_id=row.fac"
        "tion_id, detachment_id=None),\n"
        "        owner_faction_id=row.faction_id,\n"
        "        owner_detachment_id=None,\n"
        "        execution_record_ids=execution_record_ids,\n"
        "        module_path=_current_faction_module_path(row.faction_id),\n"
        "        semantic_status=_semantic_status_for_execution_ids(execution_i"
        "ndex, execution_record_ids),\n"
        "    )\n"
        "\n"
        "\n"
        "def _current_faction_module_path(faction_id: str) -> str:\n"
        "    try:\n"
        "        return _CURRENT_FACTION_MODULE_PATHS[faction_id]\n"
        "    except KeyError as exc:\n"
        "        raise GameLifecycleError(\n"
        '            "Generated runtime manifest has no current faction module '
        'mapping."\n'
        "        ) from exc\n"
        "\n"
        "\n"
        "def _detachment_row(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        "    row: faction_detachments_2026_27.SourceDetachmentRow,\n"
        ") -> RuntimeContentManifestRow:\n"
        "    faction_module = _module_name_for_id(row.faction_id)\n"
        "    detachment_module = _module_name_for_id(row.detachment_id)\n"
        "    execution_record_ids = _execution_ids_for(\n"
        "        execution_index,\n"
        "        faction_id=row.faction_id,\n"
        "        detachment_id=row.detachment_id,\n"
        "    )\n"
        "    return _row(\n"
        "        execution_index,\n"
        "        content_id=row.detachment_id,\n"
        "        family=RuntimeContentModuleFamily.DETACHMENT,\n"
        "        source_ids=_source_ids_for(\n"
        "            execution_index,\n"
        "            faction_id=row.faction_id,\n"
        "            detachment_id=row.detachment_id,\n"
        "        ),\n"
        "        owner_faction_id=row.faction_id,\n"
        "        owner_detachment_id=row.detachment_id,\n"
        "        execution_record_ids=execution_record_ids,\n"
        '        module_path=(f"{_BASE}.{faction_module}.detachments.{detachmen'
        't_module}.manifest"),\n'
        "        semantic_status=_semantic_status_for_execution_ids(execution_i"
        "ndex, execution_record_ids),\n"
        "    )\n"
        "\n"
        "\n"
        "def _subrule_rows(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        ") -> tuple[RuntimeContentManifestRow, ...]:\n"
        "    families = {\n"
        '        "detachment_enhancement": RuntimeContentModuleFamily.ENHANCEMENT,\n'
        '        "detachment_stratagem": RuntimeContentModuleFamily.STRATAGEM,\n'
        "    }\n"
        "    rows: list[RuntimeContentManifestRow] = []\n"
        "    for faction_id, detachment_id, rule_id, kind in execution_index.by_rule:\n"
        "        if kind not in families:\n"
        "            continue\n"
        "        if detachment_id is None or rule_id is None:\n"
        '            raise GameLifecycleError("Detachment subrule lacks a source identity'
        '.")\n'
        "        execution_ids = _executable_execution_ids_for_rule(\n"
        "            execution_index,\n"
        "            faction_id=faction_id,\n"
        "            detachment_id=detachment_id,\n"
        "            rule_id=rule_id,\n"
        "            coverage_kind=kind,\n"
        "        )\n"
        "        if not execution_ids:\n"
        "            continue\n"
        "        faction_module = _module_name_for_id(faction_id)\n"
        "        detachment_module = _module_name_for_id(detachment_id)\n"
        "        rows.append(\n"
        "            _row(\n"
        "                execution_index,\n"
        "                content_id=rule_id,\n"
        "                family=families[kind],\n"
        "                source_ids=_source_ids_for_rule(\n"
        "                    execution_index,\n"
        "                    faction_id=faction_id,\n"
        "                    detachment_id=detachment_id,\n"
        "                    rule_id=rule_id,\n"
        "                    coverage_kind=kind,\n"
        "                ),\n"
        "                owner_faction_id=faction_id,\n"
        "                owner_detachment_id=detachment_id,\n"
        "                execution_record_ids=execution_ids,\n"
        '                module_path=f"{_BASE}.{faction_module}.detachments.{detachment_m'
        'odule}.manifest",\n'
        "            )\n"
        "        )\n"
        "    return tuple(rows)\n"
        "\n"
        "\n"
        "def _pilot_runtime_content_rows(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        ") -> tuple[RuntimeContentManifestRow, ...]:\n"
        "    return (\n"
        "        _row(\n"
        "            execution_index,\n"
        '            content_id="plague-marines",\n'
        "            family=RuntimeContentModuleFamily.DATASHEET,\n"
        "            source_ids=_source_ids_for(\n"
        "                execution_index,\n"
        '                faction_id="death-guard",\n'
        "                detachment_id=None,\n"
        "            ),\n"
        '            owner_faction_id="death-guard",\n'
        "            owner_detachment_id=None,\n"
        '            execution_record_ids=_execution_ids_matching("death-guard:'
        'datasheet-intake"),\n'
        '            module_path=f"{_BASE}.death_guard.units.plague_marines",\n'
        "        ),\n"
        "        _row(\n"
        "            execution_index,\n"
        '            content_id="typhus",\n'
        "            family=RuntimeContentModuleFamily.DATASHEET,\n"
        "            source_ids=_source_ids_for(\n"
        "                execution_index,\n"
        '                faction_id="death-guard",\n'
        "                detachment_id=None,\n"
        "            ),\n"
        '            owner_faction_id="death-guard",\n'
        "            owner_detachment_id=None,\n"
        '            execution_record_ids=_execution_ids_matching("death-guard:'
        'datasheet-intake"),\n'
        '            module_path=f"{_BASE}.death_guard.units.typhus",\n'
        "        ),\n"
        "        _row(\n"
        "            execution_index,\n"
        '            content_id="plague-weapons",\n'
        "            family=RuntimeContentModuleFamily.WARGEAR,\n"
        "            source_ids=_source_ids_for(\n"
        "                execution_index,\n"
        '                faction_id="death-guard",\n'
        "                detachment_id=None,\n"
        "            ),\n"
        '            owner_faction_id="death-guard",\n'
        "            owner_detachment_id=None,\n"
        '            execution_record_ids=_execution_ids_matching("death-guard:'
        'datasheet-intake"),\n'
        '            module_path=f"{_BASE}.death_guard.wargear.plague_weapons",'
        "\n"
        '            dependency_ids=("plague-weapons:standard",),\n'
        "        ),\n"
        "        _row(\n"
        "            execution_index,\n"
        '            content_id="plague-weapons:standard",\n'
        "            family=RuntimeContentModuleFamily.WEAPON_PROFILE,\n"
        "            source_ids=_source_ids_for(\n"
        "                execution_index,\n"
        '                faction_id="death-guard",\n'
        "                detachment_id=None,\n"
        "            ),\n"
        '            owner_faction_id="death-guard",\n'
        "            owner_detachment_id=None,\n"
        '            execution_record_ids=_execution_ids_matching("death-guard:'
        'datasheet-intake"),\n'
        '            module_path=f"{_BASE}.death_guard.wargear.plague_weapons",'
        "\n"
        "        ),\n"
        "    )\n"
        "\n"
        "\n"
        "def _row(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        "    *,\n"
        "    content_id: str,\n"
        "    family: RuntimeContentModuleFamily,\n"
        "    source_ids: tuple[str, ...],\n"
        "    owner_faction_id: str | None,\n"
        "    owner_detachment_id: str | None,\n"
        "    execution_record_ids: tuple[str, ...],\n"
        "    module_path: str,\n"
        "    dependency_ids: tuple[str, ...] = (),\n"
        "    semantic_status: RuntimeContentSemanticStatus | None = None,\n"
        ") -> RuntimeContentManifestRow:\n"
        "    return RuntimeContentManifestRow(\n"
        "        content_id=content_id,\n"
        "        family=family,\n"
        "        source_ids=source_ids,\n"
        "        owner_faction_id=owner_faction_id,\n"
        "        owner_detachment_id=owner_detachment_id,\n"
        "        source_package_id=_SOURCE_PACKAGE_ID,\n"
        "        source_package_hash=_SOURCE_PACKAGE_HASH,\n"
        "        execution_record_ids=execution_record_ids,\n"
        "        module_path=module_path,\n"
        "        support_status=RuntimeContentSupportStatus.SUPPORTED,\n"
        "        dependency_ids=dependency_ids,\n"
        "        semantic_status=(\n"
        "            _semantic_status_for_execution_ids(execution_index, execut"
        "ion_record_ids)\n"
        "            if semantic_status is None\n"
        "            else semantic_status\n"
        "        ),\n"
        "    )\n"
        "\n"
        "\n"
        "def _semantic_status_for_execution_ids(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        "    execution_record_ids: tuple[str, ...],\n"
        ") -> RuntimeContentSemanticStatus:\n"
        "    if not execution_record_ids:\n"
        "        return RuntimeContentSemanticStatus.PLACEHOLDER\n"
        "    execution_record_id_set = frozenset(execution_record_ids)\n"
        "    records = tuple(\n"
        "        record\n"
        "        for execution_id in execution_record_id_set\n"
        "        for record in execution_index.by_execution_id.get(execution_id"
        ", ())\n"
        "    )\n"
        "    if len(records) != len(execution_record_ids):\n"
        "        raise GameLifecycleError(\n"
        '            "Generated runtime manifest references unknown Phase 17F e'
        'xecution IDs."\n'
        "        )\n"
        "    executable_count = sum(not record.is_blocked for record in records)\n"
        "    if executable_count == len(records):\n"
        "        return RuntimeContentSemanticStatus.IMPLEMENTED\n"
        "    if executable_count > 0:\n"
        "        return RuntimeContentSemanticStatus.PARTIAL\n"
        "    return RuntimeContentSemanticStatus.PLACEHOLDER\n"
        "\n"
        "\n"
        "def _execution_ids_for(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        "    *,\n"
        "    faction_id: str,\n"
        "    detachment_id: str | None,\n"
        ") -> tuple[str, ...]:\n"
        "    return tuple(\n"
        "        sorted(\n"
        "            record.execution_id\n"
        "            for record in execution_index.by_owner.get((faction_id, de"
        "tachment_id), ())\n"
        "            if record.faction_id == faction_id and record.detachment_i"
        "d == detachment_id\n"
        "        )\n"
        "    )\n"
        "\n"
        "\n"
        "def _execution_ids_matching(token: str) -> tuple[str, ...]:\n"
        "    return tuple(\n"
        "        sorted(record.execution_id for record in _EXECUTION_RECORDS if"
        " token in record.execution_id)\n"
        "    )\n"
        "\n"
        "\n"
        "def _executable_execution_ids_for_rule(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        "    *,\n"
        "    faction_id: str,\n"
        "    detachment_id: str | None,\n"
        "    rule_id: str,\n"
        "    coverage_kind: str,\n"
        ") -> tuple[str, ...]:\n"
        "    return tuple(\n"
        "        sorted(\n"
        "            record.execution_id\n"
        "            for record in execution_index.by_rule.get(\n"
        "                (faction_id, detachment_id, rule_id, coverage_kind), ()\n"
        "            )\n"
        "            if record.faction_id == faction_id\n"
        "            and record.detachment_id == detachment_id\n"
        "            and record.rule_id == rule_id\n"
        "            and record.coverage_kind.value == coverage_kind\n"
        "            and not record.is_blocked\n"
        "        )\n"
        "    )\n"
        "\n"
        "\n"
        "def _source_ids_for(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        "    *,\n"
        "    faction_id: str,\n"
        "    detachment_id: str | None,\n"
        ") -> tuple[str, ...]:\n"
        "    source_ids = {\n"
        "        source_id\n"
        "        for record in execution_index.by_owner.get((faction_id, detach"
        "ment_id), ())\n"
        "        if record.faction_id == faction_id and record.detachment_id =="
        " detachment_id\n"
        "        for source_id in record.source_ids\n"
        "    }\n"
        "    return tuple(sorted(source_ids))\n"
        "\n"
        "\n"
        "def _source_ids_for_rule(\n"
        "    execution_index: _ExecutionRecordIndex,\n"
        "    *,\n"
        "    faction_id: str,\n"
        "    detachment_id: str | None,\n"
        "    rule_id: str,\n"
        "    coverage_kind: str,\n"
        ") -> tuple[str, ...]:\n"
        "    source_ids = {\n"
        "        source_id\n"
        "        for record in execution_index.by_rule.get(\n"
        "            (faction_id, detachment_id, rule_id, coverage_kind), ()\n"
        "        )\n"
        "        if record.faction_id == faction_id\n"
        "        and record.detachment_id == detachment_id\n"
        "        and record.rule_id == rule_id\n"
        "        and record.coverage_kind.value == coverage_kind\n"
        "        for source_id in record.source_ids\n"
        "    }\n"
        "    return tuple(sorted(source_ids))\n"
        "\n"
        "\n"
        "def _module_name_for_id(identifier: str) -> str:\n"
        '    module_name = identifier.replace("-", "_")\n'
        "    if module_name.isidentifier() and not keyword.iskeyword(module_nam"
        "e):\n"
        "        return module_name\n"
        '    return f"content_{module_name}"\n'
    )


def _generated_header() -> str:
    return (
        "# Generated by tools/generate_faction_content_scaffold.py.\n"
        "# Regenerate with `uv run python tools/generate_faction_content_scaffold.py`.\n"
        "from __future__ import annotations\n"
    )


def _contribution_id_assignment(contribution_id: str) -> str:
    single_line = f'CONTRIBUTION_ID = "{contribution_id}"'
    if len(single_line) <= 100:
        return single_line
    parts = "\n".join(f'        "{part}",' for part in contribution_id.split(":"))
    return f'CONTRIBUTION_ID = ":".join(\n    (\n{parts}\n    )\n)'


def _agent_owned_file_export_error(path: Path) -> str | None:
    if not path.exists():
        return "missing"
    text = path.read_text(encoding="utf-8")
    try:
        module_ast = ast.parse(text)
    except SyntaxError as exc:
        line_number = "unknown" if exc.lineno is None else str(exc.lineno)
        return f"invalid Python syntax at line {line_number}"
    if not any(_is_contribution_id_assignment(node) for node in module_ast.body):
        return "missing CONTRIBUTION_ID export"
    if not any(
        isinstance(node, ast.FunctionDef) and node.name == "runtime_contribution"
        for node in module_ast.body
    ):
        return "missing runtime_contribution() export"
    return None


def _is_contribution_id_assignment(node: ast.stmt) -> bool:
    if isinstance(node, ast.Assign):
        return any(
            isinstance(target, ast.Name) and target.id == "CONTRIBUTION_ID"
            for target in node.targets
        )
    return (
        isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "CONTRIBUTION_ID"
    )


if __name__ == "__main__":
    raise SystemExit(main())
