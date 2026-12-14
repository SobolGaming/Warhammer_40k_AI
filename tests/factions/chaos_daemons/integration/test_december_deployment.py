from dataclasses import replace

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.support.faction_batch01 import events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import CharacteristicValue
from warhammer40k_core.core.ruleset_descriptor import (
    FightOrderingBandKind,
    FightTypeKind,
    RulesetDescriptor,
)
from warhammer40k_core.core.visibility import TerrainVisibilityContext
from warhammer40k_core.engine.advance_eligibility_hooks import AdvanceEligibilityContext
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.shadow_legion import (  # noqa: E501
    penumbral_puppetry_v1008 as puppetry,
)
from warhammer40k_core.engine.fight_unit_selected_hooks import FightUnitSelectedContext
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierContext,
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.engine.shooting_unit_selected_hooks import ShootingUnitSelectedContext
from warhammer40k_core.engine.stratagem_catalog import (
    eleventh_edition_core_stratagem_catalog_records,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierContext
from warhammer40k_core.engine.stratagems import StratagemEligibilityContext, StratagemTargetBinding
from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionContext
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Point3, Pose
from warhammer40k_core.geometry.terrain import ObstacleVolume
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_exalted_2026_11 as stock,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LAYOUT = "take-and-hold-vs-purge-the-foe-layout-1"


def _config() -> GameConfig:
    mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
    cavalry = current_tournament_muster(
        "cavalcade-shadow-bloodthirster", army_id="cav", player_id="player-b"
    )
    assert set(cavalry.model_geometries) <= set(mash.model_geometries)
    assert all(d in mash.catalog.datasheets for d in cavalry.catalog.datasheets)
    # A session requires both requests to use the same catalog. Monster Mash is the superset.
    request = army_muster_request_from_player_army_list(
        catalog=mash.catalog,
        army_list=player_army_list_from_json_bytes(
            prices.roster_bytes("cavalcade-shadow-bloodthirster")
        ),
        army_id="cav",
        player_id="player-b",
    )
    return GameConfig(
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


# Coordinates in inches on the registered December layout. The attached leader
# and its six Bloodcrushers share one placement request.
_FORMATIONS = {
    "cav:bloodcrushers-1": (2.1, 1.3, 4, 3.75, 2.3),
    "cav:skullmaster": (2.1, 1.3, 4, 3.75, 2.3),
    "cav:bloodcrushers-2": (17.2, 1.3, 3, 3.75, 2.3),
    "cav:bloodcrushers-3": (28.5, 1.3, 3, 3.75, 2.3),
    "cav:belakor": (40.8, 2.4, 1, 0, 0),
    "cav:bloodthirster": (4, 6.8, 1, 0, 0),
    "cav:lord-of-change-1": (10, 6.9, 1, 0, 0),
    "cav:plaguebearers": (17.4, 5.7, 5, 1.5, 1.5),
    "cav:seekers": (33, 6.3, 3, 2.55, 1.6),
    "mash:belakor": (2.7, 57, 1, 0, 0),
    "mash:kairos-fateweaver": (8, 57, 1, 0, 0),
    "mash:rotigus": (13.4, 57, 1, 0, 0),
    "mash:shalaxi-helbane": (19, 57, 1, 0, 0),
    "mash:skarbrand": (24.5, 57, 1, 0, 0),
    "mash:bloodletters": (28, 56, 5, 1.5, 1.5),
    "mash:daemonettes": (36, 56, 5, 1.4, 1.4),
    "mash:plaguebearers": (28, 52.8, 5, 1.5, 1.5),
    "mash:nurglings": (36, 53, 3, 1.8, 1.8),
    "mash:flamers": (2, 51, 3, 1.6, 1.6),
}


def _pose(index: int, player: str, model: str) -> Pose:
    x, y, cols, dx, dy = _FORMATIONS[":".join(model.split(":")[:2])]
    return Pose.at(x + dx * (index % cols), y + dy * (index // cols))


def _deploy(config: GameConfig) -> LocalGameSession:
    session = LocalGameSession()
    session.start(config)
    offered = False

    def pose(index: int, player: str, model: str) -> Pose:
        if config.game_id == "december-exalted" and model.startswith(
            ("mash:exalted-flamer:", "mash:flamers:")
        ):
            return Pose.at(28 + 2.3 * (index % 2), 56 + 2.3 * (index // 2))
        return _pose(index, player, model)

    status = session.advance_until_decision_or_terminal()
    state = session.lifecycle.state
    assert state is not None
    for i in range(50):
        if state.battle_round == 1:
            break
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        family = request.decision_type
        if family == "select_reserve_declaration" and request.actor_id == "player-a":
            offered = True
            assert "declare_deep_strike:mash:daemonettes" in {
                option.option_id for option in request.options
            }
        result_id = f"daemons:{i}"
        if family == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=pose
            )
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=result_id, payload=payload
            )
        else:
            option = (
                request.options[0].option_id
                if family == "select_deployment_unit"
                else {
                    "select_secondary_missions": "fixed:assassination:bring_it_down",
                    "select_reserve_declaration": "complete_reserve_declarations",
                    "select_prebattle_action": "complete_prebattle_actions",
                }[family]
            )
            status = session.submit_option(
                request_id=request.request_id, result_id=result_id, option_id=option
            )
    assert state.battle_round == 1
    assert offered
    return session


def test_december_daemons_deployment_and_replay() -> None:
    session = _deploy(_config())
    state = session.lifecycle.state
    assert state is not None
    battlefield = state.battlefield_state
    assert battlefield is not None
    assert {
        army.army_id: sum(len(u.model_placements) for u in army.unit_placements)
        for army in battlefield.placed_armies
    } == {"mash": 41, "cav": 37}
    assert {
        m.model_instance_id
        for a in battlefield.placed_armies
        for u in a.unit_placements
        for m in u.model_placements
    } == {
        m.model_instance_id for a in state.army_definitions for u in a.units for m in u.own_models
    }
    assert len(state.army_definitions[1].attached_units) == 1
    _check_sight(session)
    _check_first_prince(session)
    stored = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(stored).to_persistence_payload() == stored
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="december-daemons")
    ).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count()


def _exalted_config() -> GameConfig:
    """December MFM fixture with the retained, separately pinned v995 stock component.

    The app v1008 unit page and pack pp. 58-59 agree with the retained card.
    Replace the Bloodletters only in this fixture. Keep both original exports intact.
    """
    config = _config()
    assert config.model_geometries is not None
    retained = stock.catalog_package()
    sheet = retained.army_catalog.datasheet_by_id(stock.EXALTED_FLAMER_ID)
    (profile,) = sheet.model_profiles
    (geometry,) = (
        g for g in retained.model_geometries if g.model_profile_id == profile.model_profile_id
    )
    base = config.army_catalog
    catalog = replace(
        base,
        catalog_id=f"{base.catalog_id}:test-exalted-v995",
        datasheets=(*base.datasheets, sheet),
        wargear=(
            *base.wargear,
            *(
                w
                for w in retained.army_catalog.wargear
                if w.wargear_id.startswith(f"{sheet.datasheet_id}:")
            ),
        ),
        detachments=tuple(
            replace(det, unit_datasheet_ids=(*det.unit_datasheet_ids, sheet.datasheet_id))
            if det.detachment_id == "daemonic-incursion"
            else det
            for det in base.detachments
        ),
        source_ids=tuple(sorted({*base.source_ids, *sheet.source_ids})),
    )
    export = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    leader = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id="exalted-flamer",
            datasheet_id=sheet.datasheet_id,
            model_profile_selections=(ModelProfileSelection(profile.model_profile_id, 1),),
        ),
        declared_points=65,
    )
    fixture = replace(
        export,
        army_list_id="december-exalted-fixture",
        name="Exalted Flamer deployment fixture",
        provenance=replace(export.provenance, source_format="focused-test-fixture"),
        declared_total_points=1955,
        units=tuple(
            leader if u.selection.unit_selection_id == "bloodletters" else u for u in export.units
        ),
        attachment_declarations=(AttachmentDeclaration("exalted-flamer", "flamers"),),
    )
    own = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=fixture, army_id="mash", player_id="player-a"
    )
    other = replace(config.army_muster_requests[1], catalog_id=catalog.catalog_id)
    return replace(
        config,
        game_id="december-exalted",
        army_catalog=catalog,
        army_muster_requests=(own, other),
        model_geometries=(*config.model_geometries, geometry),
    )


def test_december_exalted_formation() -> None:
    session = _deploy(_exalted_config())
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    army = state.army_definitions[0]
    assert army.roster_legality_report.is_legal
    assert sum(row.points for row in army.unit_points) == 1955
    assert army.warlord_selection is not None
    assert army.warlord_selection.unit_selection_id == "belakor"
    (formation,) = army.attached_units
    assert formation.leader_unit_instance_ids == ("mash:exalted-flamer",)
    assert formation.bodyguard_unit_instance_id == "mash:flamers"
    (model,) = army.unit_by_id("mash:exalted-flamer").own_models
    assert set(model.wargear_ids) == {"000001126:fire-of-tzeentch", "000001126:flamer-mouths"}
    assert (
        sum(
            len(state.battlefield_state.unit_placement_by_id(uid).model_placements)
            for uid in formation.component_unit_instance_ids
        )
        == 4
    )
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="december-exalted"))
        .run()
        .reproduced_exactly
    )


def _check_sight(session: LocalGameSession) -> None:
    state = session.lifecycle.state
    assert state is not None
    units = {u.unit_instance_id: u for a in state.army_definitions for u in a.units}
    squad = units["mash:daemonettes"]
    leader = units["cav:skullmaster"]
    target_model = squad.own_models[0]
    (shooter,) = leader.own_models
    target = geometry_model_at_pose(model=target_model, pose=Pose.at(20, 10))
    observer = geometry_model_at_pose(model=shooter, pose=Pose.at(10, 10))
    for height, visible in ((1.8, True), (2.8, False)):
        wall = ObstacleVolume(
            terrain_id="wall", bottom_center=Point3(15, 10, 0), width=0.2, depth=15, height=height
        )
        context = TerrainVisibilityContext.from_ruleset_descriptor(
            ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
            los_cache_key="daemons-height",
            observer_model=observer,
            target_models=(target,),
            target_model_keywords=((target.model_id, target_model.keywords),),
            terrain_volumes=(wall,),
            observer_keywords=shooter.keywords,
        )
        assert context.has_line_of_sight(use_result_cache=False) is visible


def _check_first_prince(session: LocalGameSession) -> None:
    lifecycle = session.lifecycle
    state = lifecycle.state
    assert state is not None
    assert not lifecycle.config.ruleset_descriptor.rules_overlay_ids
    effects = [
        row["persisting_effects"]
        for row in events(session, "generic_detachment_rule_effects_applied")
        if row["coverage_descriptor_id"] == puppetry.COVERAGE_ID
    ]
    assert len(effects) == 1
    assert isinstance(effects[0], list)
    assert len(effects[0]) == 6

    bundle = lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    mods = bundle.runtime_modifier_registry
    units = {u.unit_instance_id: u for a in state.army_definitions for u in a.units}
    profiles = {
        profile.profile_id: profile
        for wargear in lifecycle.config.army_catalog.wargear
        for profile in wargear.weapon_profiles
    }
    attacker = "mash:kairos-fateweaver"
    model = units[attacker].own_models[0].model_instance_id
    lord = "cav:lord-of-change-1"
    ranged = profiles["000001117:infernal-gateway:witchfire"]
    melee = profiles["000001117:staff-of-tomorrow:standard"]
    hit = HitRollModifierContext(state, attacker, model, lord, ranged, BattlePhase.SHOOTING)
    assert mods.hit_roll_modifier(hit) == 0
    assert (
        mods.hit_roll_modifier(replace(hit, weapon_profile=melee, source_phase=BattlePhase.FIGHT))
        == -1
    )
    assert mods.hit_roll_modifier(replace(hit, target_unit_instance_id="cav:plaguebearers")) == 0

    wound = WoundRollModifierContext(
        state, BattlePhase.SHOOTING, attacker, model, "cav:plaguebearers", ranged, 6, 5
    )
    assert mods.wound_roll_modifier(wound) == -1
    assert mods.wound_roll_modifier(replace(wound, strength=5)) == 0
    assert mods.wound_roll_modifier(replace(wound, target_unit_instance_id=lord)) == 0

    snap = ShootingTargetRestrictionContext(
        state, "player-a", state.battle_round, attacker, "cav:seekers", model, ShootingType.SNAP
    )
    restrictions = bundle.shooting_target_restriction_hook_registry.restrictions_for
    assert restrictions(snap)
    assert not restrictions(replace(snap, shooting_type=ShootingType.NORMAL))
    assert not restrictions(replace(snap, target_unit_instance_id=lord))

    advance = AdvanceEligibilityContext(
        state, "player-b", state.battle_round, "cav:bloodthirster", "advance", "advance-result"
    )
    grants = bundle.advance_eligibility_hook_registry.grants_for
    assert any(g.can_shoot and g.can_declare_charge for g in grants(advance))
    assert not grants(replace(advance, unit_instance_id=lord))

    bolt = profiles["000001120:bolt-of-change:witchfire"]
    staff = profiles["000001120:staff-of-tzeentch:standard"]
    attack = WeaponProfileModifierContext(
        state,
        BattlePhase.SHOOTING,
        lord,
        units[lord].own_models[0].model_instance_id,
        attacker,
        bolt,
    )
    boosted = mods.modified_weapon_profile(attack)
    assert isinstance(boosted.strength, CharacteristicValue)
    assert isinstance(bolt.strength, CharacteristicValue)
    assert boosted.strength.final == bolt.strength.final + 1
    assert mods.modified_weapon_profile(replace(attack, weapon_profile=boosted)) == boosted
    assert (
        mods.modified_weapon_profile(
            replace(attack, weapon_profile=staff, source_phase=BattlePhase.FIGHT)
        ).strength
        == staff.strength
    )

    # Probe both windows on isolated copies of the actual deployment. Do not
    # mutate the recorded session or bypass the phase checks on the contexts.
    shooting_state = GameState.from_payload(state.to_payload())
    shooting_state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    shooting_state.active_player_id = "player-b"
    fight_state = GameState.from_payload(state.to_payload())
    fight_state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    shooting = ShootingUnitSelectedContext(
        shooting_state, "player-b", state.battle_round, "cav:belakor", "shoot", "selected"
    )
    fight = FightUnitSelectedContext(
        fight_state,
        "player-b",
        state.battle_round,
        "cav:belakor",
        FightTypeKind.NORMAL.value,
        FightOrderingBandKind.REMAINING_COMBATS.value,
        "fight",
        "selected",
    )
    shoot_grants = bundle.shooting_unit_selected_grant_hook_registry.grants_for
    fight_grants = bundle.fight_unit_selected_grant_hook_registry.grants_for
    for choices in (shoot_grants(shooting), fight_grants(fight)):
        assert {g.label for g in choices} == {
            "Dark Pacts: Lethal Hits",
            "Dark Pacts: Sustained Hits 1",
        }
        assert all(g.preparation is not None and g.preparation.auto_pass for g in choices)
    for player, unit in (("player-b", lord), ("player-a", "mash:belakor")):
        for choices in (
            shoot_grants(replace(shooting, player_id=player, unit_instance_id=unit)),
            fight_grants(replace(fight, player_id=player, unit_instance_id=unit)),
        ):
            assert not any(g.label.startswith("Dark Pacts:") for g in choices)

    kairos = units[attacker]
    assert "WARLORD" in units["mash:belakor"].own_models[0].keyword_assignment.keywords
    assert "WARLORD" not in kairos.own_models[0].keyword_assignment.keywords
    assert not any(
        a.ability_id == "000001117:one-head-looks-forward" for a in kairos.datasheet_abilities
    )
    core = next(
        r.definition
        for r in eleventh_edition_core_stratagem_catalog_records()
        if r.definition.stratagem_id == "epic-challenge"
    )
    context = StratagemCostModifierContext(
        state,
        core,
        StratagemEligibilityContext(
            state.game_id,
            "player-a",
            state.battle_round,
            BattlePhase.FIGHT,
            state.active_player_id,
            core.timing.trigger_kind,
        ),
        StratagemTargetBinding(core.target_spec.target_kind, "player-a", attacker),
        None,
        1,
    )
    costs = bundle.stratagem_cost_modifier_registry
    assert costs.modified_command_point_cost(context) == 0
    assert (
        costs.modified_command_point_cost(
            replace(
                context,
                target_binding=StratagemTargetBinding(
                    core.target_spec.target_kind, "player-a", "mash:belakor"
                ),
            )
        )
        == 1
    )
    assert (
        costs.modified_command_point_cost(
            replace(context, definition=replace(core, source_id="fixture:noncore"))
        )
        == 1
    )
