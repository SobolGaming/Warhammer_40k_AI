"""Admission through the registered mission, geometry and faction boundaries."""

import hashlib
import json
from dataclasses import replace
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
    from tests.support import reactive_stock, sticky_stock, weapon_grant_stock
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import target_profile_v1008

    primary = prices.source_package()
    assert prices.roster_prices("chaos-daemons") is primary
    supplemental = prices.roster_prices("genestealer-cults")
    assert replace(supplemental, factions=primary.factions) == primary
    assert not {f.faction_id for f in supplemental.factions}.intersection(
        f.faction_id for f in primary.factions
    )
    reviewed = (
        target_profile_v1008.stock_control()[2],
        reactive_stock.stock_control()[2],
        sticky_stock.stock_control()[2],
        weapon_grant_stock.stock_control()[2],
    )
    for source in reviewed:
        assert replace(source, factions=primary.factions) == primary
    # Additional native-faction price rows from the December v1.7 MFM.
    # Keep the existing control union exact, including earlier named exceptions.
    raw = (Path(__file__).parents[3] / "data/december-price-origins.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "f48e890b2ab7af84dcce6aa91fe1f9778f175959c4f3e91dbec6c59e899551f4"
    )
    origins = json.loads(raw)
    assert origins["version"] == supplemental.source_version
    additions = {row[0]: row[1] for row in origins["rows"].values()}
    assert len(additions) == len(origins["rows"]) == 596
    assert len(origins["individually_reviewed"]) == 211
    assert not set(origins["individually_reviewed"]).intersection(origins["rows"])
    principal = origins["individually_reviewed"] | origins["rows"]
    assert len({row[0] for row in principal.values()}) == 807
    assert set(origins["pages"]) == {
        "https://mfm.warhammer-community.com/en/" + sid.split(":")[2]
        for sid, _, _ in principal.values()
    }
    root = Path(__file__).parents[4] / "data/source_audits/december_v1008"
    routes = json.loads((root / "routes.json").read_bytes())
    schedule = json.loads((root / "roadmap_r41/packages.json").read_bytes())
    assert {k for k, group in schedule["sheets"].items() if group[1] == "P01"} == (
        set(principal) | set(origins["linked_only"])
    )
    # The pilot disembarks from Canis Rex without a separate roster charge.
    pilot = "imperial-knights/units/sir-hekhtur"
    carrier = "imperial-knights/units/canis-rex"
    assert origins["linked_only"] == {
        pilot: [carrier, routes[pilot]["raw_main_sha256"], routes[carrier]["raw_main_sha256"]]
    }
    knights = supplemental.faction_by_id("imperial-knights")
    assert not any(unit.unit_id == "sir-hekhtur" for unit in knights.units)
    available = {
        unit.source_id: unit
        for bundle in (primary, supplemental)
        for group in bundle.factions
        for unit in group.units
        if unit.source_id.startswith(group.source_id + ":unit:")
    }
    for route, (source_id, expected_hash, card) in principal.items():
        assert routes[route]["raw_main_sha256"] == card
        payload = json.dumps(
            available[source_id].to_payload(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        assert hashlib.sha256(payload.encode()).hexdigest() == expected_hash
    kit_raw = (Path(__file__).parents[3] / "data/december-kit-price-origins.json").read_bytes()
    assert (
        hashlib.sha256(kit_raw).hexdigest()
        == "1435233c3b31442839e3a7816bf285c4d123390fd08083296836867ebfd2427a"
    )
    kit = json.loads(kit_raw)
    assert len(kit) == 13
    existing_kits = {
        "tau-empire/units/kroot-farstalkers": "tau-empire:unit:units-kroot-farstalkers",
        "genestealer-cults/units/neophyte-hybrids": "genestealer-cults:unit:units-neophyte-hybrids",
    }
    assert set(kit).isdisjoint(existing_kits)
    assert set(kit) | set(existing_kits) == {
        route for route, group in schedule["sheets"].items() if group[1] == "P02"
    }
    for suffix in existing_kits.values():
        assert "gw-11e-mfm-2026-12:faction:" + suffix in available
    assert not set(kit).intersection(principal)
    for route, (source, expected, card) in kit.items():
        assert card == routes[route]["raw_main_sha256"]
        assert source not in additions
        assert source in available, route
        additions[source] = expected
    seen: set[str] = set()
    assert {f.faction_id for f in supplemental.factions} == {
        f.faction_id for source in reviewed for f in source.factions
    } | {sid.split(":")[2] for sid in additions}
    for faction in supplemental.factions:
        originals = [
            f for source in reviewed for f in source.factions if f.faction_id == faction.faction_id
        ]
        if originals:
            assert faction.raw_name == originals[0].raw_name
        else:
            assert (
                faction.raw_name
                == {
                    "adepta-sororitas": "Adepta Sororitas",
                    "death-guard": "Death Guard",
                    "deathwatch": "Deathwatch",
                    "imperial-agents": "Imperial Agents",
                    "imperial-knights": "Imperial Knights",
                }[faction.faction_id]
            )
            assert faction.url_path == "/en/" + faction.faction_id
            assert (
                faction.source_id
                == f"{supplemental.source_package_id}:faction:{faction.faction_id}"
            )
        for original in originals:
            assert (original.source_id, original.url_path) == (faction.source_id, faction.url_path)
            if original.raw_name != faction.raw_name:
                assert (faction.faction_id, faction.raw_name, original.raw_name) == (
                    "leagues-of-votann",
                    "Leagues of Votann",
                    "Leagues Of Votann",
                )
        expected_units = {u for f in originals for u in f.units}
        if faction.faction_id == "necrons":
            # December MFM v1.7, all three printed Convergence price brackets.
            stele = faction.unit_by_record_id("units-convergence-of-dominion")
            assert stele.source_id == (
                "gw-11e-mfm-2026-12:faction:necrons:unit:units-convergence-of-dominion"
            )
            record = json.dumps(
                stele.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            assert hashlib.sha256(record.encode()).hexdigest() == (
                "83502fe72642f4d46517990212e22ca37c3fcecfed2728939b967d39f9361a17"
            )
            expected_units.add(stele)
        if faction.faction_id == "space-marines":
            # December MFM v1.7, complete Lieutenant record including all Support links.
            (lieutenant,) = (u for u in faction.units if u.unit_id == "lieutenant")
            assert lieutenant.source_id == (
                "gw-11e-mfm-2026-12:faction:space-marines:unit:units-lieutenant"
            )
            assert lieutenant.cost_brackets[0].rows[0].points == 50
            record = json.dumps(
                lieutenant.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            assert hashlib.sha256(record.encode()).hexdigest() == (
                "9c4c7ec34ca34f2c8a7edcbc82f25ce640d76e6d300749efa916fb7827e409c0"
            )
            expected_units.add(lieutenant)
        if faction.faction_id == "chaos-space-marines":
            # December MFM v1.7, source page pinned in reactive-move-stock-v1008.json.
            from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
                shadow_legion_allies_v1008,
            )

            (firebrand,) = (
                a.cost
                for a in shadow_legion_allies_v1008.assemblies().allies
                if a.cost.unit_id == "cultist-firebrand"
            )
            assert firebrand.source_id == (
                "gw-11e-mfm-2026-12:faction:chaos-space-marines:unit:units-cultist-firebrand"
            )
            assert [
                (b.unit_number_min, b.unit_number_max, [(r.model_count, r.points) for r in b.rows])
                for b in firebrand.cost_brackets
            ] == [(1, 2, [(1, 45)]), (3, None, [(1, 50)])]
            assert firebrand.leader_allowance is not None
            assert firebrand.leader_allowance.allowed_bodyguard_unit_ids == (
                "accursed-cultists",
                "cultist-mob",
            )
            record = json.dumps(
                firebrand.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            assert hashlib.sha256(record.encode()).hexdigest() == (
                "28fb9227fbbecd872f0cb87208f49a0b32da40ab970ba7a7fbf1e7389b19cc33"
            )
            expected_units.add(firebrand)
        if faction.faction_id == "space-wolves":
            # December MFM v1.7, source page pinned in weapon-grant-stock-v1008.json.
            (logan,) = (u for u in faction.units if u.unit_id == "logan-grimnar")
            (bracket,) = logan.cost_brackets
            (cost,) = bracket.rows
            assert (cost.model_count, cost.points) == (1, 170)
            assert logan.leader_allowance is not None
            assert logan.leader_allowance.allowed_bodyguard_unit_ids == (
                "terminator-assault-squad",
                "terminator-squad",
                "wolf-guard-terminators",
            )
            record = json.dumps(
                logan.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            assert hashlib.sha256(record.encode()).hexdigest() == (
                "a5f8a3b8ba6f54bb5bd0cd3787e78aaee36bdd184f8efcef08baab30c764163e"
            )
            expected_units.add(logan)
        expected_detachments = {d for f in originals for d in f.detachments}
        if faction.faction_id == "deathwatch":
            # December v1.7 Deathwatch entry, including all four enhancement rows.
            (gladius,) = (d for d in faction.detachments if d.detachment_id == "gladius-task-force")
            entry = json.dumps(
                gladius.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            assert hashlib.sha256(entry.encode()).hexdigest() == (
                "2abb4d8ef686c7ae6ad78930c7f06d200cb99fd1cbaae73c638a44a05e0996e0"
            )
            expected_detachments.add(gladius)
        if faction.faction_id == "space-marines":
            (captain,) = (u for u in faction.units if u.unit_id == "captain-in-phobos-armour")
            (bracket,) = captain.cost_brackets
            (cost,) = bracket.rows
            assert (cost.model_count, cost.points) == (1, 75)
            assert captain.leader_allowance is not None
            assert len(captain.leader_allowance.allowed_bodyguard_unit_ids) == 7
            record = json.dumps(
                captain.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            assert hashlib.sha256(record.encode()).hexdigest() == (
                "b13a127f3805dbe9de0b6ce377bd645cc40fd0e2cbd2fd4089246bae52c955e0"
            )
            (shock,) = (d for d in faction.detachments if d.detachment_id == "phobos-shock-force")
            assert shock.detachment_point_cost == 1
            assert shock.force_disposition_ids == ("disruption",)
            assert not shock.enhancements
            entry = json.dumps(
                shock.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            assert hashlib.sha256(entry.encode()).hexdigest() == (
                "ea4b60553f91068368a780cbfaa4698bf377d64105661579669b48587bbd2d00"
            )
            expected_units.add(captain)
            expected_detachments.add(shock)
        for unit in faction.units:
            if unit.source_id in additions:
                assert unit not in expected_units
                assert unit.source_id not in seen
                assert unit.source_id.startswith(faction.source_id + ":unit:")
                encoded = json.dumps(
                    unit.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode()
                assert hashlib.sha256(encoded).hexdigest() == additions[unit.source_id]
                seen.add(unit.source_id)
                expected_units.add(unit)
        assert set(faction.units) == expected_units
        assert set(faction.detachments) == expected_detachments

    assert seen == set(additions)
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
