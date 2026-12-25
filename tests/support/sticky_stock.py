"""Scoped December v1008 stock controls for Movement phase Secured sessions."""

import json
from functools import cache
from hashlib import sha256
from pathlib import Path

from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.selected_target_defence import A, B

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    DedicatedTransportCapacityProfile,
    DedicatedTransportManifest,
    WarlordSelection,
)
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

_CAPTAIN = ("captain-in-gravis-armour", 90)
_STOCK = {
    "tactical-brethren": (_CAPTAIN,),
    "emperors-chosen": (("shield-captain-in-allarus-terminator-armour", 175),),
    "gravis-siege-force": (_CAPTAIN,),
    "gauntlet-task-force": (("rhino", 75), ("intercessor-squad", 80), ("bladeguard-ancient", 70)),
    "taktikal-brigade": (("stormboyz", 65), ("warboss-in-mega-armour", 115)),
    "hand-of-the-dynasty": (("immortals", 65), ("overlord", 90)),
    "sekhetar-cohort": (("sekhetar-robots", 85), ("infernal-master", 100)),
    "advanced-acquisition-cadre": (("pathfinder-team", 85), ("ethereal", 40)),
}


@cache
def stock_control() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...], MfmSourcePackage]:
    raw = (Path(__file__).parents[1] / "data" / "sticky-stock-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "82175979d94b1c5126999426eadf910e1c8bb32bce68412bf8cdb30448224543"
    )
    data = json.loads(raw)
    return (
        ArmyCatalog.from_payload(data["stock_catalog"]),
        tuple(ModelGeometryCatalogRecord.from_payload(row) for row in data["geometries"]),
        MfmSourcePackage.from_payload(data["mfm"]),
    )


def _rhino_manifest(battleline: bool) -> DedicatedTransportManifest:
    source = "faction-app:space-marines:datasheet:rhino:app-data-1008"
    return DedicatedTransportManifest(
        "target",
        ("cargo" if battleline else "warlord",),
        DedicatedTransportCapacityProfile(
            "rhino",
            12,
            required_keywords=("ADEPTUS ASTARTES", "INFANTRY"),
            excluded_keywords=("GRAVIS", "JUMP PACK", "TERMINATOR"),
            source_id=source,
        ),
        source,
    )


def _army(
    det: str, player: str, army_id: str, unit: str, *, battleline: bool = True
) -> ArmyMusterRequest:
    catalog, _, pkg = stock_control()
    d = next(d for d in catalog.detachments if d.detachment_id == det)
    units: list[PlayerArmyListUnit] = []
    for i, (sheet, cost) in enumerate(_STOCK[det]):
        selection = UnitMusterSelection(
            unit if i == 0 else "cargo" if sheet == "intercessor-squad" else "warlord",
            sheet,
            tuple(
                ModelProfileSelection(row.model_profile_id, row.min_models)
                for row in catalog.datasheet_by_id(sheet).composition
            ),
        )
        units.append(PlayerArmyListUnit(selection, cost))
    leader = units[-1].selection
    roster = PlayerArmyList(
        det,
        det,
        d.faction_id,
        DetachmentSelection(d.faction_id, (det,)),
        d.force_disposition_ids[0],
        BattleSize.INCURSION,
        sum(entry.declared_points for entry in units),
        tuple(units),
        PlayerArmyListProvenance("sticky-stock", "40k.app", "1008", pkg.source_package_id),
        warlord_selection=WarlordSelection(
            leader.model_profile_selections[0].model_profile_id,
            1,
            leader.unit_selection_id,
            "core:muster-warlord-selection",
        ),
        dedicated_transport_manifests=(_rhino_manifest(battleline),)
        if det == "gauntlet-task-force"
        else (),
    )
    return army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        points_source_package=pkg,
        army_id=army_id,
        player_id=player,
    )


def config(det: str, *, battleline: bool = True) -> GameConfig:
    catalog, geo, _ = stock_control()
    disp = next(d for d in catalog.detachments if d.detachment_id == det).force_disposition_ids[0]
    armies = (
        _army(det, A, "army-alpha", "target", battleline=battleline),
        _army("tactical-brethren", B, "army-beta", "enemy"),
    )
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{disp}-vs-priority-assets-layout-3",
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id=disp,
        defender_force_disposition_id="priority-assets",
    )
    return GameConfig(
        private_rng_seed=fixture_private_rng_seed(det),
        game_id=det,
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


def poses(det: str, *, battleline: bool = True) -> dict[str, tuple[Pose, ...]]:
    # Layout 3 central terrain areas. Keep the Take and Hold horizontal lane clear.
    x, y = {
        "emperors-chosen": (18.75, 32.0),
        "gauntlet-task-force": (21.75, 22.5),
        "gravis-siege-force": (22.5, 38.25),
        "taktikal-brigade": (22.5, 38.25),
        "hand-of-the-dynasty": (22.5, 38.25),
        "sekhetar-cohort": (24.0, 34.0),
        "advanced-acquisition-cadre": (21.75, 23.5),
    }[det]
    catalog, _, _ = stock_control()
    sheet = catalog.datasheet_by_id(_STOCK[det][0][0])
    count = sum(row.min_models for row in sheet.composition)
    gap = 1.7 if det == "sekhetar-cohort" else 1.35
    target = tuple(Pose.at(x - gap * i, y) for i in range(count))
    if det == "advanced-acquisition-cadre":
        target = tuple(Pose.at(x - 1.1 * (i % 5), y - 1.1 * (i // 5)) for i in range(count))
    positions = {"target": target, "enemy": (Pose.at(x + 9, y),)}
    if det == "gauntlet-task-force" and not battleline:
        positions["cargo"] = tuple(Pose.at(39 - 1.35 * i, 3) for i in range(5))
    elif len(_STOCK[det]) > 1:
        positions["warlord"] = (Pose.at(39, 3),)
    return positions
