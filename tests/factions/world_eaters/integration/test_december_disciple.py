"""Disciple grants one Lord Deep Strike on an open Reconnaissance board."""

from dataclasses import replace

from tests.factions.world_eaters.cult_of_blood_battle_smoke import SETUP, assert_exact_replay
from tests.psychic_modifier_helpers import pending_request
from tests.support.faction_batch01 import events

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

CARD = "v1008:sha256:b0b5e9cd004ed9168f6e8a6784db93d21f744ffe0ae4df0a6eb4d7213870e254"
PAYMENT = (
    "gw-11e-mfm-2026-12:faction:world-eaters:detachment:khorne-daemonkin:"
    "enhancement:disciple-of-khorne"
)
PLAYERS = ("player-a", "player-b")


def _paid(catalog: ArmyCatalog, player: str, body: str) -> ArmyMusterRequest:
    units = tuple(
        UnitMusterSelection(
            key,
            sheet,
            tuple(
                ModelProfileSelection(c.model_profile_id, c.min_models)
                for c in catalog.datasheet_by_id(sheet).composition
            ),
        )
        for key, sheet in (("warlord", "000002621"), ("lord", "000002625"), ("body", body))
    )
    request = ArmyMusterRequest(
        army_id=player,
        player_id=player,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection(
            "world-eaters", ("khorne-daemonkin",), ("disciple-of-khorne",)
        ),
        force_disposition_id="reconnaissance",
        unit_selections=units,
        attachment_declarations=(AttachmentDeclaration("lord", "body"),),
        warlord_selection=WarlordSelection(
            units[0].model_profile_selections[0].model_profile_id, 1, "warlord", "fixture:warlord"
        ),
        battle_size=BattleSize.STRIKE_FORCE,
        enhancement_assignments=(
            EnhancementAssignment(
                units[1].model_profile_selections[0].model_profile_id,
                1,
                "disciple-of-khorne",
                "lord",
                PAYMENT,
            ),
        ),
        roster_legality_required=True,
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=request)
    assert cost.total_points == (565 if body == "000004107" else 595)
    (payment,) = cost.roster_enhancement_point_values()
    assert payment.points == 15
    assert payment.source_id == PAYMENT
    return replace(
        request,
        unit_points=cost.roster_unit_point_values(),
        enhancement_point_values=(payment,),
        points_source_package_id=prices.source_package().source_package_id,
    )


def test_paid_disciple_deep_strike_requires_eligible_bodyguard() -> None:
    catalog, geometry = prices.roster_catalog("berzerkers", detachment_id="khorne-daemonkin")
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id=PLAYERS[0],
        defender_player_id=PLAYERS[1],
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="reconnaissance",
    )
    game = LocalGameSession()
    game.start(
        GameConfig(
            game_id="disciple-open",
            private_rng_seed="b4" * 32,
            ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                descriptor_version="world-eaters-v1008"
            ),
            army_catalog=catalog,
            model_geometries=geometry,
            army_muster_requests=(
                _paid(catalog, PLAYERS[0], "000004107"),
                _paid(catalog, PLAYERS[1], "000002630"),
            ),
            player_ids=PLAYERS,
            turn_order=PLAYERS,
            fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
            mission_setup=replace(
                mission,
                battlefield_layout_id=None,
                terrain_layout_id="disciple-open",
                deployment_map_id="disciple-open",
                terrain_features=(),
                terrain_areas=(),
                objective_terrain_areas=(),
            ),
        )
    )
    seen: set[str] = set()
    for _ in range(8):
        q = pending_request(game)
        choice = SETUP[q.decision_type]
        player = q.actor_id
        if q.decision_type == "select_reserve_declaration" and player not in seen:
            assert player is not None
            seen.add(player)
            (installation,) = events(game, "enhancement_effects_applied")
            grants = installation["effects"]
            assert isinstance(grants, list)
            assert len(grants) == 2
            state = game.lifecycle.state
            assert state is not None
            army = state.army_definition_for_player(player)
            assert army is not None
            assert army.roster_legality_report.is_legal
            lord = army.source_unit_by_id(player + ":lord")
            (bearer,) = lord.own_models
            assert bearer.faction_keywords == ("BLOOD LEGIONS",)
            assert unit_has_deep_strike(lord)
            (grant,) = (g for g in grants if isinstance(g, dict) and g["player_id"] == player)
            assert grant["source_id"] == CARD
            assert grant["target_unit_instance_id"] == lord.unit_instance_id
            assert grant["keyword"] == "DEEP STRIKE"
            assert not grant.get("for_current_rules_unit", False)
            assert grant["replay_payload"] == {
                "bearer_model_id": bearer.model_instance_id,
                "payment_id": PAYMENT,
            }
            crushers = player == PLAYERS[0]
            assert unit_has_deep_strike(army.source_unit_by_id(player + ":body")) == crushers
            (link,) = army.attached_units
            option = "declare_deep_strike:" + link.attached_unit_instance_id
            offered = {o.option_id for o in q.options}
            assert (option in offered) == crushers
            assert not offered.intersection(
                {"declare_deep_strike:" + player + ":" + part for part in ("lord", "body")}
            )
            if crushers:
                choice = option
        status = game.submit_option(
            request_id=q.request_id, option_id=choice, result_id=q.request_id + ":disciple"
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID
        if seen == set(PLAYERS):
            break
    assert seen == set(PLAYERS)
    (declaration,) = events(game, "reserve_unit_declared")
    assert declaration["unit_instance_id"] == "attached-unit:player-a:body"
    assert declaration["component_unit_instance_ids"] == ["player-a:body", "player-a:lord"]
    assert_exact_replay(game)
    saved = game.to_persistence_payload()
    assert isinstance(saved, dict)
    print(catalog.catalog_id, saved["event_log_hash"])

    from tests.support.deep_strike_receipts import assert_deep_strike_receipt

    assert_deep_strike_receipt(game, "attached-unit:player-a:body")
