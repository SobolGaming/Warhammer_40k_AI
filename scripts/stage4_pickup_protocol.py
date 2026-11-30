# mypy: disable-error-code=import-untyped
"""Verify the Stage 4 pickup source and a sealed, outcome-free v2 intake."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Callable
from functools import cache
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
from typing import cast

import numpy as np
from numpy.typing import NDArray
from shapely import affinity, to_wkb, transform, union_all
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from scripts import stage4_evaluation as frozen
from scripts import stage4_layout_intake as historical
from scripts import stage4_policy_target as lineage
from scripts.stage4_benchmark_entry import Row, require
from warhammer40k_core.adapters.local_session import LOCAL_GAME_SESSION_PERSISTENCE_SCHEMA_VERSION
from warhammer40k_core.ai.player_policy import payload_digest
from warhammer40k_core.core.missions import (
    BattlefieldLayoutDefinition,
    MissionPackDefinition,
    ObjectiveMarkerRole,
)
from warhammer40k_core.engine.mission_setup import instantiate_terrain_layout_template
from warhammer40k_core.engine.missions import mission_pack_for_id
from warhammer40k_core.rules.mission_pack_import import (
    stage4_pickup_mission_packs,
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.stage4_pickup_layouts import (
    PickupLayout,
    PickupLayoutRelease,
    load_pickup_releases,
)

PLAN = "stage4-pickup-intake-plan-v2"
RECEIPT = "stage4-pickup-intake-receipt-v2"
SEEDS = tuple(
    sha256(f"stage4-movement-comparison-v1/{number}".encode()).hexdigest() for number in (1, 2)
)
ORIGINS = {"held", "contested", "empty"}
RESPONSES = ("passive", "active")
HORIZON = (3, "player-a", "movement", "select_movement_unit")
FAMILY_COUNT = 8
AUTHOR_BRIEF = Path(__file__).resolve().parents[1] / "docs/stage4-pickup-board-author-v1.md"
AUTHOR_BRIEF_SHA256 = "de906a181a262aea6d69314d3d5051c67ecf1005538b65959a87c2185f1841a2"
ORDINARY_INELIGIBILITY = frozenset(
    {
        "origin_type_ineligible",
        "origin_oc_or_controller_mismatch",
        "wrong_origin_contributors",
        "issued_hold_or_screen_missing",
        "screen_filter_empty",
        "native_path_rejected",
        "prefix_submission_cap",
        "seed_wall_cap",
    }
)
CheckpointReader = Callable[[str], object]

# Reuse the closed v1 parsing rules without changing the frozen verifier.
_record = frozen._record  # pyright: ignore[reportPrivateUsage]
_sha256 = frozen._sha256  # pyright: ignore[reportPrivateUsage]
_identifier = frozen._identifier  # pyright: ignore[reportPrivateUsage]
_nonempty_list = frozen._nonempty_list  # pyright: ignore[reportPrivateUsage]
_unique_object = frozen._unique_object  # pyright: ignore[reportPrivateUsage]


def _board_areas(layout: BattlefieldLayoutDefinition) -> dict[str, BaseGeometry]:
    return {
        area.terrain_area_id: Polygon(
            [(point.x_inches, point.y_inches) for point in area.footprint_polygon]
        )
        for area in layout.terrain_areas
    }


def _polygons_key(polygons: tuple[BaseGeometry, ...]) -> tuple[str, ...]:
    return tuple(sorted(_rounded_key(polygon, 8) for polygon in polygons))


def board_key(layout: BattlefieldLayoutDefinition) -> str:
    """Treat renamed copies, axis reflections and half-turns of a board as one board."""
    return _footprint_key(
        layout.battlefield_width_inches,
        layout.battlefield_depth_inches,
        tuple(_board_areas(layout).values()),
    )


def _footprint_key(width: float, depth: float, areas: tuple[BaseGeometry, ...]) -> str:
    origin = (width / 2, depth / 2)
    return payload_digest(
        [
            width,
            depth,
            min(
                _polygons_key(tuple(affinity.scale(area, x, y, origin=origin) for area in areas))
                for x, y in product((1, -1), repeat=2)
            ),
        ]
    )


def _target_areas(
    layout: BattlefieldLayoutDefinition, target_id: str
) -> tuple[dict[str, BaseGeometry], tuple[BaseGeometry, ...], tuple[str, ...]]:
    (link,) = [
        link for link in layout.objective_terrain_areas if link.objective_marker_id == target_id
    ]
    areas = _board_areas(layout)
    return areas, tuple(areas[key] for key in link.terrain_area_ids), link.terrain_area_ids


def target_key(layout: BattlefieldLayoutDefinition, target_id: str) -> str | None:
    """Compare nearby terrain areas independently of the placed physical features."""
    areas, members, ids = _target_areas(layout, target_id)
    target = union_all(members)
    return _relative_key(
        (target,),
        tuple(
            area for key, area in areas.items() if key not in ids and target.distance(area) <= 12
        ),
    )


def _physical_features(
    pack: MissionPackDefinition, layout: BattlefieldLayoutDefinition
) -> tuple[BaseGeometry, ...]:
    features = instantiate_terrain_layout_template(
        pack.terrain_layout_template(layout.terrain_layout_id),
        terrain_areas=layout.terrain_areas,
        terrain_area_footprint_templates=pack.terrain_area_footprint_templates,
        terrain_feature_presets=pack.terrain_feature_presets,
        terrain_feature_placements=layout.terrain_feature_placements,
    )
    return tuple(Polygon(feature.rules_footprint_points()) for feature in features)


def physical_target_key(
    layout: BattlefieldLayoutDefinition, target_id: str, features: tuple[BaseGeometry, ...]
) -> str | None:
    """Match #787's target-relative physical feature footprints within twelve inches."""
    _, members, _ = _target_areas(layout, target_id)
    return _relative_key(
        members,
        tuple(feature for feature in features if any(feature.distance(m) <= 12 for m in members)),
    )


def _relative_key(
    target: tuple[BaseGeometry, ...], neighbors: tuple[BaseGeometry, ...]
) -> str | None:
    if not neighbors:
        return None
    center = union_all(target).envelope.centroid
    shifted = tuple(
        affinity.translate(area, -center.x, -center.y) for area in (*target, *neighbors)
    )
    size = len(target)
    options: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    for angle, x in product(range(0, 360, 90), (1, -1)):
        transformed = tuple(
            affinity.scale(affinity.rotate(area, angle, origin=(0, 0)), x, 1, origin=(0, 0))
            for area in shifted
        )
        options.append(
            (
                tuple(sorted(_rounded_key(area) for area in transformed[:size])),
                tuple(sorted(_rounded_key(area) for area in transformed[size:])),
            )
        )
    return payload_digest(min(options))


def _rounded_key(value: BaseGeometry, decimals: int = 2) -> str:
    def canonical(coordinates: NDArray[np.float64]) -> NDArray[np.float64]:
        rounded = coordinates.round(decimals)
        rounded[rounded == 0] = 0.0
        return rounded

    return str(to_wkb(transform(value, canonical).normalize(), hex=True, byte_order=1))


@cache
def _historical_geometry() -> frozenset[tuple[str, str]]:
    pack = warhammer_event_companion_2026_07_mission_pack()
    require(
        len(pack.battlefield_layouts) == 45,
        "Historical pickup exclusion inventory must contain 45 boards.",
    )
    keys: set[tuple[str, str]] = set()
    for layout in pack.battlefield_layouts:
        features = _physical_features(pack, layout)
        keys.add(("board", board_key(layout)))
        for link in layout.objective_terrain_areas:
            keys.update(_neighborhood_keys(layout, link.objective_marker_id, features))
    return frozenset(keys)


def _pickup_features(release: PickupLayoutRelease) -> dict[str, tuple[BaseGeometry, ...]]:
    pack = mission_pack_for_id(release.pack_id)
    require(
        pack.source_package.source_commit_or_import_hash == release.sha256,
        "Pickup feature geometry release mismatch.",
    )
    return {
        row.record_id: _physical_features(
            pack, pack.battlefield_layout(row.layout.battlefield_layout_id)
        )
        for row in release.records
    }


def _neighborhood_keys(
    layout: BattlefieldLayoutDefinition, target: str, features: tuple[BaseGeometry, ...]
) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    terrain = target_key(layout, target)
    if terrain is not None:
        keys.add(("neighborhood", terrain))
    physical = physical_target_key(layout, target, features)
    if physical is not None:
        keys.add(("physical_neighborhood", physical))
    return keys


def _history_keys(history: object) -> frozenset[tuple[str, str]]:
    """Cross-bind dedicated historical recipes and known main development trajectories."""
    rows = _nonempty_list(history, "historical bindings")
    keys: set[tuple[str, str]] = set()
    for value in rows:
        row = _record(value, {"namespace", "value"}, "Historical binding")
        space = row["namespace"]
        require(
            space in {"scenario", "geometry_family", "geometry", "trajectory"},
            "Unknown historical binding namespace.",
        )
        check = _sha256 if space in {"geometry", "trajectory"} else _identifier
        key = (space, check(row["value"], "historical binding"))
        require(key not in keys, "Duplicate historical binding.")
        keys.add(key)
    _, known, _ = historical.development_inventory()
    for row in known["families"]:
        keys.update(
            key
            for key in frozen.split_binding_keys(row, known["layout_release"]["pdf_sha256"])
            if key[0] != "source_diagram"
        )
    return frozenset(keys)


def _recipe_keys(
    recipe: Row,
    release: PickupLayoutRelease,
    layout: BattlefieldLayoutDefinition,
    features: tuple[BaseGeometry, ...],
) -> frozenset[tuple[str, str]]:
    target = _identifier(recipe["target_objective_id"], "target objective")
    require(
        any(
            link.objective_marker_id == target
            and link.objective_role in {ObjectiveMarkerRole.CENTRAL, ObjectiveMarkerRole.EXPANSION}
            for link in layout.objective_terrain_areas
        ),
        "Frozen target must be a linked non-home objective.",
    )
    keys = {
        ("record", f"{release.sha256}:{recipe['record_id']}"),
        ("board", board_key(layout)),
    }
    keys.update(_neighborhood_keys(layout, target, features))
    for field in ("scenario_lineage", "geometry_families", "geometry_sha256"):
        namespace = frozen.LINEAGE_FIELDS[field]
        check = _sha256 if field == "geometry_sha256" else _identifier
        keys.update((namespace, check(key, field)) for key in _nonempty_list(recipe[field], field))
    return frozenset(keys)


def _private_origin_object(value: object) -> Row:
    require(isinstance(value, dict), "Missing or malformed private native origin.")
    return cast(Row, value)


def _verify_private_origin(
    value: object,
    *,
    release: PickupLayoutRelease,
    source: PickupLayout,
    seed: str,
    commitments: dict[str, str],
) -> None:
    checkpoint = _record(
        value,
        {
            "schema_version",
            "lifecycle",
            "initial_replay_lifecycle",
            "source_identity",
            "rng_state",
            "replay_artifact",
            "lifecycle_hash",
            "decision_records_hash",
            "event_log_hash",
            "rng_state_hash",
            "content_hash",
        },
        "Private native origin",
    )
    require(
        checkpoint["schema_version"] == LOCAL_GAME_SESSION_PERSISTENCE_SCHEMA_VERSION
        and checkpoint["content_hash"] == commitments["checkpoint"]
        and payload_digest({key: val for key, val in checkpoint.items() if key != "content_hash"})
        == commitments["checkpoint"],
        "Private native checkpoint identity differs from the receipt.",
    )
    current = _private_origin_object(checkpoint["lifecycle"])
    initial = _private_origin_object(checkpoint["initial_replay_lifecycle"])
    config = _private_origin_object(current.get("config"))
    startup = _private_origin_object(initial.get("config"))
    state = _private_origin_object(current.get("state"))
    rng = _private_origin_object(checkpoint["rng_state"])
    setup = _private_origin_object(config.get("mission_setup"))
    identity = _private_origin_object(checkpoint["source_identity"])
    decisions = _private_origin_object(current.get("decisions"))
    require(
        seed
        == startup.get("private_rng_seed")
        == config.get("private_rng_seed")
        == state.get("private_rng_seed")
        == rng.get("seed"),
        "Receipt seed differs from its private native startup seed.",
    )
    require(
        startup == config
        and setup.get("battlefield_layout_id") == source.layout.battlefield_layout_id
        and setup.get("mission_pack_id") == identity.get("mission_pack_id") == release.pack_id
        and identity.get("mission_source_package_hash") == release.sha256,
        "Private native origin differs from its registered source record.",
    )
    require(
        isinstance(decisions.get("records"), list)
        and isinstance(decisions.get("event_log"), list)
        and commitments["decision_prefix"]
        == checkpoint["decision_records_hash"]
        == payload_digest(decisions["records"])
        and commitments["event_prefix"]
        == checkpoint["event_log_hash"]
        == payload_digest(decisions["event_log"])
        and checkpoint["lifecycle_hash"] == payload_digest(current)
        and checkpoint["rng_state_hash"] == payload_digest(rng),
        "Private native origin commitments differ from its state.",
    )


def _attempts(
    row: Row,
    recipe_digest: str,
    *,
    release: PickupLayoutRelease,
    source: PickupLayout,
    read_private_origin: CheckpointReader | None,
    eligible_checkpoints: set[str],
    statically_excluded: bool,
) -> tuple[str | None, set[tuple[str, str]]]:
    require(row["recipe_sha256"] == recipe_digest, "Receipt recipe digest drifted.")
    attempts = [
        _record(value, {"seed", "status", "origin", "commitments", "reason"}, "Seed attempt")
        for value in _nonempty_list(row["attempts"], "seed attempts")
    ]
    require(tuple(attempt["seed"] for attempt in attempts) == SEEDS, "Missing or reordered seeds.")
    origins: list[str] = []
    keys: set[tuple[str, str]] = set()
    for attempt in attempts:
        status = attempt["status"]
        require(
            status in ("eligible", "ineligible", "static_excluded"),
            "Unclassified or integrity failure blocks the entire sealed intake.",
        )
        require(
            (status == "static_excluded") == statically_excluded,
            "Receipt static exclusions differ from the frozen overlap audit.",
        )
        reason = attempt["reason"]
        commitments = attempt["commitments"]
        if status == "eligible":
            require(
                reason is None
                and isinstance(attempt["origin"], str)
                and attempt["origin"] in ORIGINS,
                "Eligible attempt requires a verified origin.",
            )
            origins.append(attempt["origin"])
        else:
            require(attempt["origin"] is None, "Excluded attempt exposes an origin label.")
            if status == "ineligible":
                require(
                    isinstance(reason, str) and reason in ORDINARY_INELIGIBILITY,
                    "Unclassified or integrity failure blocks the entire sealed intake.",
                )
            else:
                require(
                    reason == "static_overlap" and commitments is None,
                    "Static exclusion requires typed overlap and no played history.",
                )
        if commitments is not None or status == "eligible":
            inventory = _record(
                commitments, {"checkpoint", "decision_prefix", "event_prefix"}, "Commitments"
            )
            bound = {field: _sha256(value, field) for field, value in inventory.items()}
            identity = bound["checkpoint"]
            if status == "eligible":
                require(
                    identity not in eligible_checkpoints, "Duplicate eligible native checkpoint."
                )
                eligible_checkpoints.add(identity)
            require(
                read_private_origin is not None,
                "A private native origin is required for each commitment.",
            )
            assert read_private_origin is not None
            _verify_private_origin(
                read_private_origin(identity),
                release=release,
                source=source,
                seed=attempt["seed"],
                commitments=bound,
            )
            keys.update(("trajectory", value) for value in bound.values())
    return (origins[0] if len(origins) == 2 and origins[0] == origins[1] else None), keys


def _selection(
    pairing: dict[str, tuple[str, str]],
    origins: dict[str, str],
    components: list[list[str]],
) -> tuple[str, ...]:
    if len({pairing[key] for key in origins}) < FAMILY_COUNT:
        return ()
    if any(
        len({pairing[key] for key in origins if origins[key] == stratum}) < 2 for stratum in ORIGINS
    ):
        return ()
    group = {record_id: i for i, members in enumerate(components) for record_id in members}
    for selected in combinations(sorted(origins), FAMILY_COUNT):
        if len({pairing[key] for key in selected}) != FAMILY_COUNT:
            continue
        if len({group[key] for key in selected}) != FAMILY_COUNT:
            continue
        strata = Counter(origins[key] for key in selected)
        if all(strata[key] >= 2 for key in ORIGINS):
            return selected
    return ()


def _audit_plan(
    release: PickupLayoutRelease,
    plan: object,
    historical_bindings: object,
    historical_sha256: str,
) -> tuple[dict[str, str], dict[str, frozenset[tuple[str, str]]], set[str]]:
    plan = _record(
        plan,
        {
            "schema",
            "release_sha256",
            "historical_sha256",
            "challenger_sha256",
            "author_brief_sha256",
            "recipes",
        },
        "Frozen pickup plan",
    )
    require(
        plan["schema"] == PLAN and plan["release_sha256"] == release.sha256,
        "Frozen plan names another pickup release.",
    )
    require(plan["historical_sha256"] == historical_sha256, "Historical inventory digest drifted.")
    _sha256(plan["challenger_sha256"], "frozen challenger")
    require(
        plan["author_brief_sha256"]
        == AUTHOR_BRIEF_SHA256
        == sha256(AUTHOR_BRIEF.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "Standalone board-author brief digest drifted.",
    )
    recipes = [
        _record(
            value,
            {
                "record_id",
                "recipe_sha256",
                "target_objective_id",
                "scenario_lineage",
                "geometry_families",
                "geometry_sha256",
            },
            "Recipe",
        )
        for value in _nonempty_list(plan["recipes"], "recipes")
    ]
    require(
        tuple(row["record_id"] for row in recipes)
        == tuple(row.record_id for row in release.records),
        "Every released record requires exactly one frozen recipe in record order.",
    )
    features = _pickup_features(release)
    keys_by_record = {
        "": _history_keys(historical_bindings) | _historical_geometry(),
        **{
            source.record_id: _recipe_keys(
                recipe, release, source.layout, features[source.record_id]
            )
            for source, recipe in zip(release.records, recipes, strict=True)
        },
    }
    digests = {row["record_id"]: _sha256(row["recipe_sha256"], "recipe") for row in recipes}
    return digests, keys_by_record, _quarantined(lineage.evaluation_groups(keys_by_record))


def _quarantined(components: list[list[str]]) -> set[str]:
    return {
        key for members in components if "" in members or len(members) > 1 for key in members if key
    }


def validate_intake(
    release: PickupLayoutRelease,
    plan: object,
    receipt: object,
    historical_bindings: object,
    *,
    plan_sha256: str,
    historical_sha256: str,
    read_private_origin: CheckpointReader | None = None,
) -> Row:
    digests, keys_by_record, excluded = _audit_plan(
        release, plan, historical_bindings, historical_sha256
    )
    receipt = _record(receipt, {"schema", "plan_sha256", "records"}, "Sealed pickup receipt")
    require(
        receipt["schema"] == RECEIPT and receipt["plan_sha256"] == plan_sha256,
        "Sealed receipt names another frozen plan.",
    )
    attempts = [
        _record(value, {"record_id", "recipe_sha256", "attempts"}, "Record attempts")
        for value in _nonempty_list(receipt["records"], "records")
    ]
    require(
        tuple(row["record_id"] for row in attempts) == tuple(digests),
        "Every released record requires one complete attempt inventory in order.",
    )
    pairing: dict[str, tuple[str, str]] = {}
    origins: dict[str, str] = {}
    eligible_checkpoints: set[str] = set()
    for source, attempt in zip(release.records, attempts, strict=True):
        record_id = source.record_id
        origin, histories = _attempts(
            attempt,
            digests[record_id],
            release=release,
            source=source,
            read_private_origin=read_private_origin,
            eligible_checkpoints=eligible_checkpoints,
            statically_excluded=record_id in excluded,
        )
        if origin is not None:
            origins[record_id] = origin
        keys_by_record[record_id] |= histories
        a, b = source.dispositions
        pairing[record_id] = (min(a, b), max(a, b))

    # A collision found after play quarantines every affected recipe, even ineligible ones.
    components = lineage.evaluation_groups(keys_by_record)
    excluded = _quarantined(components)
    for key in excluded:
        origins.pop(key, None)
    selected = _selection(pairing, origins, components)
    return {
        "status": "locked" if selected else "intake_shortfall",
        "release_sha256": release.sha256,
        "plan_sha256": plan_sha256,
        "author_brief_sha256": AUTHOR_BRIEF_SHA256,
        "canonical_receipt_sha256": payload_digest(receipt),
        "seeds": list(SEEDS),
        "responses": list(RESPONSES),
        "horizon": list(HORIZON),
        "selected": list(selected),
        "quarantined": sorted(excluded),
        "eligible": sorted(origins),
        "components": [
            [key for key in members if key] for members in components if members != [""]
        ],
        "paired_blocks": len(selected) * len(RESPONSES) * len(SEEDS),
        "continuations": len(selected) * len(RESPONSES) * len(SEEDS) * 2,
    }


def _pinned_json(path: Path, expected: str) -> object:
    raw = path.read_bytes()
    require(
        sha256(raw).hexdigest() == _sha256(expected, "manifest"), "Frozen manifest hash drifted."
    )
    return json.loads(raw, object_pairs_hook=_unique_object)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-sha256", required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--historical", type=Path, required=True)
    parser.add_argument("--historical-sha256", required=True)
    parser.add_argument("--receipt", type=Path, help="Omit for the static overlap audit.")
    parser.add_argument("--private-origins", type=Path, help="Operator-only native checkpoints.")
    args = parser.parse_args()
    # Use the same validated, registered source inventory that native setup and replay resolve.
    packages = {
        pack.source_package.source_commit_or_import_hash for pack in stage4_pickup_mission_packs()
    }
    require(args.release_sha256 in packages, "Pickup release is not registered.")
    (release,) = [
        release for release in load_pickup_releases() if release.sha256 == args.release_sha256
    ]
    plan = _pinned_json(args.plan, args.plan_sha256)
    history = _pinned_json(args.historical, args.historical_sha256)
    if args.receipt is None:
        digests, _, excluded = _audit_plan(release, plan, history, args.historical_sha256)
        result = {
            "status": "audited",
            "author_brief_sha256": AUTHOR_BRIEF_SHA256,
            "plan_sha256": args.plan_sha256,
            "statically_excluded": sorted(excluded),
            "recipes": digests,
        }
    else:

        def read_private_origin(identity: str) -> object:
            require(
                args.private_origins is not None, "Private native origin directory is required."
            )
            path = args.private_origins / f"{identity}.json"
            require(path.is_file(), "Private native origin is missing.")
            return json.loads(path.read_bytes(), object_pairs_hook=_unique_object)

        result = validate_intake(
            release,
            plan,
            json.loads(args.receipt.read_text(encoding="utf-8"), object_pairs_hook=_unique_object),
            history,
            plan_sha256=args.plan_sha256,
            historical_sha256=args.historical_sha256,
            read_private_origin=read_private_origin,
        )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
