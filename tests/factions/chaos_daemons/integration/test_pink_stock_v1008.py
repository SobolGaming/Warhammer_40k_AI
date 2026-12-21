"""Strict December Pink Horrors stock admission and reserve choice."""

from dataclasses import replace
from math import isclose

import pytest

from tests.factions.chaos_daemons.december_game import december_config, exact_restore
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)

SHEET = "000002584"
PROFILE = "000002584:pink-horror"
FLAMES = "000002584:coruscating-pink-flames"
CLAWS = "000002584:pink-claws"


def test_reviewed_pink_stock() -> None:
    audit = sources.source_audit("december-v1008-daemons-pink-horrors-2026-12-16")
    (page,) = audit.observations
    assert page.capture_sha256 == "00ff646e79b2170d43c73d04b57c27ab4b84ec4b28e4bfa7e570b52ebf156ebe"
    config = december_config()
    catalog = config.army_catalog
    assert catalog is not None
    assert config.model_geometries is not None
    sheet = catalog.datasheet_by_id(SHEET)
    assert sheet.source_ids == ("40k-app:v1008:chaos-daemons:pink-horrors",)
    assert DatasheetDefinition.from_payload(sheet.to_payload()) == sheet
    (entry,) = sheet.composition
    assert (entry.model_profile_id, entry.min_models, entry.max_models) == (PROFILE, 10, 10)
    assert [o.default_wargear_ids for o in sheet.wargear_options] == [(FLAMES,), (CLAWS,)]
    assert [o.option_id for o in sheet.wargear_options] == [
        PROFILE + ":default:coruscating-pink-flames",
        PROFILE + ":default:pink-claws",
    ]
    gear = {w.wargear_id: w for w in catalog.wargear}
    for item in (FLAMES, CLAWS):
        (weapon,) = gear[item].weapon_profiles
        assert weapon.profile_id == item + ":standard"
    (shape,) = (g for g in config.model_geometries if g.model_profile_id == PROFILE)
    assert shape.model_geometry_id == PROFILE + ":geometry"
    assert ModelGeometryCatalogRecord.from_payload(shape.to_payload()) == shape
    (base,) = shape.footprint.parts
    expected_radius = 16 / 25.4
    expected_height = 38 / 25.4
    assert base.radius_x_inches == base.radius_y_inches
    assert isclose(base.radius_y_inches, expected_radius, rel_tol=0, abs_tol=expected_radius * 1e-6)
    assert isclose(
        shape.height.height_inches, expected_height, rel_tol=0, abs_tol=expected_height * 1e-6
    )
    assert shape.evidence[1].reviewer_status.value == "provisional_estimate"


def _pink_config(points: int) -> GameConfig:
    config = december_config()
    assert config.army_catalog is not None
    original = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    (leader,) = (u for u in original.units if u.selection.unit_selection_id == "belakor")
    pink = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id="pink",
            datasheet_id=SHEET,
            model_profile_selections=(ModelProfileSelection(PROFILE, 10),),
        ),
        declared_points=points,
    )
    army = replace(
        original, units=(leader, pink), declared_total_points=leader.declared_points + points
    )
    request = army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=army, army_id="mash", player_id="player-a"
    )
    return replace(config, army_muster_requests=(request, config.army_muster_requests[1]))


def test_pink_stock_rejects_wrong_price() -> None:
    with pytest.raises(PlayerArmyListError, match="declared unit points"):
        _pink_config(149)


def test_pink_stock_strict_reserves_restore_and_replay() -> None:
    session = LocalGameSession()
    session.start(_pink_config(150))
    for index in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"mission-{index}")
    pending = begin(session)
    assert pending.actor_id == "player-a"
    assert pending.decision_type == "select_reserve_declaration"
    option = "declare_deep_strike:mash:pink"
    assert option in {o.option_id for o in pending.options}
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert begin(restored) == pending
    choose(restored, option, result_id="pink-reserves")
    state = restored.lifecycle.state
    assert state is not None
    assert set(state.unarrived_reserve_model_ids()) == {
        f"mash:pink:{PROFILE}:{index:03d}" for index in range(1, 11)
    }
    exact_restore(restored.lifecycle)
    artifact = restored.replay_artifact(artifact_id="pink-stock")
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly
