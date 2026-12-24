"""Scoped December v1008 stock controls for paid reactive movement sessions."""

import json
from functools import cache
from hashlib import sha256
from pathlib import Path

from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.selected_target_defence import A, B

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListProvenance,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mfm_source import MfmSourcePackage

_STOCK: dict[str, tuple[tuple[str, int], ...]] = {
    "chaos-space-marines": (("csm-v1008:havocs", 125), ("csm-v1008:chaos-lord", 95)),
    "dark-angels": (("sammael", 120),),
    "blood-angels": (("sanguinary-guard", 135), ("bladeguard-ancient", 70)),
    "genestealer-cults": (("purestrain-genestealers", 80), ("primus", 75)),
    "adeptus-custodes": (
        ("custodian-wardens", 190),
        ("shield-captain-in-allarus-terminator-armour", 175),
    ),
    "astra-militarum": (("commissar", 30),),
    "space-marines": (("bladeguard-ancient", 70),),
    "necrons": (("lokhust-heavy-destroyers", 50), ("overlord", 90)),
    "leagues-of-votann": (("hernkyn-pioneers", 85), ("kahl", 75)),
    "orks": (("stormboyz", 65), ("warboss-in-mega-armour", 115)),
    "grey-knights": (("interceptor-squad", 135), ("brotherhood-champion", 75)),
}


@cache
def stock_control() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...], MfmSourcePackage]:
    raw = (Path(__file__).parents[1] / "data" / "reactive-move-stock-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "04e13bdba8060172a5800372149c1f95b3452c7fadd9c112267e329a73b2b241"
    )
    data = json.loads(raw)
    catalog = ArmyCatalog.from_payload(data["stock_catalog"])
    geometries = tuple(ModelGeometryCatalogRecord.from_payload(g) for g in data["geometries"])
    profiles = {p.model_profile_id for d in catalog.datasheets for p in d.model_profiles}
    assert len(geometries) == len(profiles)
    assert {g.model_profile_id for g in geometries} == profiles
    return catalog, geometries, MfmSourcePackage.from_payload(data["mfm"])


def army(
    detachment: str, player: str, army_id: str, unit: str, *, second_enemy: bool = False
) -> ArmyMusterRequest:
    catalog, _, pkg = stock_control()
    d = next(d for d in catalog.detachments if d.detachment_id == detachment)
    stock = _STOCK[d.faction_id]
    # All detachment prices are captured for binding tests. A complete, measured
    # set of stock units is separately required before constructing a roster.
    if not {sheet for sheet, _ in stock}.issubset(d.unit_datasheet_ids):
        raise ValueError(f"Incomplete December stock geometry for {detachment}.")
    units: list[PlayerArmyListUnit] = []
    for i, (sheet, cost) in enumerate(stock):
        composition = catalog.datasheet_by_id(sheet).composition
        selection = UnitMusterSelection(
            "warlord" if i else unit,
            sheet,
            tuple(
                ModelProfileSelection(row.model_profile_id, row.min_models) for row in composition
            ),
        )
        units.append(PlayerArmyListUnit(selection, cost))
    leader = units[-1].selection
    if second_enemy:
        assert detachment == "tactical-brethren"
        units.append(
            PlayerArmyListUnit(
                UnitMusterSelection("enemy2", leader.datasheet_id, leader.model_profile_selections),
                70,
            )
        )
    al = PlayerArmyList(
        detachment,
        detachment,
        d.faction_id,
        DetachmentSelection(d.faction_id, (detachment,)),
        d.force_disposition_ids[0],
        BattleSize.INCURSION,
        sum(entry.declared_points for entry in units),
        tuple(units),
        PlayerArmyListProvenance("reactive-stock", "40k.app", "1008", pkg.source_package_id),
        warlord_selection=WarlordSelection(
            leader.model_profile_selections[0].model_profile_id,
            1,
            leader.unit_selection_id,
            "core:muster-warlord-selection",
        ),
    )
    return army_muster_request_from_player_army_list(
        catalog=catalog, army_list=al, points_source_package=pkg, army_id=army_id, player_id=player
    )


def config(detachment: str, seed: str, *, second_enemy: bool = False) -> GameConfig:
    catalog, geo, _ = stock_control()
    disp = next(
        d for d in catalog.detachments if d.detachment_id == detachment
    ).force_disposition_ids[0]
    armies = (
        army(detachment, A, "army-alpha", "target"),
        army("tactical-brethren", B, "army-beta", "enemy", second_enemy=second_enemy),
    )
    assert all(r.roster_legality_required for r in armies)
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{disp}-vs-priority-assets-layout-3",
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id=disp,
        defender_force_disposition_id="priority-assets",
    )
    return GameConfig(
        private_rng_seed=fixture_private_rng_seed(seed),
        game_id=seed,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=armies,
        model_geometries=geo,
        player_ids=(A, B),
        turn_order=(A, B),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )


def poses(
    detachment: str, gap: float, *, second_enemy: bool = False, enemy2_at_warlord: bool = False
) -> dict[str, tuple[Pose, ...]]:
    catalog, _, _ = stock_control()
    owner = next(d for d in catalog.detachments if d.detachment_id == detachment).faction_id
    stock = _STOCK[owner]
    sheet = catalog.datasheet_by_id(stock[0][0])
    b = sheet.model_profiles[0].base_size
    diameter = b.diameter_mm if b.diameter_mm is not None else b.length_mm
    assert diameter is not None
    spacing = diameter / 25.4 + 0.08
    count = sum(row.min_models for row in sheet.composition)
    x = 10.0
    target = tuple(Pose.at(x - spacing * i, 2.4) for i in range(count))
    positions = {"target": target, "enemy": (Pose.at(x + (diameter + 40) / 50.8 + gap, 2.4),)}
    if len(stock) == 2:
        positions["warlord"] = (Pose.at(39, 3),)
    if second_enemy:
        positions["enemy2"] = (
            Pose.at(37, 3)
            if enemy2_at_warlord
            else Pose.at(x - spacing * (count - 1) - (diameter + 40) / 50.8 - 0.25, 2.4),
        )
    return positions
