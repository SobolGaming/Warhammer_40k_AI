"""Current Tournament Companion inputs for a new game, independent of archived fixtures."""

from dataclasses import dataclass

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.missions import MissionPackDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12


@dataclass(frozen=True, slots=True)
class TournamentMuster:
    """A priced request. Deployment still needs authoritative model geometry."""

    mission_pack: MissionPackDefinition
    catalog: ArmyCatalog
    model_geometries: tuple[ModelGeometryCatalogRecord, ...]
    request: ArmyMusterRequest


def current_tournament_muster(name: str, *, army_id: str, player_id: str) -> TournamentMuster:
    roster = player_army_list_from_json_bytes(mfm_2026_12.roster_bytes(name))
    catalog, geometries = mfm_2026_12.roster_catalog(name)
    request = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        army_id=army_id,
        player_id=player_id,
    )
    return TournamentMuster(current_tournament_mission_pack(), catalog, geometries, request)
