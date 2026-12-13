"""The inactive importer must preserve runtime distinctions even on malformed evidence."""

from dataclasses import replace

import msgspec
import pytest
from tools.build_event_companion_v14 import (
    PDF,
    TERRITORIES,
    VARIANTS,
    ImportBlocked,
    Row,
    build_catalog,
    check_junction,
    check_mates,
    check_regions,
    check_revisions,
    check_variant,
    component_pairs,
    materialize,
)

from warhammer40k_core.geometry.shapely_backend import deployment_zone_shapes_cover_polygon
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_06 as ec,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_layouts_2026_06 as layouts,
)


def test_manifest_rejects_edited_source_before_decoding() -> None:
    with pytest.raises(ImportBlocked, match="inventory"):
        build_catalog(b"{}", b"{}", b"{}", binding=b"", lines=b"", revisions={}, sidecar=b"")


def test_separate_is_not_an_exemption() -> None:
    check_junction("separate", False, 0.05, 0.0)
    for kind, grouped in (("single", True), ("separate", False)):
        with pytest.raises(ImportBlocked, match="closure"):
            check_junction(kind, grouped, 0.050002, 0.0)
        with pytest.raises(ImportBlocked, match="closure"):
            check_junction(kind, grouped, 0.0, 0.000002)
        with pytest.raises(ImportBlocked, match="group"):
            check_junction(kind, not grouped, 0, 0)


def test_control_projection_roundtrip_and_exact_components() -> None:
    control = ec.battlefield_layout_definitions()[4]
    source = layouts.BATTLEFIELD_LAYOUTS_BY_ID[control.battlefield_layout_id]
    layout = materialize(
        source, control.attacker_edge, control.defender_edge, ec.terrain_area_footprint_templates()
    )
    assert layout.battlefield_layout_id == control.battlefield_layout_id
    assert layout.terrain_layout_id == control.terrain_layout_id
    assert [(m.objective_marker_id, m.x_inches, m.y_inches) for m in layout.objective_markers] == [
        (m.objective_marker_id, m.x_inches, m.y_inches) for m in control.objective_markers
    ]
    pairs, unexpected = component_pairs(
        layout, ec.terrain_area_footprint_templates(), ec.terrain_feature_presets()
    )
    assert len(pairs) == 6
    assert not unexpected
    original, *rest = layout.terrain_feature_placements
    outside = replace(original, local_offset_x_inches=90.0)
    invalid = replace(layout, terrain_feature_placements=(outside, *rest))
    from warhammer40k_core.engine.terrain_feature_factory import TerrainFeatureFactoryError

    with pytest.raises(TerrainFeatureFactoryError, match="fit within"):
        component_pairs(
            invalid, ec.terrain_area_footprint_templates(), ec.terrain_feature_presets()
        )


@pytest.mark.parametrize("page", [39, 43])
def test_only_reviewed_december_variant_accepts_new_endpoints(page: int) -> None:
    # Unit control for the variant predicate. Real packets must also pass the byte
    # pins in audit() before they can reach this predicate.
    lid, pickup, digest, xref, count = VARIANTS[page]
    standard = next(
        s for s in ec.battlefield_layout_definitions() if s.battlefield_layout_id == lid
    )
    control = layouts.BATTLEFIELD_LAYOUTS_BY_ID[lid]
    assert control.territory_shape_specs[0][1][0][:2] == ((0.0, 26.0), (44.0, 34.0))
    row = Row(
        "inactive-event-companion-v1.4-source-row",
        page,
        lid,
        control.source_layout_id,
        "pickup_v2",
        PDF,
        pickup,
        digest,
        "unit-control",
        control,
        {},
    )
    with pytest.raises(ImportBlocked, match="endpoints"):
        check_variant(row, 1, xref, count)
    edited = replace(control, territory_shape_specs=TERRITORIES)
    variant = msgspec.structs.replace(row, definition=edited)
    check_variant(variant, 1, xref, count)
    with pytest.raises(ImportBlocked, match="receipt"):
        check_regions(variant, 1, xref, b"{}")
    for invalid in (
        msgspec.structs.replace(variant, pdf_sha256="wrong"),
        msgspec.structs.replace(variant, input_sha256=digest),
        msgspec.structs.replace(variant, layout_sha256=pickup),
    ):
        with pytest.raises(ImportBlocked, match="binding"):
            check_variant(invalid, 1, xref, count)
    with pytest.raises(ImportBlocked, match="binding"):
        check_variant(variant, 1, xref + 1, count)
    rebuilt = materialize(edited, "north", "south", ec.terrain_area_footprint_templates())
    assert rebuilt.deployment_zones == standard.deployment_zones
    for a, b in zip(rebuilt.battlefield_regions, standard.battlefield_regions, strict=True):
        assert a.region_id == b.region_id
        assert (a.shape != b.shape) == (a.region_kind.value == "territory")

    for x, y, old_owner, new_owner in (
        (5.5, 27.375, "attacker", "defender"),
        (38.5, 32.625, "defender", "attacker"),
    ):
        polygon = ((x - 0.1, y - 0.1), (x + 0.1, y - 0.1), (x + 0.1, y + 0.1), (x - 0.1, y + 0.1))
        for layout, owner in ((standard, old_owner), (rebuilt, new_owner)):
            assert {
                r.owner_role
                for r in layout.battlefield_regions
                if deployment_zone_shapes_cover_polygon(shapes=(r.shape,), polygon=polygon)
            } == {owner, None}


def test_unchanged_page_37_rejects_variant() -> None:
    control = next(
        s
        for s in ec.battlefield_layout_definitions()
        if layouts.BATTLEFIELD_LAYOUTS_BY_ID[s.battlefield_layout_id].source_page == 37
    )
    s = layouts.BATTLEFIELD_LAYOUTS_BY_ID[control.battlefield_layout_id]
    row = Row(
        "inactive-event-companion-v1.4-source-row",
        37,
        s.layout_id,
        s.source_layout_id,
        "october_control_row",
        PDF,
        "unit-control",
        "unit-control",
        "unit-control",
        s,
        {},
    )
    assert check_regions(row, 1, None, b"") == ("north", "south")
    with pytest.raises(ImportBlocked, match="standard territory"):
        check_regions(
            msgspec.structs.replace(row, definition=replace(s, territory_shape_specs=TERRITORIES)),
            1,
            None,
            b"",
        )


@pytest.mark.parametrize("revisions", [{44: b"x"}, {53: b"x"}, {44: b"x", 53: b"y", 41: b"z"}])
def test_requires_exact_successor_set(revisions: dict[int, bytes]) -> None:
    with pytest.raises(ImportBlocked, match="both reviewed"):
        check_revisions(revisions)


def test_rejects_forged_successor() -> None:
    with pytest.raises(ImportBlocked, match="revision pickup hash"):
        check_revisions(dict.fromkeys((23, 41, 44, 53), b"unreviewed"))


def test_only_reciprocal_physical_and_component_mirrors() -> None:
    ids = {"first", "second"}
    check_mates({"first": "second", "second": "first"}, ids)
    with pytest.raises(ImportBlocked, match="mirror identities"):
        check_mates({"first": "second", "second": "second"}, ids)
