from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING or __package__:
    from tools import aeldari_datasheet_semantic_coverage
else:
    import aeldari_datasheet_semantic_coverage
from warhammer40k_core.rules import selected_source_index, wahapedia_schema
from warhammer40k_core.rules.selected_source_index import build_selected_source_index
from warhammer40k_core.rules.source_overlay import (
    SourceOverlayPack,
    SourceOverlayPackPayload,
    SourceReleaseManifest,
    SourceReleaseManifestPayload,
    apply_source_release_overlays,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_banshee_eldrad_2026_11 as banshee_eldrad,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_current_2026_11 as aeldari_current,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_foot_warlock_v1008 as foot_warlock,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_vyper_title_2026_10 as vyper_title_overlay,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_maulerfiend_datasheet_overlay_2026_07 as maulerfiend_overlay,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_space_marines_defiler_datasheet_overlay_2026_07 as csm_defiler_overlay,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    daemons_native_2026_11 as daemons_native,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    emperors_children_current_2026_11 as ec_current,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    emperors_children_datasheet_overlay_2026_06 as emperors_children_overlay,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    emperors_children_profiles_2026_10 as emperors_children_profiles,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    emperors_children_sorcerer_2026_11 as sorcerer_current,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    starfang_keyword_2026_11 as starfang_keyword,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    thousand_sons_defiler_datasheet_overlay_2026_07 as chaos_defiler_overlay,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    wave_serpent_frame_2026_11 as wave_frame,
)
from warhammer40k_core.rules.wahapedia_bridge_rows import BridgeSourceArtifact
from warhammer40k_core.rules.wahapedia_schema import (
    WahapediaJsonArtifact,
    WahapediaJsonArtifactPayload,
)

REQUIRED_TABLES = (
    "Abilities",
    "Datasheets",
    "Datasheets_abilities",
    "Datasheets_keywords",
    "Datasheets_leader",
    "Datasheets_models",
    "Datasheets_models_cost",
    "Datasheets_options",
    "Datasheets_unit_composition",
    "Datasheets_wargear",
    "Factions",
)


def load_source_artifacts(source_json_dir: Path) -> tuple[WahapediaJsonArtifact, ...]:
    if not source_json_dir.is_dir():
        raise ValueError("Ability support matrix source JSON directory must exist.")
    artifacts: list[WahapediaJsonArtifact] = []
    for table_name in REQUIRED_TABLES:
        artifact_path = source_json_dir / f"{table_name}.json"
        payload = json.loads(artifact_path.read_text(encoding="utf-8"))
        if type(payload) is not dict:
            raise ValueError("Wahapedia source artifact JSON must contain an object.")
        artifacts.append(
            WahapediaJsonArtifact.from_payload(cast(WahapediaJsonArtifactPayload, payload))
        )
    return tuple(artifacts)


def load_before_wave_frame_sources(source_json_dir: Path) -> tuple[BridgeSourceArtifact, ...]:
    artifacts = load_source_artifacts(source_json_dir)
    chaos_overlaid_artifacts = apply_source_release_overlays(
        source_artifacts=artifacts,
        release_manifest=chaos_defiler_overlay.source_release_manifest(),
        overlay_packs=(chaos_defiler_overlay.overlay_pack(),),
    )
    csm_overlaid_artifacts = apply_source_release_overlays(
        source_artifacts=chaos_overlaid_artifacts,
        release_manifest=csm_defiler_overlay.source_release_manifest(),
        overlay_packs=(csm_defiler_overlay.overlay_pack(),),
    )
    emperors_children_overlaid_artifacts = apply_source_release_overlays(
        source_artifacts=csm_overlaid_artifacts,
        release_manifest=emperors_children_overlay.source_release_manifest(),
        overlay_packs=(emperors_children_overlay.overlay_pack(),),
    )
    current_ec_artifacts = apply_source_release_overlays(
        source_artifacts=emperors_children_overlaid_artifacts,
        release_manifest=emperors_children_profiles.source_release_manifest(),
        overlay_packs=(emperors_children_profiles.overlay_pack(),),
    )
    latest_ec_artifacts = apply_source_release_overlays(
        source_artifacts=current_ec_artifacts,
        release_manifest=ec_current.source_release_manifest(),
        overlay_packs=(ec_current.overlay_pack(),),
    )
    sorcerer_artifacts = apply_source_release_overlays(
        source_artifacts=latest_ec_artifacts,
        release_manifest=sorcerer_current.source_release_manifest(),
        overlay_packs=(sorcerer_current.overlay_pack(),),
    )
    maulerfiend_overlaid_artifacts = apply_source_release_overlays(
        source_artifacts=sorcerer_artifacts,
        release_manifest=maulerfiend_overlay.source_release_manifest(),
        overlay_packs=(maulerfiend_overlay.overlay_pack(),),
    )
    aeldari_overlay_pack = SourceOverlayPack.from_payload(
        cast(
            SourceOverlayPackPayload,
            json.loads(
                aeldari_datasheet_semantic_coverage.OVERLAY_PACK_PATH.read_text(encoding="utf-8")
            ),
        )
    )
    aeldari_tacoma_overlay_pack = SourceOverlayPack.from_payload(
        cast(
            SourceOverlayPackPayload,
            json.loads(
                aeldari_datasheet_semantic_coverage.TACOMA_OVERLAY_PACK_PATH.read_text(
                    encoding="utf-8"
                )
            ),
        )
    )
    aeldari_july_overlay_pack = SourceOverlayPack.from_payload(
        cast(
            SourceOverlayPackPayload,
            json.loads(
                aeldari_datasheet_semantic_coverage.JULY_OVERLAY_PACK_PATH.read_text(
                    encoding="utf-8"
                )
            ),
        )
    )
    aeldari_release_manifest = SourceReleaseManifest.from_payload(
        cast(
            SourceReleaseManifestPayload,
            json.loads(
                aeldari_datasheet_semantic_coverage.RELEASE_MANIFEST_PATH.read_text(
                    encoding="utf-8"
                )
            ),
        )
    )
    aeldari_overlaid_artifacts = apply_source_release_overlays(
        source_artifacts=maulerfiend_overlaid_artifacts,
        release_manifest=aeldari_release_manifest,
        overlay_packs=(
            aeldari_overlay_pack,
            aeldari_tacoma_overlay_pack,
            aeldari_july_overlay_pack,
        ),
    )
    titled_aeldari_artifacts = apply_source_release_overlays(
        source_artifacts=aeldari_overlaid_artifacts,
        release_manifest=vyper_title_overlay.source_release_manifest(),
        overlay_packs=(vyper_title_overlay.overlay_pack(),),
    )
    current_aeldari_artifacts = apply_source_release_overlays(
        source_artifacts=titled_aeldari_artifacts,
        release_manifest=aeldari_current.source_release_manifest(),
        overlay_packs=(aeldari_current.overlay_pack(),),
    )
    banshee_eldrad_artifacts = apply_source_release_overlays(
        source_artifacts=current_aeldari_artifacts,
        release_manifest=banshee_eldrad.source_release_manifest(),
        overlay_packs=(banshee_eldrad.overlay_pack(),),
    )
    return apply_source_release_overlays(
        source_artifacts=banshee_eldrad_artifacts,
        release_manifest=starfang_keyword.source_release_manifest(),
        overlay_packs=(starfang_keyword.overlay_pack(),),
    )


def load_before_daemons_native_sources(source_json_dir: Path) -> tuple[BridgeSourceArtifact, ...]:
    return wave_frame.apply_current_frame(load_before_wave_frame_sources(source_json_dir))


def load_ability_support_sources(source_json_dir: Path) -> tuple[BridgeSourceArtifact, ...]:
    prior = daemons_native.apply_current_daemons(
        load_before_daemons_native_sources(source_json_dir)
    )
    return apply_source_release_overlays(
        source_artifacts=prior,
        release_manifest=foot_warlock.source_release_manifest(),
        overlay_packs=(foot_warlock.overlay_pack(),),
    )


def ability_support_index_inputs(source_json_dir: Path) -> tuple[Path, ...]:
    """Bind all source-processing code and authoritative bytes, including overlays.

    Hash bytes rather than timestamps. Conservative rules/core invalidation also
    catches added/deleted source-processing modules. Absolute paths intentionally
    require regeneration after moving a checkout.
    """
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        daemons_final_four_2026_11 as final_four,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        daemons_next_three_2026_11 as next_three,
    )

    rules = Path(wahapedia_schema.__file__).resolve().parent
    repo = rules.parents[2]
    coverage = aeldari_datasheet_semantic_coverage
    return tuple(
        sorted(
            {
                *(source_json_dir / f"{table}.json" for table in REQUIRED_TABLES),
                *rules.rglob("*.py"),
                *(rules.parent / "core").rglob("*.py"),
                rules.parent / "geometry" / "validation.py",
                Path(selected_source_index.__file__).resolve(),
                Path(__file__).resolve(),
                Path(coverage.__file__).resolve(),
                repo / "uv.lock",
                repo / "pyproject.toml",
                coverage.OVERLAY_PACK_PATH,
                coverage.TACOMA_OVERLAY_PACK_PATH,
                coverage.JULY_OVERLAY_PACK_PATH,
                coverage.RELEASE_MANIFEST_PATH,
                Path(vyper_title_overlay.__file__).with_name(vyper_title_overlay.ARTIFACT_NAME),
                Path(ec_current.__file__).with_name(ec_current.ARTIFACT_NAME),
                Path(aeldari_current.__file__).with_name(aeldari_current.ARTIFACT_NAME),
                Path(foot_warlock.__file__).parent / foot_warlock.ARTIFACT_NAME,
                Path(foot_warlock.__file__).parent / "december_2026" / "observations.json",
                Path(banshee_eldrad.__file__).with_name(banshee_eldrad.ARTIFACT_NAME),
                Path(banshee_eldrad.__file__).with_name(banshee_eldrad.AUDIT_ARTIFACT_NAME),
                Path(aeldari_current.__file__).with_name(aeldari_current.AUDIT_ARTIFACT_NAME),
                Path(starfang_keyword.__file__).with_name(starfang_keyword.ARTIFACT_NAME),
                Path(starfang_keyword.__file__).with_name(starfang_keyword.AUDIT_ARTIFACT_NAME),
                Path(wave_frame.__file__).with_name(wave_frame.ARTIFACT_NAME),
                Path(wave_frame.__file__).with_name(wave_frame.AUDIT_ARTIFACT_NAME),
                Path(daemons_native.__file__).with_name(daemons_native.ARTIFACT_NAME),
                Path(daemons_native.__file__).with_name(daemons_native.AUDIT_ARTIFACT_NAME),
                Path(next_three.__file__).with_name(next_three.AUDIT_ARTIFACT_NAME),
                Path(final_four.__file__).with_name(final_four.AUDIT_ARTIFACT_NAME),
                rules / "source_authority_registry.json",
                rules / "source_packages/warhammer_40000_11th/december_2026/observations.json",
                rules / "source_packages/warhammer_40000_11th/mfm_2026_12.py",
                rules
                / "source_packages"
                / "warhammer_40000_11th"
                / "selected_model_hit_current_2026_11.json",
                Path(sorcerer_current.__file__).with_name(sorcerer_current.ARTIFACT_NAME),
                Path(emperors_children_profiles.__file__).with_name(
                    emperors_children_profiles.ARTIFACT_NAME
                ),
            }
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build validated selected-army source partitions.")
    parser.add_argument("source_json_dir", type=Path)
    parser.add_argument(
        "index_dir", type=Path, help="New directory; existing indexes are never overwritten."
    )
    args = parser.parse_args()
    build_selected_source_index(
        args.index_dir,
        input_files=ability_support_index_inputs(args.source_json_dir),
        load_sources=lambda: load_ability_support_sources(args.source_json_dir),
    )


if __name__ == "__main__":
    main()
