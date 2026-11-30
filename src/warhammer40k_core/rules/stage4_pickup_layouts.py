"""Load immutable, separately registered Stage 4 pickup layout sources."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import cast

from warhammer40k_core.core.mission_matrix import (
    PICKUP_LAYOUT_PACK_PREFIX,
    PICKUP_LAYOUT_SOURCE_SCHEMA,
    MissionSourceStatus,
    PrimaryMissionMatrixCell,
)
from warhammer40k_core.core.missions import (
    BattlefieldLayoutDefinition,
    DeploymentMapDefinition,
    MissionPackDefinition,
    MissionPackError,
    MissionPoolEntry,
    ObjectiveMarkerRole,
)
from warhammer40k_core.core.terrain_layouts import TerrainLayoutTemplate

REGISTRY = Path(__file__).with_name("stage4_pickup_layout_registry.json")
REGISTRY_SCHEMA = "stage4-pickup-layout-registry-v2"
LINKED_RULESET_PROFILE = "core-v2-phase14a-ca2026-27"
BOARD_ORIENTATION = "x_right_along_44_inch_edge_y_up_along_60_inch_edge"


@dataclass(frozen=True, slots=True)
class PickupLayout:
    record_id: str
    dispositions: tuple[str, str]
    primary_missions: tuple[str, str]
    layout: BattlefieldLayoutDefinition


@dataclass(frozen=True, slots=True)
class PickupLayoutRelease:
    release_id: str
    sha256: str
    author: str
    source_reference: str
    scoring_source_sha256: str
    records: tuple[PickupLayout, ...]

    @property
    def pack_id(self) -> str:
        return f"{PICKUP_LAYOUT_PACK_PREFIX}{self.release_id}"


def _record(value: object, fields: set[str]) -> dict[str, object]:
    if not isinstance(value, dict) or set(cast(dict[str, object], value)) != fields:
        raise MissionPackError("Pickup layout data has missing or unexpected fields.")
    return cast(dict[str, object], value)


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(pairs) != len(result):
        raise MissionPackError("Pickup layout data has a duplicate JSON key.")
    return result


def _decode(data: bytes) -> object:
    return json.loads(data, object_pairs_hook=_pairs)


def _text(value: object) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise MissionPackError("Pickup layout source text is missing or malformed.")
    return value


def _token(value: object) -> str:
    token = _text(value)
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", token) is None:
        raise MissionPackError("Pickup layout IDs must be lowercase hyphenated tokens.")
    return token


def _digest(value: object) -> str:
    token = _text(value)
    if re.fullmatch(r"[0-9a-f]{64}", token) is None:
        raise MissionPackError("Pickup layout SHA-256 is malformed.")
    return token


def _rows(value: object) -> list[object]:
    if not isinstance(value, list):
        raise MissionPackError("Pickup layout records must be a list.")
    return cast(list[object], value)


def _pair(value: object) -> tuple[str, str]:
    rows = _rows(value)
    if len(rows) != 2:
        raise MissionPackError("Pickup layout must declare both directional assignments.")
    return _token(rows[0]), _token(rows[1])


def _layout(value: object, release_id: str) -> PickupLayout:
    record = _record(value, {"record_id", "dispositions", "primary_missions", "layout"})
    record_id = _token(record["record_id"])
    identity = f"{PICKUP_LAYOUT_PACK_PREFIX}{release_id}:{record_id}"
    layout = BattlefieldLayoutDefinition.from_payload(record["layout"])
    if layout.to_payload() != record["layout"]:
        raise MissionPackError("Pickup layout must provide canonical, complete geometry.")
    if (
        layout.battlefield_layout_id != identity
        or layout.terrain_layout_id != identity
        or layout.deployment_map_id != f"{identity}:deployment"
        or layout.source_id != identity
        or layout.coordinate_origin != "bottom_left"
        or layout.coordinate_orientation != BOARD_ORIENTATION
        or (layout.battlefield_width_inches, layout.battlefield_depth_inches) != (44, 60)
    ):
        raise MissionPackError("Pickup layout identity or board coordinate frame drifted.")
    if any(
        not item.source_id.startswith(f"{identity}:")
        for group in (
            layout.objective_markers,
            layout.battlefield_regions,
            layout.terrain_areas,
            layout.terrain_feature_placements,
            layout.objective_terrain_areas,
        )
        for item in group
    ) or any(area.source_layout_id != identity for area in layout.terrain_areas):
        raise MissionPackError("Pickup geometry must carry its own layout provenance.")
    if {marker.objective_marker_id for marker in layout.objective_markers} != {
        link.objective_marker_id for link in layout.objective_terrain_areas
    } or not any(
        link.objective_role in {ObjectiveMarkerRole.CENTRAL, ObjectiveMarkerRole.EXPANSION}
        for link in layout.objective_terrain_areas
    ):
        raise MissionPackError(
            "Pickup layout needs complete terrain links and a non-home objective."
        )
    return PickupLayout(
        record_id, _pair(record["dispositions"]), _pair(record["primary_missions"]), layout
    )


def read_pickup_release(data: bytes, *, expected_sha256: str) -> PickupLayoutRelease:
    if sha256(data).hexdigest() != _digest(expected_sha256):
        raise MissionPackError("Pickup layout release SHA-256 drifted.")
    body = _record(
        _decode(data),
        {
            "schema",
            "release_id",
            "author",
            "source_reference",
            "ruleset_profile",
            "scoring_source_sha256",
            "records",
        },
    )
    if (
        body["schema"] != PICKUP_LAYOUT_SOURCE_SCHEMA
        or body["ruleset_profile"] != LINKED_RULESET_PROFILE
    ):
        raise MissionPackError("Unknown pickup layout schema or linked terrain ruleset profile.")
    release_id = _token(body["release_id"])
    records = tuple(_layout(row, release_id) for row in _rows(body["records"]))
    ids = tuple(row.record_id for row in records)
    if not ids or ids != tuple(sorted(set(ids))):
        raise MissionPackError("Pickup layout record IDs must be unique and sorted.")
    return PickupLayoutRelease(
        release_id,
        expected_sha256,
        _text(body["author"]),
        _text(body["source_reference"]),
        _digest(body["scoring_source_sha256"]),
        records,
    )


def load_pickup_releases(registry: Path | None = None) -> tuple[PickupLayoutRelease, ...]:
    path = REGISTRY if registry is None else registry
    data = _record(_decode(path.read_bytes()), {"schema", "releases"})
    if data["schema"] != REGISTRY_SCHEMA:
        raise MissionPackError("Unknown pickup layout registry schema.")
    releases: list[PickupLayoutRelease] = []
    for value in _rows(data["releases"]):
        row = _record(value, {"release_id", "sha256"})
        release_id = _token(row["release_id"])
        release = read_pickup_release(
            path.with_name(f"stage4_pickup_layout_{release_id}.json").read_bytes(),
            expected_sha256=_digest(row["sha256"]),
        )
        if release.release_id != release_id:
            raise MissionPackError("Pickup layout registry and release IDs differ.")
        releases.append(release)
    ids = tuple(release.release_id for release in releases)
    if ids != tuple(sorted(set(ids))):
        raise MissionPackError("Pickup release IDs must be unique and sorted.")
    return tuple(releases)


def pickup_pack_from_release(
    *,
    base: MissionPackDefinition,
    release: PickupLayoutRelease,
    deployment_maps: tuple[DeploymentMapDefinition, ...],
    terrain_layouts: tuple[TerrainLayoutTemplate, ...],
) -> MissionPackDefinition:
    if base.source_package.source_commit_or_import_hash != release.scoring_source_sha256:
        raise MissionPackError("Pickup release scoring source is not the pinned mission import.")
    layouts_by_pair: dict[tuple[str, str], list[str]] = {}
    pools: list[MissionPoolEntry] = []
    for row in release.records:
        a, b = row.dispositions
        layout = row.layout
        for pair, primary in zip(((a, b), (b, a)), row.primary_missions, strict=True):
            cell = base.primary_mission_matrix_cell(
                player_force_disposition_id=pair[0], opponent_force_disposition_id=pair[1]
            )
            if (
                cell.source_status is not MissionSourceStatus.IMPLEMENTED
                or cell.primary_mission_id != primary
            ):
                raise MissionPackError("Pickup release directional Primary assignment drifted.")
        for pair in dict.fromkeys(((a, b), (b, a))):
            layouts_by_pair.setdefault(pair, []).append(layout.battlefield_layout_id)
        pools.append(
            MissionPoolEntry(
                mission_pool_entry_id=f"{layout.battlefield_layout_id}:pool",
                player_force_disposition_id=a,
                opponent_force_disposition_id=b,
                player_primary_mission_id=row.primary_missions[0],
                opponent_primary_mission_id=row.primary_missions[1],
                deployment_map_id=layout.deployment_map_id,
                terrain_layout_ids=(layout.terrain_layout_id,),
                source_id=f"{layout.source_id}:pool",
            )
        )
    cells = tuple(
        PrimaryMissionMatrixCell(
            player_force_disposition_id=cell.player_force_disposition_id,
            opponent_force_disposition_id=cell.opponent_force_disposition_id,
            primary_mission_id=cell.primary_mission_id,
            battlefield_layout_ids=tuple(ids),
            source_status=cell.source_status,
            source_id=cell.source_id,
            variable_layout_count=True,
        )
        for cell in base.primary_mission_matrix_cells
        if (
            ids := layouts_by_pair.get(
                (cell.player_force_disposition_id, cell.opponent_force_disposition_id)
            )
        )
        is not None
    )
    dispositions = {disposition for pair in layouts_by_pair for disposition in pair}
    title = f"Original pickup layouts ({release.release_id})"
    return replace(
        base,
        mission_pack_id=release.pack_id,
        name=title,
        source_id=release.pack_id,
        source_version=release.release_id,
        source_package=replace(
            base.source_package,
            mission_pack_id=release.pack_id,
            source_package_id=release.pack_id,
            source_title=title,
            source_version=release.release_id,
            source_commit_or_import_hash=release.sha256,
            imported_at_schema_version=PICKUP_LAYOUT_SOURCE_SCHEMA,
        ),
        force_dispositions=tuple(
            d for d in base.force_dispositions if d.force_disposition_id in dispositions
        ),
        primary_mission_matrix_cells=cells,
        mission_pool_entries=tuple(pools),
        deployment_maps=deployment_maps,
        terrain_layout_templates=terrain_layouts,
        battlefield_layouts=tuple(record.layout for record in release.records),
        mission_deck=replace(
            base.mission_deck,
            deployment_map_ids=tuple(
                deployment.deployment_map_id for deployment in deployment_maps
            ),
        ),
    )
