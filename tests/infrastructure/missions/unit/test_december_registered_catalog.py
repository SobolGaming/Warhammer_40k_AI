"""Admission through the registered mission, geometry and faction boundaries."""

from pathlib import Path

import pytest

from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine import missions
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
    validate_game_config_mission_setup,
)
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.rules import mission_pack_import as packs
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_12 as december,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


def test_standard_graph_resolves_all_reviewed_layouts() -> None:
    prior = packs.warhammer_event_companion_2026_07_mission_pack()
    assert (
        prior.source_package.source_commit_or_import_hash
        == "4832f73e470caa4d0906fef06af3f05f53b00a68bbfdbb3d2c639eec6e323fb0"
    )
    pack = missions.current_tournament_mission_pack()
    assert pack is packs.warhammer_event_companion_2026_12_mission_pack()
    assert missions.mission_pack_for_id(prior.mission_pack_id) is prior
    assert pack.source_version == "1.4"
    assert pack is missions.mission_pack_for_id(pack.mission_pack_id)
    assert len(pack.battlefield_layouts) == 45
    by_id = {item.battlefield_layout_id: item for item in pack.battlefield_layouts}
    pools = {e.mission_pool_entry_id: e for e in pack.mission_pool_entries}
    for page, layout in enumerate(december.catalog()[0], 9):
        lid = layout.battlefield_layout_id
        assert by_id[lid] == layout
        pool = pools["mission-" + lid]
        setup = MissionSetup.from_mission_pack(
            mission_pack=pack,
            mission_pool_entry_id=pool.mission_pool_entry_id,
            terrain_layout_id=layout.terrain_layout_id,
            attacker_player_id="player-a",
            defender_player_id="player-b",
            attacker_force_disposition_id=pool.player_force_disposition_id,
            defender_force_disposition_id=pool.opponent_force_disposition_id,
        )
        missions.validate_mission_setup_source_layout(setup)
        descriptor = runtime_ruleset_descriptor_for_mission_setup(setup, rules_overlay_ids=())
        validate_game_config_mission_setup(setup, ruleset_descriptor=descriptor)
        assert descriptor == RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27()
        missions.mission_scoring_policies_from_setup(setup)
        assert MissionSetup.from_payload(setup.to_payload()) == setup
        assert set(setup.terrain_areas) == set(layout.terrain_areas)
        assert set(setup.battlefield_regions) == set(layout.battlefield_regions)
        assert set(setup.objective_markers) == set(layout.objective_markers)
        assert set(setup.objective_terrain_areas) == set(layout.objective_terrain_areas)
        assert {f.feature_id for f in setup.terrain_features} == {
            f.feature_id for f in layout.terrain_feature_placements
        }
        if page in {23, 41}:
            assert (
                len({a.logical_terrain_area_id for a in setup.terrain_areas})
                == {23: 14, 41: 16}[page]
            )


def test_december_closed_source_and_scoring() -> None:
    package = prices.faction_package()
    assert len(package.source_evidence_catalog.records) == 112
    assert (
        package.source_catalog.catalog_sha256()
        == "8358782503e0cc0c7e16b15de4e3ca6f3e37050b0da0b19d350b6184cb0e36cb"
    )
    row = next(
        r
        for r in december.primary_mission_rows()
        if r.primary_mission_id == "primary-determined-acquisition"
    )
    assert [r.victory_points for r in row.scoring_rules] == [2, 3, 3]


@pytest.mark.parametrize(
    ("name", "total"),
    [
        ("anvanth-11th", 1915),
        ("berzerkers", 1990),
        ("cavalcade-shadow-bloodthirster", 1995),
        ("court-of-slaughter", 2000),
        ("monster-mash", 1990),
    ],
)
def test_december_muster(name: str, total: int) -> None:
    roster = load_player_army_list(
        Path("tests/fixtures/december_2026/army_lists") / (name + "-december-candidate.json")
    )
    catalog, geos = prices.roster_catalog(name)
    points = prices.source_package()
    request = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        points_source_package=points,
        army_id="control-a",
        player_id="player-a",
    )
    assert (
        calculate_mfm_army_points(
            catalog=catalog, request=request, source_package=points
        ).total_points
        == total
    )
    assert muster_army(
        catalog=catalog, request=request, model_geometries=geos
    ).roster_legality_report.is_legal

    current = current_tournament_muster(name, army_id="control-a", player_id="player-a")
    assert current.request == request
    assert current.catalog == catalog
    assert current.model_geometries == geos
    assert current.mission_pack is missions.current_tournament_mission_pack()
    assert request.points_source_package_id == "gw-11e-mfm-2026-12"
    assert calculate_mfm_army_points(
        catalog=current.catalog, request=current.request
    ) == calculate_mfm_army_points(catalog=catalog, request=request, source_package=points)

    if name in {"monster-mash", "cavalcade-shadow-bloodthirster"}:
        (outbreak,) = (
            a
            for a in catalog.datasheet_by_id("000001132").abilities
            if a.ability_id == "000001132:infected-outbreak"
        )
        assert outbreak.source_id == "faction-app:chaos-daemons:datasheet:plaguebearers"
        page = next(
            o for o in prices.source_audit().observations if o.source_id == outbreak.source_id
        )
        assert (
            outbreak.effect_description
            == page.operative_text.split("Infected Outbreak\n\n")[1].split("\n\n")[0]
        )
        assert outbreak.support.value == "unsupported"
        assert outbreak.rule_ir_payload is None
        assert len(outbreak.rule_ir_diagnostics) == 4
        assert all(d["blocking"] is True for d in outbreak.rule_ir_diagnostics)
