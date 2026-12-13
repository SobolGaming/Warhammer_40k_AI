"""Offline v1.4 catalog candidate. The public audit never returns a partial mission pack."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from itertools import combinations
from typing import Literal

import msgspec

from warhammer40k_core.core.battlefield_regions import BattlefieldRegion, BattlefieldRegionKind
from warhammer40k_core.core.deployment_zones import DeploymentZone
from warhammer40k_core.core.missions import (
    BattlefieldLayoutDefinition,
    ObjectiveMarkerDefinition,
    ObjectiveTerrainAreaDefinition,
    objective_marker_role_from_token,
)
from warhammer40k_core.core.terrain_areas import (
    TerrainAreaFootprintTemplate,
    TerrainAreaLocalTransform,
)
from warhammer40k_core.core.terrain_layouts import TerrainFeaturePreset
from warhammer40k_core.engine.mission_setup import (
    MissionSetup,
    _terrain_features_from_area_placements,
)
from warhammer40k_core.geometry.shapely_backend import _Geometry, footprint_for_polygon
from warhammer40k_core.geometry.terrain import TerrainWallDefinition, rotated_rectangle_polygon
from warhammer40k_core.rules import mission_pack_import as native
from warhammer40k_core.rules import stage4_pickup_layouts as pickup
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_06 as ec,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.event_companion_layout_geometry_2026_06 import (  # noqa: E501
    shape_from_polygon_specs,
    terrain_area_classifications_by_suffix,
    terrain_area_group_ids_by_suffix,
    terrain_feature_placements_from_specs,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.event_companion_layouts_2026_06 import (  # noqa: E501
    BATTLEFIELD_ARTIFACT_SHA256,
    BATTLEFIELD_LAYOUTS_BY_ID,
    EventBattlefieldLayoutSource,
    EventTerrainFeaturePlacementSpec,
    battlefield_artifact,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.event_companion_layouts_2026_06.event_companion_full_artifact_geometry_validation import (  # noqa: E501
    validate_contact_pairs,
    validate_territory_geometry,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.event_companion_layouts_2026_06.event_companion_full_artifact_types import (  # noqa: E501
    TerrainAreaContactArtifact,
)

INVENTORY = "ee3fadd328b1905d680a0f36159ce8442fa50223471ec06aec591052a0dbea7c"
PACKET = "93522395265cfeec3ad456c831de130223284e02dcca56a74f96b4444672c7b7"
REPORT = "e7f3b8acaccba7add98d96c1ebcc157d2f31b9c7565bdfa2e4a50f36d5d67746"
RAIL = "577ae74927bd81314995ba575a5c960b6dd2cfdd5a3d8eddbad68159a5ff7151"
PDF = "a71bb5889d3b254ce8e76aaee99f0a4fca9b1fe651d5fe8798ad505de135114c"
SCOPE = f"gw-11e-event-companion-layouts-v14-{PDF}"


class ImportBlocked(ValueError):
    """No publishable output exists for this evidence."""


class Row(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    schema: Literal["inactive-event-companion-v1.4-source-row"]
    page: int
    layout_id: str
    source_layout_id: str
    input_kind: Literal["pickup_v2", "native_layout", "isolated_restoration", "october_control_row"]
    pdf_sha256: str
    input_sha256: str
    layout_sha256: str
    inventory_row_sha256: str
    definition: EventBattlefieldLayoutSource
    input_to_suffix: dict[str, dict[str, str]]


class Packet(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    schema: Literal["inactive-event-companion-v1.4-witnesses"]
    inventory_sha256: str
    source_scan_sha256: str
    rows: tuple[Row, ...]


def require(ok: bool, msg: str) -> None:
    if not ok:
        raise ImportBlocked(msg)


def materialize(
    s: EventBattlefieldLayoutSource,
    attacker: str,
    defender: str,
    templates: tuple[TerrainAreaFootprintTemplate, ...],
) -> BattlefieldLayoutDefinition:
    """Materialize one row for validation only, without editing a registry or shared cache."""
    lid = s.layout_id
    origin = f"{SCOPE}:battlefield-layout:{s.source_layout_id}"
    index = {t.footprint_template_id: t for t in templates}
    require(not s.terrain_area_mirror_pairs and len(s.terrain_area_specs) == 16, "explicit areas")
    local = dict(s.terrain_area_local_transform_specs)
    groups = terrain_area_group_ids_by_suffix(
        area_suffixes=tuple(q[0] for q in s.terrain_area_specs),
        group_specs=s.terrain_area_group_specs,
    )
    kinds = terrain_area_classifications_by_suffix(
        explicit_specs=s.terrain_area_specs,
        classification_specs=s.terrain_area_classification_specs,
    )
    areas = tuple(
        replace(
            ec._placed_terrain_area_from_anchor_spec(
                layout_id=lid,
                source_layout_id=s.source_layout_id,
                area_id=k,
                template=index[t],
                anchor_x_inches=x,
                anchor_y_inches=y,
                rotation_degrees=a,
                local_transform=local.get(k, TerrainAreaLocalTransform.IDENTITY),
                classification=kinds[k],
                logical_terrain_area_id=groups[k],
            ),
            source_id=f"{origin}:area:{k}",
        )
        for k, t, x, y, a in s.terrain_area_specs
    )
    placements = terrain_feature_placements_from_specs(
        layout_id=lid,
        source_layout_id=s.source_layout_id,
        source_package_id=SCOPE,
        terrain_areas=areas,
        specs=s.terrain_feature_placement_specs,
    )
    markers = []
    links = []
    for key, name, role, x, y, owners in s.objective_terrain_area_specs:
        mid = f"{lid}-{key}"
        token = objective_marker_role_from_token(role)
        markers.append(
            ObjectiveMarkerDefinition(
                objective_marker_id=mid,
                name=name,
                objective_role=token,
                x_inches=x,
                y_inches=y,
                source_id=f"{origin}:objective:{key}",
            )
        )
        referenced = {groups[k] for k in owners}
        physical = tuple(sorted(f"{lid}-{k}" for k, g in groups.items() if g in referenced))
        require(bool(physical) and len(set(owners)) == len(owners), "invalid marker ownership")
        links.append(
            ObjectiveTerrainAreaDefinition(
                objective_marker_id=mid,
                objective_role=token,
                terrain_area_ids=physical,
                source_id=f"{origin}:association:{key}",
            )
        )
    zones = tuple(
        DeploymentZone(
            deployment_zone_id=f"{lid}-{k}", player_id=k, shape=shape_from_polygon_specs(polys)
        )
        for k, polys in s.deployment_zone_shape_specs
    )
    regs = []
    territories = dict(s.territory_shape_specs)
    edges = {"attacker": attacker, "defender": defender}
    for z in zones:
        k = z.player_id
        regs.append(
            BattlefieldRegion(
                region_id=f"{lid}-{k}-deployment-region",
                region_kind=BattlefieldRegionKind.DEPLOYMENT_ZONE,
                owner_role=k,
                shape=z.shape,
                derived_from=(z.deployment_zone_id,),
                source_id=f"{origin}:region:{k}-deployment",
            )
        )
    regs.append(
        BattlefieldRegion(
            region_id=f"{lid}-no-mans-land",
            region_kind=BattlefieldRegionKind.NO_MANS_LAND,
            owner_role=None,
            shape=shape_from_polygon_specs(s.no_mans_land_shape_polygons),
            derived_from=tuple(z.deployment_zone_id for z in zones),
            source_id=f"{origin}:region:no-mans-land",
        )
    )
    for z in zones:
        k = z.player_id
        regs.append(
            BattlefieldRegion(
                region_id=f"{lid}-{k}-territory",
                region_kind=BattlefieldRegionKind.TERRITORY,
                owner_role=k,
                shape=shape_from_polygon_specs(territories[k + "_territory"]),
                derived_from=(f"{k}_edge_{edges[k]}",),
                source_id=f"{origin}:region:{k}-territory",
            )
        )
    return BattlefieldLayoutDefinition(
        battlefield_layout_id=lid,
        name=s.name,
        deployment_map_id=f"{lid}-deployment",
        terrain_layout_id=lid,
        battlefield_width_inches=44.0,
        battlefield_depth_inches=60.0,
        coordinate_origin="bottom_left",
        coordinate_orientation="x_right_along_44_inch_edge_y_up_along_60_inch_edge",
        attacker_edge=attacker,
        defender_edge=defender,
        objective_markers=tuple(markers),
        deployment_zones=zones,
        battlefield_regions=tuple(regs),
        terrain_areas=areas,
        terrain_feature_placements=placements,
        objective_role_counts=s.objective_role_counts,
        source_id=origin,
        objective_terrain_areas=tuple(links),
    )


def check_junction(kind: str, same_group: bool, gap: float, overlap: float) -> None:
    require(kind in {"single", "separate"} and same_group == (kind == "single"), "junction group")
    require(0 <= gap <= 0.05 + 1e-6 and 0 <= overlap <= 1e-6, "junction closure")


def _wall(w: TerrainWallDefinition) -> _Geometry:
    return footprint_for_polygon(
        rotated_rectangle_polygon(
            center_x_inches=w.center_x_inches,
            center_y_inches=w.center_y_inches,
            width_inches=w.width_inches,
            depth_inches=w.depth_inches,
            rotation_degrees=w.rotation_degrees,
        )
    )


type Pairs = tuple[tuple[str, str], ...]


def component_pairs(
    layout: BattlefieldLayoutDefinition,
    templates: tuple[TerrainAreaFootprintTemplate, ...],
    presets: tuple[TerrainFeaturePreset, ...],
) -> tuple[Pairs, Pairs]:
    by_area: dict[str, dict[str, list[str]]] = {}
    walls: dict[str, list[tuple[float, float, _Geometry]]] = {}
    # The native constructor also checks transformed footprint containment in the group.
    features = _terrain_features_from_area_placements(
        terrain_areas=layout.terrain_areas,
        terrain_area_footprint_templates=templates,
        terrain_feature_presets=presets,
        terrain_feature_placements=layout.terrain_feature_placements,
    )
    for placement in layout.terrain_feature_placements:
        by_area.setdefault(placement.terrain_area_id, {}).setdefault(
            placement.terrain_feature_preset_id, []
        ).append(placement.feature_id)
    for f in features:
        walls[f.feature_id] = [
            (w.bottom_z_inches, w.bottom_z_inches + w.height_inches, _wall(w)) for w in f.walls
        ]
    declared: list[tuple[str, str]] = []
    for members in by_area.values():
        for key, other, count in [
            ("dense-downed-hovercraft", "dense-tall-crates", 1),
            ("dense-industrial-crates", "light-end-barricade", 2),
        ]:
            parents = members.get("event-companion-exact-" + key, [])
            children = members.get("event-companion-exact-" + other, [])
            if (parents and children) or (count == 2 and (parents or children)):
                require(len(parents) == 1 and len(children) == count, "composite cardinality")
                declared.extend(
                    (min(parents[0], child), max(parents[0], child)) for child in children
                )
    pairs = tuple(sorted((x, y) for x, y in declared))
    validate_contact_pairs("v1.4 components", pairs, valid_ids=frozenset(walls))
    rules = {
        f.feature_id: footprint_for_polygon(
            tuple((pt.x_inches, pt.y_inches) for pt in f.rules_footprint_polygon)
        )
        for f in features
    }
    require(all(rules[x].distance(rules[y]) <= 1e-9 for x, y in pairs), "composite contact gap")
    # Additional review signal. The native source contact check only measures the
    # declared pairs above. It does not approve any incidental wall intersections.
    actual = tuple(
        (x, y)
        for x, y in combinations(sorted(walls), 2)
        if any(
            min(top, high) > max(bottom, low) and a.intersection(b).area > 1e-6
            for bottom, top, a in walls[x]
            for low, high, b in walls[y]
        )
    )
    return pairs, tuple(sorted(set(actual) ^ set(pairs)))


LINES = "2120122c99270c2d94e168aca15e706d878b58295c12ed33e39d413958174a67"
# Immutable review binding: key, pickup, normalized layout, raster, fitted dot count.
VARIANTS = {
    39: (
        "disruption-vs-reconnaissance-layout-1",
        "971650fdef950d5a5600505d176ac8bf528ff07fc9c4a8c00b11cf6e9d01ba01",
        "f01ea903eafe2b06d89f5e3b926ad86d28a5080e8ec62d7519df5afa80287679",
        1979,
        66,
    ),
    43: (
        "disruption-vs-priority-assets-layout-2",
        "5b4640c2fd49b9ff3c8dccf9e613b547c69ac4c3e67a2f22bc9f8dfbb56922ef",
        "1f3e9cb98d662c4fc9c4272c57d1bdd1e8532827c32d906f51dd839fa110cb62",
        1999,
        86,
    ),
}
TERRITORIES = (
    ("attacker_territory", (((0.0, 27.0), (44.0, 33.0), (44.0, 60.0), (0.0, 60.0)),)),
    ("defender_territory", (((0.0, 0.0), (44.0, 0.0), (44.0, 33.0), (0.0, 27.0)),)),
)


def _check_variant(row: Row, number: int, xref: int | None, count: int) -> None:
    require(
        number == 1
        and row.input_kind == "pickup_v2"
        and row.pdf_sha256 == PDF
        and (row.definition.layout_id, row.input_sha256, row.layout_sha256, xref, count)
        == VARIANTS[row.page],
        "territory binding",
    )
    require(row.definition.territory_shape_specs == TERRITORIES, "territory endpoints")


def check_regions(row: Row, number: int, xref: int | None, lines: bytes) -> tuple[str, str]:
    s = row.definition
    t = next(
        q for q in battlefield_artifact().layouts if q.deployment_zone_template_number == number
    )
    old = BATTLEFIELD_LAYOUTS_BY_ID[t.layout_id]
    require(
        s.deployment_zone_shape_specs == old.deployment_zone_shape_specs
        and s.no_mans_land_shape_polygons == old.no_mans_land_shape_polygons,
        "deployment/NML",
    )
    require(
        (row.page, row.layout_id, row.pdf_sha256) == (s.source_page, s.layout_id, PDF),
        "territory source",
    )
    if row.page in VARIANTS:
        require(hashlib.sha256(lines).hexdigest() == LINES, "territory receipt")
        evidence = json.loads(lines)
        dots = evidence["raster"][str(row.page)]
        require(evidence["sha256"][1] == PDF and dots["xref"] == xref, "territory raster")
        _check_variant(row, number, xref, dots["line"]["count"])
    else:
        validate_territory_geometry(
            template_number=number, territories_by_role={a.role: a for a in t.territories}
        )
        require(
            s.territory_shape_specs == old.territory_shape_specs, "standard territory endpoints"
        )
    return t.attacker_edge, t.defender_edge


EVIDENCE = "bc73c9703b07edf2b567c96823ed145f9b18195c4ee21dc1b1ce6c3e0488ba67"
# The original witnesses authenticate the unchanged fields. Each replacement
# has separate pickup and native setup identities, never an inherited pose pin.
CORNERS = {
    23: (("terrain-area-05", "terrain-area-02"), ("terrain-area-12", "terrain-area-15")),
    41: (("fence0", "hover0"), ("fence1", "hover1")),
}
REVISIONS = {
    23: (
        "2cab01f38fff96ef68d872098ecffe61711df51475acb5fe9197a4e43d62af51",
        "f380cd286678e9a267f010a2073a11367efc1d3efbb9e1e1fdc9e77a20904f23",
    ),
    41: (
        "6d9766a0b3f7bbf623b7e1b25aec39c5d7ea0a21eb8616eb413b25ff16c22253",
        "8ff171249c7e7a2cafd655b826256aa5afbbb6ecf869d4182f88efb42486351c",
    ),
    44: (
        "f265237464b829e1d3b453cfd8a359119b51baa5c803ca7b87bf71b9c7a685e3",
        "43f3a0b5842b2e2e883642c9ce1cb3b50ce77d012f917ce897c0da15062eb36e",
    ),
    53: (
        "3e6c2fe903efc3054c343211489fcf1f442c64d04e4ddd62726b2bca8703a8f4",
        "5e8aa4900e3f311a46b4a505e3b0cc57ceaff8447ca40789925c2888b8ed5b38",
    ),
}


class Revision(msgspec.Struct, frozen=True):
    original_input_sha256: str
    pickup_sha256: str
    layout_sha256: str
    setup_sha256: str
    definition_sha256: str


def _canonical_sha(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    ).hexdigest()


def _check_revisions(revisions: dict[int, bytes]) -> None:
    require(revisions.keys() == REVISIONS.keys(), "both reviewed revisions required")
    for page, raw in revisions.items():
        require(hashlib.sha256(raw).hexdigest() == REVISIONS[page][0], "revision pickup hash")


def _corners(row: Row, layout: BattlefieldLayoutDefinition) -> EventBattlefieldLayoutSource:
    names = row.input_to_suffix["terrain_area_id"]
    new = {names[a.terrain_area_id]: a for a in layout.terrain_areas}
    ids = {a for a, _ in CORNERS[row.page]}
    specs = []
    for key, template, x, y, angle in row.definition.terrain_area_specs:
        if key in ids:
            area = new[key]
            require(area.footprint_template_id == template == "FOOTPRINT_6X2", "corner template")
            first = area.footprint_polygon[0]
            x, y, angle = first.x_inches, first.y_inches, area.rotation_degrees
        specs.append((key, template, x, y, angle))
    return replace(row.definition, terrain_area_specs=tuple(specs))


def _revise(row: Row, raw: bytes) -> tuple[EventBattlefieldLayoutSource, Revision]:
    pickup_sha, setup_sha = REVISIONS[row.page]
    release = pickup.read_pickup_release(raw, expected_sha256=pickup_sha)
    (record,) = release.records
    layout = record.layout
    if row.page in CORNERS:
        definition = _corners(row, layout)
    else:
        original = {
            key: (owner, preset, x, y, angle, t)
            for key, owner, preset, x, y, angle, t in row.definition.terrain_feature_placement_specs
        }
        names = row.input_to_suffix
        prior = []
        specs: list[EventTerrainFeaturePlacementSpec] = []
        changed = set()
        for p in layout.terrain_feature_placements:
            key = names["feature_id"][p.feature_id]
            owner, preset, x, y, angle, t = original[key]
            require(
                (
                    names["terrain_area_id"][p.terrain_area_id],
                    p.terrain_feature_preset_id,
                    p.local_transform,
                )
                == (owner, preset, t),
                "revision feature identity",
            )
            previous = replace(
                p, local_offset_x_inches=x, local_offset_y_inches=y, local_rotation_degrees=angle
            )
            prior.append(previous)
            if p != previous:
                changed.add((owner, preset))
            specs.append(
                (
                    key,
                    owner,
                    preset,
                    p.local_offset_x_inches,
                    p.local_offset_y_inches,
                    p.local_rotation_degrees,
                    t,
                )
            )
        expected = {
            (f"expansion-{n}", f"event-companion-exact-ruins-{part}")
            for n in (0, 1)
            for part in ("ef", "gh")
        }
        require(changed == expected and len(specs) == len(original), "revision scope")
        # Reverse only the three pose fields. Recovering the entire prior payload
        # proves that objective, terrain, ID, transform and grouping evidence survived.
        restored = replace(layout, terrain_feature_placements=tuple(prior))
        require(_canonical_sha(restored.to_payload()) == row.layout_sha256, "non-pose revision")
        definition = replace(row.definition, terrain_feature_placement_specs=tuple(specs))
    layouts = (layout,)
    pack = pickup.pickup_pack_from_release(
        base=native.warhammer_event_companion_2026_07_mission_pack(),
        release=release,
        deployment_maps=native._deployment_maps_from_typed_battlefield_layouts(
            typed_battlefield_layouts=layouts
        ),
        terrain_layouts=native._terrain_layouts_from_typed_battlefield_layouts(
            typed_battlefield_layouts=layouts
        ),
    )
    setup = MissionSetup.from_mission_pack(
        mission_pack=pack,
        mission_pool_entry_id=layout.battlefield_layout_id + ":pool",
        terrain_layout_id=layout.battlefield_layout_id,
        attacker_player_id="alfa" if row.page == 41 else "player-a",
        defender_player_id="bravo" if row.page == 41 else "player-b",
        attacker_force_disposition_id=record.dispositions[0],
        defender_force_disposition_id=record.dispositions[1],
    )
    require(
        MissionSetup.from_payload(setup.to_payload()) == setup
        and _canonical_sha(setup.to_payload()) == setup_sha,
        "revision setup",
    )
    return definition, Revision(
        row.input_sha256,
        pickup_sha,
        _canonical_sha(layout.to_payload()),
        setup_sha,
        hashlib.sha256(msgspec.json.encode(definition)).hexdigest(),
    )


class Receipt(msgspec.Struct, frozen=True, omit_defaults=True):
    page: int
    layout_id: str
    projection_sha256: str
    groups: int
    links: int
    icons: int
    component_pairs: Pairs
    blockers: tuple[str, ...]
    revision: Revision | None = None


class Icon(msgspec.Struct, frozen=True):
    kind: Literal["single", "separate"]
    pair: tuple[str, str]
    gap: float
    overlap: float


class Reviewed(msgspec.Struct, frozen=True):
    page: int
    id: str
    source_id: str
    form: str
    file_sha256: str
    layout_sha256: str
    template: int
    component_count: int
    objectives: tuple[tuple[str, float, float, tuple[str, ...]], ...]
    groups: dict[str, tuple[str, ...]] | None = None
    source_contacts: tuple[TerrainAreaContactArtifact, ...] | None = None
    component_contacts: Pairs | None = None


def _crosswalk(row: Row, v: Reviewed, layout: BattlefieldLayoutDefinition) -> int:
    prefix = row.layout_id + "-"
    names = row.input_to_suffix

    def canonical(key: str, identifier: str) -> str:
        return prefix + names[key][identifier] if names else identifier

    areas = {a.terrain_area_id: a.logical_terrain_area_id for a in layout.terrain_areas}
    features = {f.feature_id for f in layout.terrain_feature_placements}
    markers = {m.objective_marker_id for m in layout.objective_markers}
    groups = set(areas.values())
    require(
        len(features) == v.component_count
        and all(k.startswith(prefix) for k in set(areas) | groups | features | markers),
        "canonical identity",
    )
    if names:
        for key, ids in (
            ("terrain_area_id", set(areas)),
            ("feature_id", features),
            ("objective_marker_id", markers),
            ("groups", groups - set(areas)),
        ):
            require(
                len(names[key]) == len(ids) and {prefix + s for s in names[key].values()} == ids,
                "non-bijective " + key,
            )
        require(v.groups is not None, "membership evidence")
        if v.groups:
            actual = {g: sorted(a for a, k in areas.items() if k == g) for g in groups}
            mapped = {
                canonical("groups" if g in names["groups"] else "terrain_area_id", g): sorted(
                    canonical("terrain_area_id", a) for a in members
                )
                for g, members in v.groups.items()
            }
            require(actual == mapped, "physical/logical mapping")
    links = {
        a.objective_marker_id: sorted(a.terrain_area_ids) for a in layout.objective_terrain_areas
    }
    actual_markers = sorted(
        (m.objective_role.value, m.x_inches, m.y_inches, links[m.objective_marker_id])
        for m in layout.objective_markers
    )
    expected = sorted(
        (role, x, y, sorted(canonical("terrain_area_id", a) for a in refs))
        for role, x, y, refs in v.objectives
    )
    require(actual_markers == expected, "marker/area mapping")
    return sum(map(len, links.values()))


def _junctions(
    layout: BattlefieldLayoutDefinition, v: Reviewed, icons: tuple[Icon, ...]
) -> list[str]:
    prefix = layout.battlefield_layout_id + "-"
    areas = {a.terrain_area_id.removeprefix(prefix): a for a in layout.terrain_areas}
    shapes = {
        k: footprint_for_polygon(tuple((p.x_inches, p.y_inches) for p in a.footprint_polygon))
        for k, a in areas.items()
    }
    validate_contact_pairs("junctions", tuple(c.pair for c in icons), valid_ids=frozenset(areas))
    require(
        all(a.intersection(b).area <= 1e-6 for a, b in combinations(shapes.values(), 2)),
        "area overlap",
    )
    if v.source_contacts is not None:
        control = next(t for t in battlefield_artifact().layouts if t.source_page == v.page)
        require(control.terrain_area_contacts == v.source_contacts, "vector icon witness")
        require(
            {
                (m.objective_marker_id, m.objective_role.value, m.x_inches, m.y_inches)
                for m in layout.objective_markers
            }
            == {(o.objective_id, o.role, o.x_inches, o.y_inches) for o in control.objectives},
            "vector objective witness",
        )
        require(
            {
                (b.objective_marker_id, tuple(sorted(b.terrain_area_ids)))
                for b in layout.objective_terrain_areas
            }
            == {(o.objective_id, tuple(sorted(o.terrain_area_ids))) for o in control.objectives},
            "vector objective linkage",
        )
        require(
            len({c.source_icon_ids for c in v.source_contacts})
            == len(icons)
            == len(v.source_contacts),
            "icon count",
        )
        for c in v.source_contacts:
            require(
                len(c.source_pdf_seqnos)
                == len(c.source_pdf_drawing_indices_zero_based)
                == (1 if c.kind == "single" else 2),
                "drawing evidence",
            )
        require(
            {(c.kind, frozenset(c.terrain_area_ids)) for c in v.source_contacts}
            == {(icon.kind, frozenset(prefix + k for k in icon.pair)) for icon in icons},
            "icon pairing",
        )
    failures = []
    pending = {frozenset(pair) for pair in CORNERS.get(v.page, ())}
    for icon in icons:
        u, w = icon.pair
        gap = shapes[u].distance(shapes[w])
        overlap = shapes[u].intersection(shapes[w]).area
        if frozenset(icon.pair) in pending:
            joint = shapes[u].intersection(shapes[w])
            require(
                icon.kind == "separate"
                and gap == overlap == 0
                and getattr(joint, "geom_type", None) == "Point",
                "reviewed point junction",
            )
            pending.remove(frozenset(icon.pair))
        else:
            require(
                abs(icon.gap - gap) < 1e-10 and abs(icon.overlap - overlap) < 1e-10,
                "junction measurement",
            )
        try:
            check_junction(
                icon.kind,
                areas[u].logical_terrain_area_id == areas[w].logical_terrain_area_id,
                gap,
                overlap,
            )
        except ImportBlocked as error:
            failures.append(f"{error}: {u}/{w} ({gap:.12f})")
    require(not pending, "missing corner")
    return failures


type Point = tuple[float, float]
type Mirror = tuple[str, str, float, float]
type Occurrence = tuple[str, str, int | None, int, int, str]
type RasterGlyph = tuple[str, str, str, Point, Point, tuple[str, ...], float]
type VectorGlyph = tuple[str, str, str, Point, tuple[int, int], Point, Point, tuple[str, ...]]
type RasterIcon = tuple[tuple[str, str], str, Point, float, float, str, float]
type VectorIcon = tuple[str, str, tuple[str, str], Point, tuple[tuple[int, int], ...]]
type Junction = tuple[frozenset[str], str]


class Proof(msgspec.Struct, frozen=True):
    page: int
    id: str
    source_id: str
    source_row_sha256: str
    basis: Literal["raster", "vector"]
    glyphs: msgspec.Raw
    icons: msgspec.Raw
    icon_mate_index: tuple[int, ...]
    area_pairs: tuple[Mirror, ...] = ()
    component_pairs: tuple[Mirror, ...] = ()
    area_id: tuple[Occurrence, ...] = ()
    component_id: tuple[Occurrence, ...] = ()
    frame: tuple[float, ...] = ()
    image_sha256: str = ""
    xref: int = 0


class Evidence(msgspec.Struct, frozen=True):
    rows: tuple[Proof, ...]
    sha256: dict[str, str]
    aliases: dict[str, tuple[int, str, int, str]]


def _mates(pairs: tuple[Mirror, ...]) -> dict[str, str]:
    mates = {a: b for u, v, _, _ in pairs for a, b in ((u, v), (v, u))}
    require(len(mates) == 2 * len(pairs), "mirror collision")
    return mates


def _occurrences(items: tuple[Occurrence, ...], page: int, evidence: Evidence) -> dict[str, str]:
    require(len({q[4] for q in items}) == len(items), "duplicate artwork occurrence")
    for key, _, old, xref, _, _ in items:
        exemplar = evidence.aliases[str(xref)][0]
        if old is None:
            require(
                (page, key, xref, exemplar) == (9, "6x4-west-midfield-component-02", 2766, 5660),
                "crate alias",
            )
        else:
            require(exemplar == old, "image or mask alias")
    return {q[0]: q[-1] for q in items}


def _check_mates(mates: dict[str, str], ids: set[str]) -> None:
    require(
        mates.keys() == ids and all(a != b and mates.get(b) == a for a, b in mates.items()),
        "mirror identities",
    )


def _proof(
    proof: Proof,
    evidence: Evidence,
    source: EventBattlefieldLayoutSource,
    review: Reviewed,
    icons: tuple[Icon, ...],
) -> None:
    # The witness already maps input IDs by type. Never merge marker, group,
    # component and physical area namespaces, even where suffixes coincide.
    seen: list[Junction] = []
    glyphs: dict[str, tuple[str, Point, tuple[str, ...]]] = {}
    if proof.basis == "raster":
        areas = _mates(proof.area_pairs)
        components = _mates(proof.component_pairs)
        measured = {(frozenset(i.pair), i.kind): (i.gap, i.overlap) for i in icons}
        for pair, kind, _, gap, overlap, label, _ in msgspec.json.decode(
            proof.icons, type=tuple[RasterIcon, ...]
        ):
            key = (frozenset(pair), kind)
            require(
                label == kind
                or (
                    proof.page == 47
                    and key == (frozenset(("strip-1", "expansion-1")), "separate")
                    and label == "single"
                ),
                "unreviewed icon override",
            )
            require(
                key in measured
                and all(
                    abs(a - b) < 1e-9 for a, b in zip(measured[key], (gap, overlap), strict=True)
                ),
                "raster junction",
            )
            seen.append(key)
        for marker, observed, role, _, xy, refs, _ in msgspec.json.decode(
            proof.glyphs, type=tuple[RasterGlyph, ...]
        ):
            require(
                observed == role
                or (
                    proof.page == 51
                    and marker in {"expansion-01", "expansion-02"}
                    and observed == "central"
                    and role == "expansion"
                ),
                "unreviewed glyph override",
            )
            glyphs[marker] = (role, xy, tuple(sorted(refs)))
    else:
        areas = _occurrences(proof.area_id, proof.page, evidence)
        components = _occurrences(proof.component_id, proof.page, evidence)
        control = {
            c.source_icon_ids[0].removeprefix(proof.id + "-"): c
            for c in review.source_contacts or ()
        }
        for suffix, kind, members, _, drawings in msgspec.json.decode(
            proof.icons, type=tuple[VectorIcon, ...]
        ):
            icon = control[suffix]
            expected = tuple(
                zip(
                    icon.source_pdf_drawing_indices_zero_based,
                    (n + int(proof.page == 9) for n in icon.source_pdf_seqnos),
                    strict=True,
                )
            )
            require(
                icon.kind == kind
                and sorted(expected) == sorted(drawings)
                and sorted(icon.terrain_area_ids) == sorted(proof.id + "-" + m for m in members),
                "vector drawing",
            )
            seen.append((frozenset(members), kind))
        for marker, _, role, _, _, _, xy, refs in msgspec.json.decode(
            proof.glyphs, type=tuple[VectorGlyph, ...]
        ):
            glyphs[marker] = (role, xy, tuple(sorted(refs)))
    require(
        glyphs
        == {
            k: (r, (x, y), tuple(sorted(owners)))
            for k, _, r, x, y, owners in source.objective_terrain_area_specs
        },
        "glyph ownership",
    )
    by_area = {q[0]: q[1] for q in source.terrain_area_specs}
    by_feature = {q[0]: (q[1], q[2]) for q in source.terrain_feature_placement_specs}
    _check_mates(areas, set(by_area))
    _check_mates(components, set(by_feature))
    require(all(by_area[k] == by_area[v] for k, v in areas.items()), "mirror template")
    require(
        all(
            (areas[a], preset) == by_feature[components[k]] for k, (a, preset) in by_feature.items()
        ),
        "mirrored parent or preset",
    )
    require(
        len(proof.icon_mate_index) == len(seen) == len(icons)
        and set(seen) == {(frozenset(i.pair), i.kind) for i in icons},
        "junction inventory",
    )
    for i, (pair_ids, kind) in enumerate(seen):
        mate = proof.icon_mate_index[i]
        require(
            0 <= mate < len(seen)
            and proof.icon_mate_index[mate] == i
            and seen[mate] == (frozenset(areas[q] for q in pair_ids), kind),
            "icon counterpart",
        )


def build_catalog(
    inventory: bytes,
    packet: bytes,
    report: bytes,
    *,
    binding: bytes,
    lines: bytes,
    revisions: dict[int, bytes],
    sidecar: bytes,
) -> tuple[tuple[Receipt, ...], bytes]:
    """Return all 45 verified definitions and receipts atomically."""
    for label, data, digest in (
        ("inventory", inventory, INVENTORY),
        ("packet", packet, PACKET),
        ("report", report, REPORT),
        ("rail", binding, RAIL),
        ("lines", lines, LINES),
        ("sidecar", sidecar, EVIDENCE),
    ):
        require(hashlib.sha256(data).hexdigest() == digest, label + " hash")
    _check_revisions(revisions)
    evidence = msgspec.json.decode(sidecar, type=Evidence)
    require(
        evidence.sha256
        == {
            "inventory": INVENTORY,
            "october": BATTLEFIELD_ARTIFACT_SHA256,
            "pdf": PDF,
            "report": REPORT,
            "witnesses": PACKET,
        },
        "sidecar pins",
    )
    inv = json.loads(inventory)
    scan = json.loads(report)
    source = msgspec.json.decode(packet, type=Packet)
    require(
        msgspec.json.encode(source) == packet
        and source.inventory_sha256 == scan["inventory_sha256"] == INVENTORY
        and scan["packet_sha256"] == PACKET
        and inv["source_pdf_sha256"] == scan["pdf_sha256"] == PDF
        and source.source_scan_sha256 == scan["scan_sha256"],
        "provenance",
    )
    rail = json.loads(binding)
    custom = TerrainAreaFootprintTemplate.from_payload(rail["template"])
    extra = TerrainFeaturePreset.from_payload(rail["preset"])
    templates = ec.terrain_area_footprint_templates()
    presets = ec.terrain_feature_presets()
    base = next(p for p in presets if p.terrain_feature_preset_id == rail["base_preset"])
    require(
        extra
        == replace(
            base,
            terrain_feature_preset_id="review-p32-dense-long-pipes",
            footprint_template_id=custom.footprint_template_id,
        ),
        "rail geometry",
    )
    receipts = []
    layouts = []
    seen: set[tuple[str, str]] = set()
    for page, row, x, y, proof in zip(
        range(9, 54), source.rows, inv["rows"], scan["rows"], evidence.rows, strict=True
    ):
        v = msgspec.convert(x, type=Reviewed)
        s = row.definition
        require(
            page == row.page == v.page == y["page"]
            and s.layout_id == v.id == y["id"]
            and s.source_layout_id == v.source_id == row.source_layout_id
            and row.input_kind == v.form
            and row.input_sha256 == v.file_sha256 == y["input_sha256"]
            and row.layout_sha256 == v.layout_sha256 == y["layout_sha256"],
            "row identity",
        )
        require(
            hashlib.sha256(
                json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            ).hexdigest()
            == row.inventory_row_sha256
            and hashlib.sha256(msgspec.json.encode(row)).hexdigest() == y["source_row_sha256"],
            "row evidence",
        )
        require(
            dict(s.objective_role_counts) == x["roles"]["objective_role_counts"], "objective roles"
        )
        attacker, defender = check_regions(row, v.template, x.get("raster", {}).get("xref"), lines)
        require(
            (proof.page, proof.id, proof.source_id, proof.source_row_sha256)
            == (page, row.layout_id, row.source_layout_id, y["source_row_sha256"]),
            "sidecar predecessor",
        )
        if proof.basis == "raster":
            image = x["raster"]
            require(
                (proof.xref, proof.image_sha256, proof.frame)
                == (
                    image["xref"],
                    image["image_sha256"],
                    tuple(image["board_border_centers_pixels"]),
                ),
                "raster frame",
            )
        revision = None
        if page in REVISIONS:
            s, revision = _revise(row, revisions[page])
        shapes = (*templates, custom) if page == 32 else templates
        models = (*presets, extra) if page == 32 else presets
        layout = materialize(s, attacker, defender, shapes)
        if page in CORNERS:
            # These approved records were solved about their native centers.
            # Reconstructing centers from rounded anchor vertices changes the
            # final decimal of the rotated fence. Keep the exact signed input.
            accepted = (
                pickup.read_pickup_release(revisions[page], expected_sha256=REVISIONS[page][0])
                .records[0]
                .layout
            )
            prior_ids = row.input_to_suffix["terrain_area_id"]
            approved = {
                s.layout_id + "-" + prior_ids[a.terrain_area_id]: a for a in accepted.terrain_areas
            }
            updated = []
            for area in layout.terrain_areas:
                target = approved[area.terrain_area_id]
                require(
                    (
                        area.footprint_template_id,
                        area.local_transform,
                        area.rotation_degrees,
                        area.classification,
                    )
                    == (
                        target.footprint_template_id,
                        target.local_transform,
                        target.rotation_degrees,
                        target.classification,
                    ),
                    "reviewed corner identity",
                )
                updated.append(
                    replace(
                        area,
                        center_x_inches=target.center_x_inches,
                        center_y_inches=target.center_y_inches,
                        footprint_polygon=target.footprint_polygon,
                    )
                )
            layout = replace(layout, terrain_areas=tuple(updated))
        payload = layout.to_payload()
        layouts.append(payload)
        require(BattlefieldLayoutDefinition.from_payload(payload) == layout, "round trip")
        links = _crosswalk(row, v, layout)
        # Pickup markers can share a suffix with a terrain area. Preserve both typed IDs.
        ids = {
            ("layout", layout.battlefield_layout_id),
            *(("area", a.terrain_area_id) for a in layout.terrain_areas),
            *(("marker", m.objective_marker_id) for m in layout.objective_markers),
            *(("component", f.feature_id) for f in layout.terrain_feature_placements),
        }
        require(
            not seen.intersection(ids)
            and len(ids) == 1 + 16 + v.component_count + len(v.objectives),
            "duplicate canonical ID",
        )
        seen.update(ids)
        icons = msgspec.convert(y["contacts"], type=tuple[Icon, ...])
        _proof(proof, evidence, s, v, icons)
        failed = _junctions(layout, v, icons)
        pairs, unexpected = component_pairs(layout, shapes, models)
        if page == 9:
            # The original vector artifact lacked one western tall crate. Its extra
            # December xref is evidence for this occurrence only.
            crate = x["crate"]
            require(
                crate["source_pdf_sha256"] == PDF
                and crate["image_xref"] == 2766
                and crate["artwork_and_mask_verified_reference"]
                == "2a64c575b881eb64b47cbe3b7d2de3bc5d389f91fa5edb690ba15b1b2fbe9e6b",
                "crate provenance",
            )
            hover, tall = x["added_contact"]
            previous = next(t for t in battlefield_artifact().layouts if t.source_page == 9)
            require(
                {p.feature_id for p in layout.terrain_feature_placements}
                == {c.component_id for c in previous.terrain_components} | {tall}
                and (hover, tall) in pairs,
                "restored crate inventory",
            )
            require(
                any(
                    p.feature_id == tall
                    and p.terrain_feature_preset_id == "event-companion-exact-dense-tall-crates"
                    for p in layout.terrain_feature_placements
                ),
                "restored crate preset",
            )
        if v.component_contacts is not None:
            require(
                {frozenset(p) for p in v.component_contacts} == {frozenset(p) for p in pairs},
                "component ledger",
            )
        failed.extend(f"wall review: {u}/{w}" for u, w in unexpected)
        receipts.append(
            Receipt(
                page,
                s.layout_id,
                hashlib.sha256(msgspec.json.encode(payload, order="sorted")).hexdigest(),
                len({a.logical_terrain_area_id for a in layout.terrain_areas}),
                links,
                len(icons),
                pairs,
                tuple(failed),
                revision,
            )
        )
    require(
        not any(r.blockers for r in receipts),
        str([(r.page, r.blockers) for r in receipts if r.blockers]),
    )
    catalog = {
        "pdf": PDF,
        "inventory": INVENTORY,
        "packet": PACKET,
        "evidence": EVIDENCE,
        "rail": RAIL,
        "lines": LINES,
        "template": rail["template"],
        "preset": rail["preset"],
        "receipts": msgspec.to_builtins(receipts),
        "layouts": layouts,
    }
    return tuple(receipts), msgspec.json.encode(catalog, order="sorted")
