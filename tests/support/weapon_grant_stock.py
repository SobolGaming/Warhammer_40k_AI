"""Priced December stock rosters for selected-unit weapon grants."""

import json
from functools import cache
from hashlib import sha256
from pathlib import Path

from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.cavalcade_detachment_fixtures import grant_cp
from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.selected_target_defence import A, B

from warhammer40k_core.adapters.local_session import LocalGameSession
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
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListProvenance,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mfm_source import MfmSourcePackage

_ANCIENT = ("bladeguard-ancient", 70)
_CAPTAIN = ("captain-in-gravis-armour", 90)
_CHAMPION = ("brotherhood-champion", 75)
STOCK = {
    "tactical-brethren": (_ANCIENT,),
    "gravis-siege-force": (_CAPTAIN,),
    "gravis-linebreaker-force": (_CAPTAIN,),
    "medusas-wrath": (_CAPTAIN,),
    "shoota-boyz": (("warboss-in-mega-armour", 115),),
    "vow-sworn-crusaders": (_ANCIENT,),
    "saga-of-the-great-wolf": (_ANCIENT,),
    "saga-of-the-beastslayer": (("wulfen", 90), _ANCIENT),
    "argent-assault": (("paladin-squad", 230), _CHAMPION),
    "immaterial-interdiction": (("interceptor-squad", 135), _CHAMPION),
    "farseekers": (("hernkyn-pioneers", 85), ("kahl", 75)),
    "grav-assault-force": (
        ("pallas-grav-attack", 125),
        ("shield-captain-in-allarus-terminator-armour", 175),
    ),
}


@cache
def stock_control() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...], MfmSourcePackage]:
    raw = (Path(__file__).parents[1] / "data" / "weapon-grant-stock-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "3b2d88b65dbd00126d0b54ad69592f283d48c69f177892f0bf5140c6a708bec8"
    )
    data = json.loads(raw)
    return (
        ArmyCatalog.from_payload(data["stock_catalog"]),
        tuple(ModelGeometryCatalogRecord.from_payload(g) for g in data["geometries"]),
        MfmSourcePackage.from_payload(data["mfm"]),
    )


def army(det: str, player: str, army_id: str, unit: str) -> ArmyMusterRequest:
    catalog, _, pkg = stock_control()
    d = next(d for d in catalog.detachments if d.detachment_id == det)
    units: list[PlayerArmyListUnit] = []
    for i, (sheet, cost) in enumerate(STOCK[det]):
        selection = UnitMusterSelection(
            "warlord" if i else unit,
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
        sum(cost for _, cost in STOCK[det]),
        tuple(units),
        PlayerArmyListProvenance("weapon-grants", "40k.app", "1008", pkg.source_package_id),
        warlord_selection=WarlordSelection(
            leader.model_profile_selections[0].model_profile_id,
            1,
            leader.unit_selection_id,
            "core:muster-warlord-selection",
        ),
    )
    return army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        points_source_package=pkg,
        army_id=army_id,
        player_id=player,
    )


def session(
    det: str, phase: BattlePhase, *, cp: int = 1, turn_player_id: str = A
) -> LocalGameSession:
    catalog, geo, _ = stock_control()
    disp = next(d for d in catalog.detachments if d.detachment_id == det).force_disposition_ids[0]
    armies = (
        army(det, A, "army-alpha", "target"),
        army("tactical-brethren", B, "army-beta", "enemy"),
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
    config = GameConfig(
        private_rng_seed=fixture_private_rng_seed(6 if phase is BattlePhase.CHARGE else det),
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
    sheet = catalog.datasheet_by_id(STOCK[det][0][0])
    b = sheet.model_profiles[0].base_size
    diameter = b.diameter_mm if b.diameter_mm is not None else b.length_mm
    assert diameter is not None
    count = sum(row.min_models for row in sheet.composition)
    gap = {
        BattlePhase.FIGHT: 0.4,
        BattlePhase.CHARGE: 5.9,
        BattlePhase.SHOOTING: 4.0,
        BattlePhase.MOVEMENT: 5.0,
    }[phase]
    positions = {
        "target": tuple(Pose.at(10 - (diameter / 25.4 + 0.08) * i, 2.4) for i in range(count)),
        "enemy": (Pose.at(10 + (diameter + 40) / 50.8 + gap, 2.4),),
    }
    if len(STOCK[det]) == 2:
        positions["warlord"] = (Pose.at(39, 3),)
    life, _ = fight_lifecycle(
        game_id=det,
        alpha_unit_ids=tuple(k for k in positions if k != "enemy"),
        enemy_unit_ids=("enemy",),
        origins={k: v[0] for k, v in positions.items()},
        poses_by_unit_key=positions,
        config=config,
        battle_phase=phase,
        turn_player_id=turn_player_id,
        record_deployment=True,
    )
    assert life.state is not None
    if cp:
        grant_cp(life.state, player_id=A, amount=cp)
    return LocalGameSession(life)
