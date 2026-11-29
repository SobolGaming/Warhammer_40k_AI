"""Static geometry and historical admission inputs for Stage 4. This module starts no game."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
from math import hypot
from pathlib import Path
from typing import Any

from shapely.geometry import Polygon

from scripts import stage4_layout_intake as old
from scripts import stage4_split_objective as split
from warhammer40k_core.ai.player_policy import payload_digest
from warhammer40k_core.ai.screen_movement_candidates import _DIRECTIONS, _DISTANCE_FRACTIONS
from warhammer40k_core.core.missions import MissionPackDefinition
from warhammer40k_core.engine.mission_setup import MissionSetup, instantiate_terrain_layout_template
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_layouts_2026_06,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_primary_scoring_2026_06 as scoring,
)

type Row = dict[str, Any]
type XY = tuple[float, float]
type Ring = tuple[XY, ...]
type Footprint = tuple[Ring, ...]
type Footprints = tuple[Footprint, ...]
type CanonicalShape = tuple[Ring, tuple[Ring, ...]]
type CanonicalShapes = tuple[CanonicalShape, ...]
type LocalKey = tuple[CanonicalShapes, CanonicalShapes, tuple[XY, ...]]

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "docs/stage4-authored-screen-hold-candidates.json"
BATCH_RECIPE = ROOT / "docs/stage4-layout-batch-recipe.json"
SEED_NAMESPACE = "stage4-movement-comparison-v1"
PAGES = (21, 28, 30, 39, 47, 32, 22)
STRATA = ("held", "held", "held", "held", "empty", "empty", "contested")
GAPS = {"held": [1, 0], "empty": [0, 0], "contested": [2, 2]}
ARCHIVE_COMMIT = "c850b7faca391901137c526b96673205c8cb876f"
ARCHIVE_TREE = "e9fa6e3a5ab4ef2692621370fd62af997dbab705"
ARCHIVE_PLAN = "580f3ea08f1cd37401713eaf28573fde2f3a4eb154a1e463853a490dce76f0e4"
ARCHIVE_FILES = {
    "recipe": (
        "stage4-layout-prospective-recipe.json",
        "4d87c7072953373725f9db6c2d67c7d9b27f64d966d907a810152071a7cfd49d",
    ),
    "provenance": (
        "stage4-layout-prospective-provenance.json",
        "1291289098ac9a15cdc8d30f9ea9b153db7ad35ee8d27b1a9c637a31672c010f",
    ),
    "receipt": (
        "stage4-reserve-run-52239190889/batch.stdout.json",
        "cfeaad759c7516ec0a06e74fd4304e891a912ffa2f3e14ceaef6b3379578a68a",
    ),
}
PREFIX_FIELDS = ("origin_sha256", "event_prefix_sha256", "decision_prefix_sha256")
REFLECTIONS = tuple(product((False, True), repeat=2))
LOCAL_TRANSFORMS = tuple(product((False, True), repeat=3))
need = old.need


def digest(value: object) -> str:
    """Hash the footprint format's canonical UTF-8 JSON, including float decimals."""
    raw = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return sha256(raw.encode("utf-8")).hexdigest()


def _points(points: list[Row]) -> Ring:
    ring = tuple((float(p["x_inches"]), float(p["y_inches"])) for p in points)
    return ring[:-1] if ring[0] == ring[-1] else ring


def _ring(points: Ring) -> Ring:
    return min(
        order[index:] + order[:index]
        for order in (points, points[::-1])
        for index in range(len(order))
    )


def _footprint(polygon: Polygon) -> Footprint:
    return (
        tuple(list(polygon.exterior.coords)[:-1]),
        *(tuple(list(hole.coords)[:-1]) for hole in polygon.interiors),
    )


def _canon_shape(footprint: Footprint, translate: Callable[[float, float], XY]) -> CanonicalShape:
    exterior, *holes = (_ring(tuple(translate(x, y) for x, y in ring)) for ring in footprint)
    return exterior, tuple(sorted(holes))


def absolute_footprints(footprints: Footprints, width: float, depth: float) -> CanonicalShapes:
    """Canonical whole-board geometry under the four symmetries of this rectangle."""
    options = []
    for flip_x, flip_y in REFLECTIONS:

        def transform(x: float, y: float, fx: bool = flip_x, fy: bool = flip_y) -> XY:
            return round(width - x if fx else x, 8), round(depth - y if fy else y, 8)

        options.append(tuple(sorted(_canon_shape(shape, transform) for shape in footprints)))
    return min(options)


def _local_keys(
    target: Footprints,
    surrounding: Footprints = (),
    positions: tuple[XY, ...] = (),
) -> frozenset[LocalKey]:
    xs, ys = zip(*(point for shape in target for point in shape[0]), strict=True)
    center_x, center_y = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    projections = set()
    for swap, flip_x, flip_y in LOCAL_TRANSFORMS:

        def transform(
            x: float,
            y: float,
            transpose: bool = swap,
            fx: bool = flip_x,
            fy: bool = flip_y,
        ) -> XY:
            dx, dy = x - center_x, y - center_y
            if transpose:
                dx, dy = dy, dx
            # Quantize to 0.01 inch for local comparison. Canonicalize signed zero.
            return (round(-dx if fx else dx, 2) + 0.0, round(-dy if fy else dy, 2) + 0.0)

        projections.add(
            (
                tuple(sorted(_canon_shape(shape, transform) for shape in target)),
                tuple(sorted(_canon_shape(shape, transform) for shape in surrounding)),
                tuple(sorted(transform(x, y) for x, y in positions)),
            )
        )
    return frozenset(projections)


def _load_json(path: Path, raw_sha256: str | None = None) -> Row:
    if not path.is_file():
        raise old.IntakeGap("required_evidence_missing", file=path.name)
    raw = path.read_bytes()
    need(raw_sha256 is None or sha256(raw).hexdigest() == raw_sha256, "archival_file_digest_drift")
    value = json.loads(raw, object_pairs_hook=old.evaluation._unique_object)
    need(isinstance(value, dict), "invalid_admission_input")
    return value


@dataclass(frozen=True, slots=True)
class Archive:
    rows: tuple[Row, ...]
    commitments: frozenset[str]


def _hex(value: object) -> bool:
    return (
        isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)
    )


def read_archive(directory: Path, manifest: Row) -> Archive:
    files = {
        name: _load_json(directory / path, checksum)
        for name, (path, checksum) in ARCHIVE_FILES.items()
    }
    recipe, provenance, receipt = (files[k] for k in ("recipe", "provenance", "receipt"))
    binding = manifest["known_historical_inventory"]
    need(
        binding["followup_revision"] == ARCHIVE_COMMIT
        and binding["followup_tree"] == ARCHIVE_TREE
        and binding["followup_plan_sha256"] == ARCHIVE_PLAN
        and binding["followup_receipt_sha256"] == ARCHIVE_FILES["receipt"][1]
        and payload_digest(recipe) == ARCHIVE_PLAN
        and provenance["plan"]["canonical_payload_sha256"] == ARCHIVE_PLAN
        and provenance["plan"]["raw_sha256"] == ARCHIVE_FILES["recipe"][1]
        and receipt["plan_sha256"] == ARCHIVE_PLAN
        and recipe["schema"] == "stage4-movement-batch-v1"
        and receipt["schema"] == "stage4-movement-batch-receipt-v1"
        and [r["page"] for r in recipe["pages"]]
        == [r["page"] for r in receipt["pages"]]
        == list(range(9, 54)),
        "archival_binding_drift",
    )
    commitments = {value for hashes in old.DEVELOPMENT_ORIGINS.values() for value in hashes}
    seeds = manifest["seeds"]["hex_in_order"]
    for planned, observed in zip(recipe["pages"], receipt["pages"], strict=True):
        page = planned["page"]
        if page in PAGES:
            need(
                planned["exclude"] == observed["reason"] == "no_frozen_construction"
                and not observed.get("attempts"),
                "candidate_in_archival_attempts",
            )
        visits = observed.get("attempts", [])
        indices = [r["seed_index"] for r in visits]
        need(indices == sorted(set(indices)) and set(indices) <= {1, 2}, "archival_seed_drift")
        if page in (10, 11):
            need(indices == [1, 2], "archival_followup_prefix_missing")
        for attempt in visits:
            need(
                attempt["startup_seed_hex"] == seeds[attempt["seed_index"] - 1],
                "archival_seed_drift",
            )
            if attempt.get("a2_origin_reached") and attempt.get("strict_restore_and_replay"):
                keys = [attempt.get(key) for key in PREFIX_FIELDS]
                need(all(map(_hex, keys)), "archival_prefix_digest_missing")
                commitments.update(keys)
            else:
                need(
                    not any(key in attempt for key in PREFIX_FIELDS), "archival_partial_commitment"
                )
        if page in (10, 11):
            need(
                all(r.get("strict_restore_and_replay") for r in visits),
                "archival_followup_prefix_missing",
            )
    page9 = old.load_recipe()
    need(
        payload_digest(page9) == recipe["page9_recipe_sha256"]
        and sha256(BATCH_RECIPE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        == "084bbd258af04e95ecdc4d85cd1a1b5817e2359c5c242140865c5213f9e29e33"
        and sha256(
            (ROOT / "src/warhammer40k_core/ai/screen_movement_candidates.py")
            .read_bytes()
            .replace(b"\r\n", b"\n")
        ).hexdigest()
        == "a3c6c07ad8134788908e04cc2bac661b680a224d2e0b8dadc3b50b8ee36a38f4",
        "historical_prefix_source_drift",
    )
    rows = (
        page9,
        *(r for r in _load_json(BATCH_RECIPE)["pages"] if "deployment" in r),
        *(r for r in recipe["pages"] if "deployment" in r),
        {"target": split.TARGET, "deployment": split.DEPLOYMENT},
    )
    return Archive(rows, frozenset(commitments))


def _manifest() -> Row:
    state = _load_json(MANIFEST)
    need(
        state["schema"] == "stage4-native-screen-hold-candidates-v2"
        and state["status"] == "design-only"
        and tuple(r["source_page"] for r in state["candidates"]) == PAGES
        and tuple(r["proposed_origin"] for r in state["candidates"]) == STRATA
        and [r["rank"] for r in state["candidates"]] == list(range(1, 8))
        and all(
            r["expected_a2_contact_oc_a_b"] == GAPS[r["proposed_origin"]]
            for r in state["candidates"]
        )
        and state["lock"]["quotas"] == {"held": 3, "empty": 1, "contested": 1}
        and state["game"]["turn_order"] == ["player-a", "player-b"]
        and state["game"]["unit_ids_s_e_b"]
        == ["army-alpha:screen", "army-alpha:ally", "army-beta:opponent"]
        and state["seeds"]["namespace"] == SEED_NAMESPACE
        and state["seeds"]["hex_in_order"]
        == [sha256(f"{SEED_NAMESPACE}/{i}".encode()).hexdigest() for i in (1, 2)]
        and state["caps"]["prefix_submissions_per_seed"] == 96
        and state["caps"]["immediate_submissions_per_fork"] == 2
        and state["caps"]["admission_wall_seconds_per_seed"] == 180,
        "manifest_contract_drift",
    )
    return state


def _historical_origins(previous: Row) -> tuple[tuple[XY, ...], ...]:
    """Conservatively retain every frozen directional R1 endpoint, even for failed probes."""
    alternatives: list[tuple[XY, ...]] = []
    moves = previous.get("round_one_moves", {})
    need(set(moves) <= set(previous["deployment"]), "historical_route_binding")
    for unit, positions in previous["deployment"].items():
        if unit not in moves:
            alternatives.extend((tuple(xy),) for xy in positions)
            continue
        need(len(positions) == 1, "historical_multi_model_route")
        ((x, y),) = positions
        vx, vy = moves[unit]
        length = hypot(vx, vy)
        need(length > 0, "historical_zero_direction")
        endpoints = tuple(
            (x + dx * 6 * fraction, y + dy * 6 * fraction)
            for dx, dy in _DIRECTIONS
            if (dx * vx + dy * vy) / (hypot(dx, dy) * length) >= 0.999
            for fraction in _DISTANCE_FRACTIONS
        )
        need(bool(endpoints), "historical_direction_unbound")
        alternatives.append(endpoints)
    return tuple(product(*alternatives))


class Catalog:
    def __init__(self, pack: MissionPackDefinition):
        self.pack = pack
        self.layouts = {layout.battlefield_layout_id: layout for layout in pack.battlefield_layouts}
        self.by_page = {
            source.source_page: source.layout_id
            for source in event_companion_layouts_2026_06.battlefield_artifact().layouts
        }
        self.payloads = {name: row.to_payload() for name, row in self.layouts.items()}
        self.areas = {
            name: {
                a["terrain_area_id"]: (_points(a["footprint_polygon"]),)
                for a in row["terrain_areas"]
            }
            for name, row in self.payloads.items()
        }
        self.targets = {
            m["objective_marker_id"]: (
                name,
                tuple(self.areas[name][key] for key in m["terrain_area_ids"]),
            )
            for name, row in self.payloads.items()
            for m in row["objective_terrain_areas"]
        }
        self._features: dict[str, tuple[Polygon, ...]] = {}

    def _physical(self, layout: str) -> tuple[Polygon, ...]:
        if layout not in self._features:
            template = self.layouts[layout]
            features = instantiate_terrain_layout_template(
                self.pack.terrain_layout_template(template.terrain_layout_id),
                terrain_areas=template.terrain_areas,
                terrain_area_footprint_templates=self.pack.terrain_area_footprint_templates,
                terrain_feature_presets=self.pack.terrain_feature_presets,
                terrain_feature_placements=template.terrain_feature_placements,
            )
            self._features[layout] = tuple(
                Polygon(feature.rules_footprint_points()) for feature in features
            )
        return self._features[layout]

    def local_geometry(self, objective: str) -> frozenset[LocalKey]:
        layout, target = self.targets[objective]
        occupied = [Polygon(f[0]) for f in target]
        # A fixed twelve-inch neighborhood retains physical features beside the approach,
        # while distant changes cannot make a reused target configuration independent.
        nearby = tuple(
            _footprint(p)
            for p in self._physical(layout)
            if any(p.distance(area) <= 12 for area in occupied)
        )
        return _local_keys(target, nearby)

    def setup(self, row: Row) -> MissionSetup:
        layout = row["battlefield_layout_id"]
        need(self.by_page.get(row["source_page"]) == layout, "source_page_drift")
        source = self.payloads[layout]
        setup = MissionSetup.from_mission_pack(
            mission_pack=self.pack,
            mission_pool_entry_id=row["mission_pool_entry_id"],
            terrain_layout_id=row["terrain_layout_id"],
            attacker_player_id="player-a",
            defender_player_id="player-b",
            attacker_force_disposition_id=row["force_dispositions_a_b"][0],
            defender_force_disposition_id=row["force_dispositions_a_b"][1],
        )
        marker = [
            m
            for m in source["objective_markers"]
            if m["objective_marker_id"] == row["target_objective_id"]
        ]
        link = [
            m["terrain_area_ids"]
            for m in source["objective_terrain_areas"]
            if m["objective_marker_id"] == row["target_objective_id"]
        ]
        need(
            setup.battlefield_layout_id == layout
            and setup.deployment_map_id == row["deployment_map_id"]
            and [setup.attacker_battlefield_edge, setup.defender_battlefield_edge]
            == row["attacker_defender_edges"]
            and [a.primary_mission_id for a in setup.primary_mission_assignments]
            == row["primary_missions_a_b"]
            and len(marker) == 1
            and [marker[0]["x_inches"], marker[0]["y_inches"]] == row["target_reference_xy_inches"]
            and link == [row["target_terrain_area_ids"]]
            and digest(source) == row["canonical_layout_payload_sha256"],
            "canonical_setup_drift",
        )
        return setup


def _placement_key(points: tuple[XY, ...]) -> tuple[XY, ...]:
    return min(
        tuple(
            sorted(
                (round(44 - x if fx else x, 8), round(60 - y if fy else y, 8)) for x, y in points
            )
        )
        for fx, fy in REFLECTIONS
    )


@dataclass(frozen=True, slots=True)
class Audit:
    manifest: Row
    catalog: Catalog
    historical_commitments: frozenset[str]


def audit(directory: Path) -> Audit:
    manifest = _manifest()
    history = read_archive(directory, manifest)
    artifact = event_companion_layouts_2026_06.battlefield_artifact()
    pack = warhammer_event_companion_2026_07_mission_pack()
    pins = manifest["source"]
    need(
        artifact.package_hash == pins["layout_package_sha256"]
        and artifact.source_pdf_sha256 == pins["official_pdf_sha256"]
        and sha256(
            (ROOT / "docs/source_rules" / artifact.source_pdf_filename).read_bytes()
        ).hexdigest()
        == pins["official_pdf_sha256"]
        and scoring.event_companion_primary_scoring_artifact().package_hash
        == pins["scoring_package_sha256"]
        and pack.mission_pack_id == pins["mission_pack_id"]
        and pack.source_version == pins["mission_source_version"]
        and pack.source_id == pins["mission_source_id"],
        "runtime_source_pin_drift",
    )
    catalog = Catalog(pack)
    historical_pages = set(manifest["known_historical_inventory"]["included_registered_pages"])
    need(historical_pages == set(range(9, 54)) - set(PAGES), "historical_inventory_incomplete")
    historical_layouts = {catalog.by_page[p] for p in historical_pages}
    boards = {
        absolute_footprints(tuple(catalog.areas[name].values()), 44, 60)
        for name in historical_layouts
    }
    targets = {
        absolute_footprints(target, 44, 60)
        for name, target in catalog.targets.values()
        if name in historical_layouts
    }
    local = set()
    for objective, (name, _) in catalog.targets.items():
        if name in historical_layouts:
            local.update(catalog.local_geometry(objective))
    approaches = set()
    placements = set()
    origins = set()
    for previous in history.rows:
        points = tuple(tuple(xy) for poses in previous["deployment"].values() for xy in poses)
        placements.add(_placement_key(points))
        target = catalog.targets[previous["target"]][1]
        approaches.update(_local_keys(target, positions=points))
        for positions in _historical_origins(previous):
            origins.update(_local_keys(target, positions=positions))
    for row in manifest["candidates"]:
        board = absolute_footprints(
            tuple(catalog.areas[row["battlefield_layout_id"]].values()), 44, 60
        )
        objective = row["target_objective_id"]
        target = catalog.targets[objective][1]
        footprint = absolute_footprints(target, 44, 60)
        need(
            digest(board) == row["canonical_board_footprints_sha256"]
            and digest(footprint) == row["canonical_target_footprints_sha256"],
            "footprint_digest_drift",
        )
        neighborhood = catalog.local_geometry(objective)
        points = tuple(tuple(xy) for xy in row["deployment_s_e_b"])
        approach = _local_keys(target, positions=points)
        placement = _placement_key(points)
        origin_positions = (
            points[0],
            tuple(row["a1_ally"] or points[1]),
            tuple(row["b1_opponent"]),
        )
        origin_geometry = _local_keys(target, positions=origin_positions)
        if (
            board in boards
            or footprint in targets
            or neighborhood & local
            or approach & approaches
            or placement in placements
            or origin_geometry & origins
        ):
            raise old.IntakeGap("material_geometry_or_prefix_overlap", page=row["source_page"])
        boards.add(board)
        targets.add(footprint)
        local.update(neighborhood)
        approaches.update(approach)
        placements.add(placement)
        origins.update(origin_geometry)
    return Audit(manifest, catalog, history.commitments)
