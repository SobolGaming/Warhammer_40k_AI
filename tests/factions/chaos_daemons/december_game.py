"""Ordinary December configuration and lifecycle checks."""

from __future__ import annotations

from warhammer40k_core.core.ruleset_descriptor import (
    RulesetDescriptor,
)
from warhammer40k_core.engine.event_log import EventRecord
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LAYOUT = "take-and-hold-vs-purge-the-foe-layout-1"


def december_config() -> GameConfig:
    config, _ = december_config_with_cavalry()
    return config


def december_config_with_cavalry() -> tuple[GameConfig, PlayerArmyList]:
    mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
    cavalry = current_tournament_muster(
        "cavalcade-shadow-bloodthirster", army_id="cav", player_id="player-b"
    )
    assert set(cavalry.model_geometries) <= set(mash.model_geometries)
    mash_by_id = {sheet.datasheet_id: sheet for sheet in mash.catalog.datasheets}
    assert all(
        sheet.datasheet_id in mash_by_id and mash_by_id[sheet.datasheet_id] == sheet
        for sheet in cavalry.catalog.datasheets
    )
    # A session requires both requests to use the same catalog. Monster Mash is the superset.
    roster = player_army_list_from_json_bytes(prices.roster_bytes("cavalcade-shadow-bloodthirster"))
    request = army_muster_request_from_player_army_list(
        catalog=mash.catalog,
        army_list=roster,
        army_id="cav",
        player_id="player-b",
    )
    config = GameConfig(
        game_id="daemons-december",
        private_rng_seed="a1" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        army_catalog=mash.catalog,
        army_muster_requests=(mash.request, request),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=mash.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=mash.mission_pack,
            mission_pool_entry_id=f"mission-{LAYOUT}",
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id=mash.request.force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=cavalry.request.force_disposition_id,
        ),
    )
    return config, roster


def events(life: GameLifecycle, kind: str) -> tuple[EventRecord, ...]:
    return tuple(e for e in life.decision_controller.event_log.records if e.event_type == kind)


def exact_restore(life: GameLifecycle) -> GameLifecycle:
    checkpoint = life.to_payload()
    restored = GameLifecycle.from_payload(checkpoint)
    assert restored.to_payload() == checkpoint
    return restored
