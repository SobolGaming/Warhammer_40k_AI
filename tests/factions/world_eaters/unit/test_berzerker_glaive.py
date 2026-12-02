"""Roster and native attack evidence for the Berzerker Warband Glaive."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import cast

import pytest
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture
from tests.support.section04_fixtures import (
    declare_shooting,
    finish_attacks,
    shooting_request,
    weapon_rows,
)
from tools.generate_berzerkers_development_catalog import (
    INTAKE_ID,
    INTAKE_VERSION,
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import (
    WeaponKeyword,
    WeaponProfile,
    WeaponProfilePayload,
)
from warhammer40k_core.engine.army_mustering import (
    EnhancementAssignment,
    WarlordSelection,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import catalog_with_mfm_points
from warhammer40k_core.engine.attack_completion_authority import ATTACK_COMPLETION_STATE_EVENT
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldTransitionBatch,
    ModelPlacement,
    ModelPlacementRecord,
    UnitPlacement,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_berzerker_warband_enhancements_v995 as source,
)
from warhammer40k_core.rules.wahapedia_bridge import build_wahapedia_canonical_bridge_artifacts
from warhammer40k_core.rules.wahapedia_bridge_defaults import ModelHeightOverride

LORD = "lord-on-juggernaut"
LORD_DATASHEET = "000002625"
LORD_PROFILE = f"{LORD_DATASHEET}:{LORD}"
BODYGUARD = "khorne-berzerkers-2"
FORMATION = f"attached-unit:glaive-a:{BODYGUARD}"
TARGET = "glaive-b:forgefiend-1"


@pytest.fixture(scope="module")
def roster() -> PlayerArmyList:
    original = load_player_army_list(ROSTER_PATH)
    (lord_price,) = (
        row.cost_brackets[0].rows[0].points
        for row in mfm_2026_10.faction_record(original.faction_id).units
        if row.unit_id == LORD
    )
    lord = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id=LORD,
            datasheet_id=LORD_DATASHEET,
            model_profile_selections=(ModelProfileSelection(LORD_PROFILE, 1),),
        ),
        declared_points=lord_price,
    )
    units = (
        lord,
        *(
            row
            for row in original.units
            if row.selection.unit_selection_id in {BODYGUARD, "forgefiend-1"}
        ),
    )
    (attachment,) = (
        row
        for row in original.attachment_declarations
        if row.bodyguard_unit_selection_id == BODYGUARD
    )
    return replace(
        original,
        army_list_id="berzerker-glaive-test",
        name="Berzerker Glaive test",
        detachment_selection=replace(
            original.detachment_selection,
            detachment_ids=(source.BERZERKER_WARBAND_ID,),
        ),
        units=units,
        declared_total_points=sum(row.declared_points for row in units),
        attachment_declarations=(replace(attachment, source_unit_selection_id=LORD),),
        dedicated_transport_manifests=(),
        warlord_selection=WarlordSelection(
            model_profile_id=LORD_PROFILE,
            model_index=1,
            unit_selection_id=LORD,
            source_id="glaive-test:warlord",
        ),
    )


@pytest.fixture(scope="module")
def package(roster: PlayerArmyList) -> CanonicalCatalogPackage:
    original = load_player_army_list(ROSTER_PATH)
    base = build_catalog_package(original, retained_source_rows(original))
    lord = roster.units[0]
    rows = retained_source_rows(
        replace(
            roster,
            units=(lord,),
            declared_total_points=lord.declared_points,
            attachment_declarations=(),
        )
    )
    lord_package = build_canonical_catalog_report(
        package_id=INTAKE_ID,
        catalog_version=INTAKE_VERSION,
        source_artifacts=build_wahapedia_canonical_bridge_artifacts(
            source_artifacts=rows,
            bridge_package_id=INTAKE_ID,
            datasheet_ids=rows.datasheet_ids,
            height_overrides=(
                ModelHeightOverride(
                    datasheet_id=LORD_DATASHEET,
                    model_name="Lord On Juggernaut",
                    height=100,
                    height_units=GeometrySourceUnits.MILLIMETERS,
                    height_source_id="glaive-test:provisional-juggernaut-height",
                    height_document_reference=(
                        "tests/factions/world_eaters/unit/test_berzerker_glaive.py"
                    ),
                    reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
                    evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
                ),
            ),
        ),
    ).require_success()
    base_catalog = base.army_catalog
    catalog = catalog_with_mfm_points(
        catalog=replace(
            base_catalog,
            datasheets=(*base_catalog.datasheets, *lord_package.army_catalog.datasheets),
            wargear=(*base_catalog.wargear, *lord_package.army_catalog.wargear),
            detachments=tuple(
                replace(row, unit_datasheet_ids=(*row.unit_datasheet_ids, LORD_DATASHEET))
                if row.detachment_id == source.BERZERKER_WARBAND_ID
                else row
                for row in base_catalog.detachments
            ),
        ),
        faction_id=roster.faction_id,
        source_package=mfm_2026_10.source_package(),
    )
    return replace(
        base,
        army_catalog=catalog,
        model_geometries=(*base.model_geometries, *lord_package.model_geometries),
    )


def _equip_glaive(roster: PlayerArmyList) -> PlayerArmyList:
    (price_row,) = (
        enhancement
        for detachment in mfm_2026_10.faction_record(roster.faction_id).detachments
        if detachment.detachment_id == source.BERZERKER_WARBAND_ID
        for enhancement in detachment.enhancements
        if enhancement.enhancement_id == "berzerker-glaive"
    )
    assert price_row.points == 35
    return replace(
        roster,
        detachment_selection=replace(
            roster.detachment_selection, enhancement_ids=(source.BERZERKER_GLAIVE_ID,)
        ),
        units=(
            replace(roster.units[0], declared_points=roster.units[0].declared_points + 35),
            *roster.units[1:],
        ),
        declared_total_points=roster.declared_total_points + 35,
        enhancement_assignments=(
            EnhancementAssignment(
                enhancement_id=source.BERZERKER_GLAIVE_ID,
                target_unit_selection_id=LORD,
                model_profile_id=LORD_PROFILE,
                model_index=1,
                source_id=price_row.source_id,
            ),
        ),
    )


@pytest.fixture(scope="module")
def opening(package: CanonicalCatalogPackage, roster: PlayerArmyList) -> LocalGameSession:
    catalog = package.army_catalog
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=catalog,
            army_list=selected,
            points_source_package=mfm_2026_10.source_package(),
            army_id=f"glaive-{suffix}",
            player_id=f"player-{suffix}",
        )
        for suffix, selected in (("a", _equip_glaive(roster)), ("b", roster))
    )
    for request in requests:
        validate_roster_legality(
            catalog=catalog, request=request, model_geometries=package.model_geometries
        ).assert_legal()
    layout_id = "purge-the-foe-vs-purge-the-foe-layout-1"
    session = LocalGameSession()
    session.start(
        GameConfig(
            game_id="berzerker-glaive-attack",
            private_rng_seed="a1" * 32,
            ruleset_descriptor=(
                RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                    descriptor_version="berzerker-glaive-test"
                )
            ),
            army_catalog=catalog,
            army_muster_requests=requests,
            player_ids=("player-a", "player-b"),
            turn_order=("player-a", "player-b"),
            fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
            model_geometries=package.model_geometries,
            mission_setup=MissionSetup.from_mission_pack(
                mission_pack=warhammer_event_companion_2026_07_mission_pack(),
                mission_pool_entry_id=f"mission-{layout_id}",
                terrain_layout_id=layout_id,
                attacker_player_id="player-a",
                attacker_force_disposition_id=roster.force_disposition_id,
                defender_player_id="player-b",
                defender_force_disposition_id=roster.force_disposition_id,
            ),
        )
    )
    pending_request(session)
    return session


def _checkpoint(opening: LocalGameSession, phase: BattlePhase) -> GameLifecyclePayload:
    lifecycle = opening.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    assert state.mission_setup is not None
    assert state.battlefield_state is not None
    mission = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        battlefield_width_inches=120.0,
        terrain_areas=(),
        terrain_features=(),
        objective_terrain_areas=(),
        deployment_map_id="constructed:glaive-deployment",
        terrain_layout_id="constructed:glaive-terrain",
    )
    state.mission_setup = mission
    board = replace(state.battlefield_state, battlefield_width_inches=120.0, terrain_features=())
    lord_x = 30.0 if phase is BattlePhase.FIGHT else 24.0
    positions = {
        f"glaive-a:{LORD}": (lord_x, 26.5),
        f"glaive-a:{BODYGUARD}": (lord_x + 0.8, 29.0),
        "glaive-a:forgefiend-1": (10.0, 10.0),
        f"glaive-b:{LORD}": (85.0, 12.0),
        f"glaive-b:{BODYGUARD}": (85.8, 15.0),
        TARGET: (33.3, 27.8),
    }
    placements: list[ModelPlacementRecord] = []
    for army in state.army_definitions:
        for unit in army.units:
            x, y = positions[unit.unit_instance_id]
            models = tuple(
                ModelPlacement(
                    army.army_id,
                    army.player_id,
                    unit.unit_instance_id,
                    model.model_instance_id,
                    Pose.at(x - 1.6 * (index // 2), y + 1.6 * (index % 2)),
                )
                for index, model in enumerate(unit.own_models)
            )
            board = board.with_added_unit_placement(
                UnitPlacement(army.army_id, army.player_id, unit.unit_instance_id, models)
            )
            placements.extend(
                ModelPlacementRecord(
                    model_instance_id=model.model_instance_id,
                    placement_kind=BattlefieldPlacementKind.DEPLOYMENT,
                    pose=model.pose,
                    source_phase="setup",
                    source_step="deploy_armies",
                )
                for model in models
            )
    state.replace_battlefield_state(board)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-b" if phase is BattlePhase.FIGHT else "player-a"
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    decisions = DecisionController()
    transition = BattlefieldTransitionBatch(
        placements=tuple(sorted(placements, key=lambda model: model.model_instance_id))
    )
    decisions.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": board.battlefield_id,
            "placed_model_count": len(placements),
            "transition_batch": cast(JsonValue, transition.to_payload()),
        },
    )
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    initial = lifecycle.to_payload()
    config = initial["config"]
    assert config is not None
    config["mission_setup"] = mission.to_payload()
    initial["decisions"] = decisions.to_payload()
    return initial


def _completed_pools(session: LocalGameSession) -> list[dict[str, JsonValue]]:
    (commit,) = (
        event.payload
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == ATTACK_COMPLETION_STATE_EVENT
        and isinstance(event.payload, dict)
        and event.payload["attacking_unit_instance_id"] == FORMATION
    )
    return cast(list[dict[str, JsonValue]], commit["attack_pools"])


def _assert_replay(initial: GameLifecyclePayload, session: LocalGameSession, phase: str) -> None:
    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    artifact = ReplayArtifact.capture(
        artifact_id=f"berzerker-glaive-{phase}",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def test_glaive_fight_modifies_only_the_bearers_eligible_weapons(
    opening: LocalGameSession,
) -> None:
    initial = _checkpoint(opening, BattlePhase.FIGHT)
    session = LocalGameSession(GameLifecycle.from_payload(initial))
    for _ in range(64):
        if any(
            event.event_type == ATTACK_COMPLETION_STATE_EVENT
            and isinstance(event.payload, dict)
            and event.payload["attacking_unit_instance_id"] == FORMATION
            for event in session.lifecycle.decision_controller.event_log.records
        ):
            break
        submit_fixture_request(session, pending_request(session))
    else:
        pytest.fail("The Juggernaut formation did not complete its native Fight attack.")

    base_profiles = {
        profile.profile_id: profile
        for gear in session.lifecycle.config.army_catalog.wargear
        for profile in gear.weapon_profiles
    }
    kinds: set[tuple[bool, bool]] = set()
    glaive_profiles: set[str] = set()
    for pool in _completed_pools(session):
        profile = WeaponProfile.from_payload(cast(WeaponProfilePayload, pool["weapon_profile"]))
        base = base_profiles[profile.profile_id]
        assert base.attack_profile.fixed_attacks is not None
        assert base.damage_profile.fixed_damage is not None

        lord_weapon = str(pool["wargear_id"]).startswith(f"{LORD_DATASHEET}:")
        extra_attacks = WeaponKeyword.EXTRA_ATTACKS in base.keywords
        glaive = lord_weapon and not extra_attacks
        kinds.add((lord_weapon, extra_attacks))
        if glaive:
            glaive_profiles.add(profile.profile_id)
        assert pool["attacks"] == base.attack_profile.fixed_attacks + 1 + int(glaive)
        assert profile.damage_profile.fixed_damage == base.damage_profile.fixed_damage + int(glaive)
        assert (source.BERZERKER_GLAIVE_SOURCE_ID in profile.source_ids) is glaive
        assert pool["target_unit_instance_id"] == TARGET
    assert {(True, False), (True, True), (False, False)} <= kinds
    (glaive_profile,) = glaive_profiles
    glaive_damage: list[JsonValue] = []
    for event in session.lifecycle.decision_controller.event_log.records:
        if event.event_type != "attack_sequence_step" or not isinstance(event.payload, dict):
            continue
        if event.payload["step"] != "damage":
            continue
        damage_step = cast(dict[str, JsonValue], event.payload["payload"])
        damage = damage_step["damage_application"]
        if damage_step["weapon_profile_id"] == glaive_profile and isinstance(damage, dict):
            glaive_damage.append(damage["requested_damage"])
    assert glaive_damage
    assert set(glaive_damage) == {3}
    _assert_replay(initial, session, "fight")


def test_glaive_does_not_modify_the_bearers_plasma_pistol(opening: LocalGameSession) -> None:
    initial = _checkpoint(opening, BattlePhase.SHOOTING)
    session = LocalGameSession(GameLifecycle.from_payload(initial))
    pending_request(session)
    request = shooting_request(session, FORMATION)
    (weapon,) = (
        row
        for row in weapon_rows(request)
        if row["wargear_id"] == f"{LORD_DATASHEET}:plasma-pistol"
        and str(row["weapon_profile_id"]).endswith("standard")
    )
    declare_shooting(session, request, [weapon], [TARGET])
    finish_attacks(session)
    (pool,) = _completed_pools(session)
    profile = WeaponProfile.from_payload(cast(WeaponProfilePayload, pool["weapon_profile"]))
    assert pool["attacks"] == profile.attack_profile.fixed_attacks == 1
    assert profile.damage_profile.fixed_damage == 1
    assert source.BERZERKER_GLAIVE_SOURCE_ID not in profile.source_ids
    _assert_replay(initial, session, "shooting")
