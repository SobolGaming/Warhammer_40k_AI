"""Strict source intake of the submitted World Eaters roster."""

import json
from collections import Counter
from dataclasses import replace
from typing import Literal, cast

import pytest
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
from tests.phase13b_shooting_declaration_helpers import (
    _mission_setup,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section18_fixtures import section18_definitions as section18_definitions
from tests.unit_keyword_helpers import with_unit_keywords
from tools.generate_berzerkers_development_catalog import (
    BERZERKERS,
    INTAKE_ID,
    INTAKE_VERSION,
    RHINO,
    ROSTER_PATH,
    build_catalog_package,
)
from tools.generate_berzerkers_development_catalog import (
    retained_source_rows as load_retained_source_rows,
)

from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.core.dice import (
    DiceExpression,
    DiceRollSpec,
    DiceRollSpecError,
    DiceRollState,
    RerollPermission,
)
from warhammer40k_core.core.model_geometry_catalog import (
    ModelGeometryDiagnosticReason,
)
from warhammer40k_core.core.ruleset_descriptor import (
    BattlePhaseKind,
    FightEligibilityKind,
    FightOrderingBandKind,
    FightTypeKind,
    RulesetDescriptor,
)
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponKeyword
from warhammer40k_core.engine.army_mustering import (
    DedicatedTransportCapacityProfile,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.battle_round_hooks import (
    BattleRoundStartRequestContext,
    BattleRoundStartResultContext,
)
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldScenario,
    ModelPlacement,
    UnitPlacement,
)
from warhammer40k_core.engine.catalog_movement_end_reactive_normal_move_support import (
    CATALOG_IR_MOVEMENT_END_REACTIVE_NORMAL_MOVE_CONSUMER_ID,
)
from warhammer40k_core.engine.catalog_sticky_objective_support import (
    CATALOG_IR_COMMAND_END_STICKY_OBJECTIVE_CONSUMER_ID,
    consumer_ids_for_clause,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.command_reroll_windows import request_command_reroll_if_available
from warhammer40k_core.engine.damage_allocation import destroy_model_by_rule, model_by_id
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import EventLog, JsonValue
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
    blessings_reroll,
    reborn_in_blood,
    round_sequencing,
    wrathful_presence,
)
from warhammer40k_core.engine.fight_order import FightActivationSelection, FightPhaseState
from warhammer40k_core.engine.fight_unit_selected_grant_resolution import (
    record_fight_unit_selected_grant_effects,
)
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE,
    FightUnitSelectedContext,
    fight_unit_selected_grant_options,
)
from warhammer40k_core.engine.fights_first import (
    CHARGE_FIGHTS_FIRST_EFFECT_KIND,
    FightsFirstRegistry,
)
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.interaction_metadata import interaction_descriptor_for_request
from warhammer40k_core.engine.list_validation import (
    resolve_model_profile_selections,
    resolve_wargear_selections,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.movement_end_surge_hooks import MovementEndSurgeContext
from warhammer40k_core.engine.normal_move_history import NormalMoveSourceKind, NormalMoveState
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
    LifecycleStatusKind,
    SetupStep,
)
from warhammer40k_core.engine.phases.shooting_firing_deck import (
    _available_firing_deck_weapons,
)
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    army_muster_request_from_player_army_list,
    load_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.primary_reserve_entry_lifecycle_integrity import (
    validate_primary_reserve_entry_lifecycle_integrity,
)
from warhammer40k_core.engine.primary_reserve_entry_provider import RESERVE_RESTORATION_EVENT_TYPE
from warhammer40k_core.engine.reactive_transport_disembark import (
    DECLINE_REACTIVE_DISEMBARK,
    SELECT_REACTIVE_DISEMBARK,
    reactive_disembark_candidates,
)
from warhammer40k_core.engine.replay import ReplayRunner, ReplayRunStatus
from warhammer40k_core.engine.reserves import (
    ReserveKind,
    ReserveStatus,
    ReserveUnitPointValue,
    apply_reinforcement_placement_to_battlefield,
    resolve_reserve_arrival,
)
from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
from warhammer40k_core.engine.rules_units import (
    rules_unit_view_by_id,
    rules_unit_views_from_armies,
)
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionContext,
    HitRollModifierContext,
    RuntimeModifierRegistry,
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.setup_flow import SetupFlow
from warhammer40k_core.engine.shooting_end_surge_hooks import ShootingEndSurgeContext
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.engine.stratagem_catalog import eleventh_edition_core_stratagem_index
from warhammer40k_core.engine.transport_firing_deck import resolve_firing_deck_selection
from warhammer40k_core.engine.transports import (
    FiringDeckSelection,
    FiringDeckWeaponSelection,
    TransportCapacityProfile,
    TransportOperationViolationCode,
)
from warhammer40k_core.engine.unit_abilities import (
    scouts_ability_descriptors_for_unit,
    scouts_distance_inches_from_descriptor,
    unit_has_deep_strike,
)
from warhammer40k_core.engine.unit_destroyed_hooks import (
    model_restoration_events_for_event_log_interval,
)
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance
from warhammer40k_core.engine.unit_move_completed_hooks import UnitMoveCompletedContext
from warhammer40k_core.engine.wargear_selections import WargearSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_generation import (
    CanonicalCatalogBuildReport,
    CatalogGenerationError,
    build_canonical_catalog_report,
)
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
    world_eaters_faction_pack_2026_09,
)
from warhammer40k_core.rules.wahapedia_bridge import build_wahapedia_canonical_bridge_artifacts
from warhammer40k_core.rules.wahapedia_bridge_rows import SelectedSourceRows
from warhammer40k_core.rules.wahapedia_schema import (
    WahapediaJsonArtifact,
)


@pytest.fixture(scope="module")
def roster() -> PlayerArmyList:
    return load_player_army_list(ROSTER_PATH)


@pytest.fixture(scope="module")
def retained_source_rows(roster: PlayerArmyList) -> SelectedSourceRows:
    return load_retained_source_rows(roster)


@pytest.fixture(scope="module")
def bridged_rows(
    retained_source_rows: SelectedSourceRows,
) -> tuple[WahapediaJsonArtifact, ...]:
    return build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=retained_source_rows,
        bridge_package_id=INTAKE_ID,
        datasheet_ids=retained_source_rows.datasheet_ids,
        height_overrides=(),
        report_missing_height=True,
    )


def _build_report(rows: tuple[WahapediaJsonArtifact, ...]) -> CanonicalCatalogBuildReport:
    return build_canonical_catalog_report(
        package_id=INTAKE_ID, catalog_version=INTAKE_VERSION, source_artifacts=rows
    )


def test_native_roster_preserves_export_and_opening_manifest(roster: PlayerArmyList) -> None:
    assert player_army_list_from_json_bytes(ROSTER_PATH.read_bytes()) == roster
    assert roster.name == "Berzerkers"
    assert roster.provenance.app_version == "v2.8.1 (1)"
    assert roster.provenance.data_version == "v995"
    assert roster.declared_total_points == sum(row.declared_points for row in roster.units) == 1985
    assert roster.force_disposition_id == "purge-the-foe"
    assert roster.battle_size.value == "strike_force"
    models_by_id = {
        row.selection.unit_selection_id: sum(
            selection.model_count for selection in row.selection.model_profile_selections
        )
        for row in roster.units
    }
    assert len(models_by_id) == 15
    assert sum(models_by_id.values()) == 57
    assert {
        (decl.source_unit_selection_id, decl.bodyguard_unit_selection_id)
        for decl in roster.attachment_declarations
    } == {
        ("slaughterbound", "exalted-eightbound-1"),
        ("kharn-the-betrayer", "khorne-berzerkers-1"),
        ("lord-invocatus", "khorne-berzerkers-2"),
    }
    assert len(models_by_id) - len(roster.attachment_declarations) == 12
    assert roster.warlord_selection is not None
    assert roster.warlord_selection.unit_selection_id == "angron"
    (manifest,) = roster.dedicated_transport_manifests
    assert manifest.transport_unit_selection_id == "chaos-rhino"
    assert manifest.embarked_unit_selection_ids == ("kharn-the-betrayer", "khorne-berzerkers-1")
    assert sum(models_by_id[key] for key in manifest.embarked_unit_selection_ids) == 11
    assert manifest.capacity_profile.max_model_count == 12
    assert set(manifest.capacity_profile.required_keywords) == {"WORLD EATERS", "INFANTRY"}
    assert manifest.capacity_profile.excluded_keywords == ("POSSESSED", "TERMINATOR")
    detachments = {
        entry.detachment_id: entry
        for entry in mfm_2026_10.faction_record("world-eaters").detachments
    }
    assert [
        detachments[key].detachment_point_cost for key in roster.detachment_selection.detachment_ids
    ] == [2, 1]


def test_source_geometry_report_blocks_without_fabricating_measurements(
    bridged_rows: tuple[WahapediaJsonArtifact, ...],
) -> None:
    report = _build_report(bridged_rows)
    assert report.package is None
    missing = {item.model_profile_id: item.reason for item in report.blocking_diagnostics()}
    assert len(missing) == 17
    assert missing.pop("000002640:chaos-rhino") is ModelGeometryDiagnosticReason.MISSING_OVERRIDE
    assert set(missing.values()) == {ModelGeometryDiagnosticReason.MISSING_HEIGHT}
    with pytest.raises(CatalogGenerationError, match="missing_height, missing_override"):
        report.require_success()


def test_retained_rows_resolve_submitted_based_profiles_and_reject_second_icon(
    roster: PlayerArmyList, bridged_rows: tuple[WahapediaJsonArtifact, ...]
) -> None:
    rows = tuple(
        replace(
            artifact,
            rows=tuple(
                row
                for row in artifact.rows
                if row.source_row_id != RHINO
                and row.runtime_fields_payload().get("datasheet_id") != RHINO
            ),
        )
        for artifact in bridged_rows
    )
    report = _build_report(rows)
    assert report.package is not None
    assert not report.package.model_geometries
    catalog = report.package.army_catalog
    objective_ravaged = next(
        rule
        for rule in catalog.datasheet_by_id("000002628").abilities
        if rule.ability_id == "000002628:objective-ravaged"
    )
    assert objective_ravaged.rule_ir_payload is not None
    rule = RuleIR.from_payload(cast(RuleIRPayload, objective_ravaged.rule_ir_payload))
    (clause,) = rule.clauses
    assert consumer_ids_for_clause(clause) == (CATALOG_IR_COMMAND_END_STICKY_OBJECTIVE_CONSUMER_ID,)
    resolved: set[str] = set()
    for entry in roster.units:
        selection = entry.selection
        if selection.datasheet_id == RHINO:
            continue
        definition = catalog.datasheet_by_id(selection.datasheet_id)
        profiles = resolve_model_profile_selections(
            datasheet=definition, selections=selection.model_profile_selections
        )
        wargear = resolve_wargear_selections(
            catalog=catalog,
            datasheet=definition,
            requested_selections=selection.wargear_selections,
            model_profile_selections=profiles,
        )
        assert set(selection.wargear_selections) <= set(wargear)
        resolved.add(selection.unit_selection_id)
        if selection.datasheet_id == BERZERKERS:
            duplicate_icon = WargearSelection(
                option_id=f"{BERZERKERS}:icon-of-khorne-khorne-berzerker-champion:option-4",
                model_profile_id=f"{BERZERKERS}:khorne-berzerker-champion",
                wargear_ids=(f"{BERZERKERS}:icon-of-khorne",),
            )
            with pytest.raises(ListValidationError, match="group exceeds"):
                resolve_wargear_selections(
                    catalog=catalog,
                    datasheet=definition,
                    requested_selections=(*selection.wargear_selections, duplicate_icon),
                    model_profile_selections=profiles,
                )
    assert len(resolved) == 14


def test_rhino_capacity_requires_faction_and_infantry_in_mustering_and_formations(
    development_session: LocalGameSession,
) -> None:
    config = development_session.lifecycle.config
    assert config is not None
    catalog = config.army_catalog
    request = config.army_muster_requests[0]
    (manifest,) = request.dedicated_transport_manifests
    capacity = manifest.capacity_profile
    assert capacity.max_model_count == 12
    assert DedicatedTransportCapacityProfile.from_payload(capacity.to_payload()) == capacity

    expected = (
        (("VEHICLE",), ("WORLD EATERS",)),
        (("INFANTRY",), ("CORE MARINES",)),
        (("INFANTRY", "POSSESSED"), ("WORLD EATERS",)),
        (("INFANTRY", "TERMINATOR"), ("WORLD EATERS",)),
    )
    for ordinary, factions in expected:
        constrained_catalog = replace(
            catalog,
            factions=tuple(
                replace(faction, faction_keywords=(*faction.faction_keywords, "CORE MARINES"))
                if "WORLD EATERS" in faction.faction_keywords
                else faction
                for faction in catalog.factions
            ),
            datasheets=tuple(
                replace(
                    sheet,
                    keywords=DatasheetKeywordSet(keywords=ordinary, faction_keywords=factions),
                )
                if sheet.datasheet_id == BERZERKERS
                else sheet
                for sheet in catalog.datasheets
            ),
        )
        report = validate_roster_legality(
            catalog=constrained_catalog, request=request, model_geometries=config.model_geometries
        )
        assert "transport_manifest_cargo_ineligible" in {
            row.violation_code for row in report.violations
        }
    full_rhino = replace(
        manifest,
        embarked_unit_selection_ids=(*manifest.embarked_unit_selection_ids, "jakhals"),
    )
    report = validate_roster_legality(
        catalog=catalog,
        request=replace(request, dedicated_transport_manifests=(full_rhino,)),
        model_geometries=config.model_geometries,
    )
    assert {row.violation_code for row in report.violations} == {
        "transport_manifest_capacity_exceeded",
    }

    state = GameState.from_config(config)
    while state.current_setup_step is not SetupStep.MUSTER_ARMIES:
        state.complete_current_setup_step()
    SetupFlow().advance(state=state, decisions=DecisionController(), config=config)
    cargo = state.transport_cargo_state_for_transport("berzerkers-a:chaos-rhino")
    assert cargo is not None
    runtime_profile = cargo.capacity_profile
    assert runtime_profile.required_keywords == capacity.required_keywords
    assert TransportCapacityProfile.from_payload(runtime_profile.to_payload()) == runtime_profile
    attached = state.starting_strength_record_for_unit(
        "attached-unit:berzerkers-a:khorne-berzerkers-1"
    )
    assert attached.starting_model_count == 11
    assert (
        sum(model_id.startswith("berzerkers-a:") for model_id in state.embarked_model_ids()) == 11
    )

    army = state.army_definition_for_player("player-a")
    assert army is not None
    infantry = army.unit_by_id("berzerkers-a:khorne-berzerkers-1")
    assert runtime_profile.allows_unit(infantry)
    for ordinary, factions in expected:
        assert not runtime_profile.allows_unit(
            with_unit_keywords(infantry, keywords=ordinary, faction_keywords=factions)
        )
    legacy = replace(
        runtime_profile, required_keywords=(), allowed_keywords=("INFANTRY", "MONSTER")
    )
    assert "required_keywords" not in legacy.to_payload()
    assert TransportCapacityProfile.from_payload(legacy.to_payload()) == legacy
    assert legacy.allows_unit(with_unit_keywords(infantry, faction_keywords=("CORE MARINES",)))
    assert legacy.allows_unit(with_unit_keywords(infantry, keywords=("MONSTER",)))


@pytest.fixture(scope="module")
def development_package(
    roster: PlayerArmyList, retained_source_rows: SelectedSourceRows
) -> CanonicalCatalogPackage:
    return build_catalog_package(roster, retained_source_rows)


def test_submitted_roster_strictly_musters_with_provisional_geometry(
    roster: PlayerArmyList, development_package: CanonicalCatalogPackage
) -> None:
    package = development_package
    assert len(package.model_geometries) == 17
    request = army_muster_request_from_player_army_list(
        catalog=package.army_catalog,
        army_list=roster,
        points_source_package=mfm_2026_10.source_package(),
        army_id="berzerkers",
        player_id="player-a",
    )
    assert request.roster_legality_required
    report = validate_roster_legality(
        catalog=package.army_catalog, request=request, model_geometries=package.model_geometries
    )
    assert not report.violations, report.violations
    army = muster_army(
        catalog=package.army_catalog, request=request, model_geometries=package.model_geometries
    )
    assert len(army.units) == 15
    assert sum(len(unit.own_models) for unit in army.units) == 57
    assert len(army.attached_units) == 3

    assert len(rules_unit_views_from_armies(armies=(army,))) == 12

    (manifest,) = request.dedicated_transport_manifests
    for selection_ids, expected_violation in (
        (
            ("slaughterbound", "exalted-eightbound-1"),
            "transport_manifest_cargo_ineligible",
        ),
        (("khorne-berzerkers-1",), "transport_manifest_attached_unit_incomplete"),
    ):
        rejected_request = replace(
            request,
            dedicated_transport_manifests=(
                replace(manifest, embarked_unit_selection_ids=selection_ids),
            ),
        )
        rejected = validate_roster_legality(
            catalog=package.army_catalog,
            request=rejected_request,
            model_geometries=package.model_geometries,
        )
        assert {violation.violation_code for violation in rejected.violations} == {
            expected_violation,
        }

    expected = {
        "slaughterbound": {("lacerator-and-daemonic-claw",): 1},
        "exalted-eightbound-1": {("chainblades",): 3},
        "kharn-the-betrayer": {("gorechild", "plasma-pistol"): 1},
        "lord-invocatus": {("bladed-horn", "bolt-pistol", "cowards-bane"): 1},
        "angron": {("samniarius-and-spinegrinder",): 1},
        "chaos-rhino": {("armoured-tracks", "combi-bolter", "combi-weapon", "havoc-launcher"): 1},
        "eightbound-1": {("chainblades",): 3},
        "eightbound-2": {("chainblades",): 3},
        "exalted-eightbound-2": {("chainblades",): 3},
        "goremongers": {("autopistol", "chainblade", "close-combat-weapon"): 8},
        "jakhals": {
            ("autopistol", "chainblades"): 7,
            ("paired-manglers",): 1,
            ("autopistol", "mauler-chainblade"): 1,
            ("autopistol", "chainblades", "icon-of-khorne"): 1,
        },
    }
    for suffix in ("1", "2"):
        expected[f"khorne-berzerkers-{suffix}"] = {
            ("bolt-pistol", "chainblade"): 6,
            ("khornate-eviscerator", "plasma-pistol"): 2,
            ("chainblade", "plasma-pistol"): 1,
            ("bolt-pistol", "chainblade", "icon-of-khorne"): 1,
        }
        expected[f"forgefiend-{suffix}"] = {
            ("ectoplasma-cannon", "forgefiend-claws", "hades-autocannon", "hades-autocannon"): 1,
        }
    assert len(expected) == len(army.units)
    for unit in army.units:
        by_model = Counter(
            tuple(sorted(wargear.split(":", 1)[1] for wargear in model.wargear_ids))
            for model in unit.own_models
        )
        assert by_model == expected[unit.unit_instance_id.split(":", 1)[1]]
    assert "FRAME" in army.unit_by_id("berzerkers:chaos-rhino").keywords
    expected_gear = {
        f"{RHINO}:combi-bolter",
        f"{RHINO}:combi-weapon",
        f"{BERZERKERS}:bolt-pistol",
        f"{BERZERKERS}:chainblade",
        "000002623:bolt-pistol",
    }
    profiles = {
        gear.wargear_id: gear.weapon_profiles
        for gear in package.army_catalog.wargear
        if gear.wargear_id in expected_gear
    }
    assert profiles.keys() == expected_gear
    for weapon_profiles in profiles.values():
        assert weapon_profiles
        assert all(p.strength.base == 5 and p.armor_penetration.base == -1 for p in weapon_profiles)
    expected_toughness = {"000002622", BERZERKERS}
    updated_profiles = tuple(
        profile
        for row in package.army_catalog.datasheets
        if row.datasheet_id in expected_toughness
        for profile in row.model_profiles
    )
    assert len(updated_profiles) == 3
    assert all(
        next(
            c for c in profile.characteristics if c.characteristic is Characteristic.TOUGHNESS
        ).base
        == 5
        for profile in updated_profiles
    )
    slaughterbound_profiles = next(
        gear.weapon_profiles
        for gear in package.army_catalog.wargear
        if gear.wargear_id == "000004103:lacerator-and-daemonic-claw"
    )
    assert all(p.strength.base == 10 for p in slaughterbound_profiles)


@pytest.fixture(scope="module")
def development_session(
    roster: PlayerArmyList, development_package: CanonicalCatalogPackage
) -> LocalGameSession:
    package = development_package
    layout_id = "purge-the-foe-vs-purge-the-foe-layout-1"
    config = GameConfig(
        game_id="berzerkers-development-purge-the-foe",
        private_rng_seed="b4" * 32,  # Deterministic local test only.
        ruleset_descriptor=(
            RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                descriptor_version="berzerkers-development"
            )
        ),
        army_catalog=package.army_catalog,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=package.army_catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=f"berzerkers-{suffix}",
                player_id=f"player-{suffix}",
            )
            for suffix in ("a", "b")
        ),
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
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    return session


def test_submitted_roster_exposes_native_blood_offering_in_the_game_catalog(
    development_session: LocalGameSession,
) -> None:
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    session = development_session
    source = world_eaters_faction_pack_2026_09
    catalog = session.rules_catalog_view()
    warband = catalog["detachment_display_by_id"][source.BERZERKER_WARBAND_ID]
    vessels = catalog["detachment_display_by_id"][source.VESSELS_OF_WRATH_ID]
    assert source.BLOOD_OFFERING_STRATAGEM_ID in warband["stratagem_ids"]
    assert source.BLOOD_OFFERING_STRATAGEM_ID not in vessels["stratagem_ids"]
    card = catalog["stratagem_display_by_id"][source.BLOOD_OFFERING_STRATAGEM_ID]
    assert card["display_name"] == "Blood Offering"
    assert card["command_point_cost"] == 1
    assert card["source_id"] == source.BLOOD_OFFERING_SOURCE_ID
    assert card["timing_tags"] == ["any_phase"]

    state = session.lifecycle.state
    assert state is not None
    bundle = build_runtime_content_bundle_for_armies(
        config=session.lifecycle.config, armies=tuple(state.army_definitions)
    )
    for army in state.army_definitions:
        index = bundle.stratagem_indexes_by_player_id[army.player_id]
        (reaction,) = (
            record.definition
            for record in index.records_for(TimingTriggerKind.AFTER_UNIT_DESTROYED)
            if record.definition.stratagem_id == source.BLOOD_OFFERING_STRATAGEM_ID
        )
        assert reaction.command_point_cost == card["command_point_cost"]
        assert reaction.source_id == card["source_id"]
        assert reaction.timing.phase is None


def test_submitted_roster_forms_rhino_cargo_in_native_purge_the_foe_setup(
    development_session: LocalGameSession,
) -> None:
    session = development_session
    state = session.lifecycle.state
    assert state is not None
    assert not session.lifecycle.config.allow_legacy_non_strict_rosters
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        prefix = army.army_id
        carrier = f"{prefix}:chaos-rhino"
        kharn = f"{prefix}:kharn-the-betrayer"
        kharn_bodyguard = f"{prefix}:khorne-berzerkers-1"
        invocatus = f"{prefix}:lord-invocatus"
        invocatus_bodyguard = f"{prefix}:khorne-berzerkers-2"
        cargo = state.transport_cargo_state_for_transport(carrier)
        assert cargo is not None
        assert set(cargo.embarked_unit_instance_ids) == {kharn, kharn_bodyguard}
        views = rules_unit_views_from_armies(armies=(army,))
        embarked = tuple(
            view
            for view in views
            if {kharn, kharn_bodyguard} == set(view.component_unit_instance_ids)
        )
        assert len(embarked) == 1
        assert len(embarked[0].own_models) == 11
        walking = next(
            view
            for view in views
            if {invocatus, invocatus_bodyguard} == set(view.component_unit_instance_ids)
        )
        assert len(walking.own_models) == 11
        assert state.transport_cargo_state_for_embarked_unit(invocatus) is None
        assert state.transport_cargo_state_for_embarked_unit(invocatus_bodyguard) is None
        embarked_ids = {model.model_instance_id for model in embarked[0].own_models}
        assert embarked_ids <= set(state.embarked_model_ids())
        assert state.battlefield_state is not None
        assert embarked_ids.isdisjoint(state.battlefield_state.placed_model_ids())


@pytest.fixture(scope="module")
def native_opening_placements(development_session: LocalGameSession) -> LocalGameSession:
    return _native_opening_placements(development_session.fork())


def _native_opening_placements(
    session: LocalGameSession, *, strategic_reserve_ids: tuple[str, ...] = ()
) -> LocalGameSession:
    pending_declarations = iter(strategic_reserve_ids)
    placements: dict[str, set[str]] = {"player-a": set(), "player-b": set()}
    for decision in range(16):
        status = session.advance_until_decision_or_terminal()
        request = status.decision_request
        assert request is not None
        actor = request.actor_id
        assert actor is not None
        viewer = ViewerContext.for_player(actor)
        public_request = session.view(viewer_player_id=actor)["pending_decision"]
        assert public_request is not None
        request_id = public_request["request_id"]
        prefix = f"berzerkers-{actor[-1]}"
        carrier = f"{prefix}:chaos-rhino"
        invocatus = f"attached-unit:{prefix}:khorne-berzerkers-2"
        decision_type = request.decision_type
        result_id = f"berzerkers-development-deploy-{decision:02d}"
        if decision_type == "submit_deployment_placement":
            context = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
            assert context.unit_instance_id in {carrier, invocatus}

            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=_deployment_pose
            )
            result = session.submit_parameterized_payload(
                request_id=request.request_id, payload=payload, result_id=result_id
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID, result
            placements[actor].add(context.unit_instance_id)
            if sum(map(len, placements.values())) == 4:
                break
            continue
        choices = {
            "select_secondary_missions": "fixed:assassination:bring_it_down",
            "select_reserve_declaration": "complete_reserve_declarations",
            "select_deployment_unit": (
                f"deploy:{carrier}" if carrier not in placements[actor] else f"deploy:{invocatus}"
            ),
        }
        option = choices[decision_type]
        if actor == "player-a" and decision_type == "select_reserve_declaration":
            reserve_id = next(pending_declarations, None)
            if reserve_id is not None:
                option = f"declare_strategic_reserves:{reserve_id}"
        if actor == "player-a" and decision_type == "select_deployment_unit":
            offered = {choice["option_id"] for choice in public_request["options"]}
            for reserve_id in strategic_reserve_ids:
                unavailable_option = f"deploy:{reserve_id}"
                assert unavailable_option not in offered
                with pytest.raises(DecisionError, match="not in the finite action space"):
                    session.submit_viewer_option(
                        viewer=viewer,
                        request_id=request_id,
                        option_id=unavailable_option,
                        result_id=f"{result_id}:unavailable",
                    )
        result = session.submit_viewer_option(
            viewer=viewer, request_id=request_id, option_id=option, result_id=result_id
        )
        assert result.status_kind is not LifecycleStatusKind.INVALID, result
    assert sum(map(len, placements.values())) == 4
    return session


def test_native_deployment_keeps_kharn_in_rhino_and_places_invocatus_separately(
    development_session: LocalGameSession, roster: PlayerArmyList
) -> None:
    attached_id = "attached-unit:berzerkers-a:exalted-eightbound-1"
    individual_id = "berzerkers-a:exalted-eightbound-2"
    reserve_unit_points = tuple(
        ReserveUnitPointValue(
            unit_instance_id=f"berzerkers-a:{row.selection.unit_selection_id}",
            points=row.declared_points,
            source_id="berzerkers-v995:mfm-2026-10",
        )
        for row in roster.units
    )
    session = LocalGameSession()
    session.start(
        replace(development_session.lifecycle.config, reserve_unit_points=reserve_unit_points)
    )
    _native_opening_placements(session, strategic_reserve_ids=(attached_id, individual_id))
    state = session.lifecycle.state
    assert state is not None
    board = state.battlefield_state
    assert board is not None
    placed_ids = board.placed_model_ids()
    assert len(placed_ids) == len(set(placed_ids)) == 24
    assert set(state.embarked_model_ids()).isdisjoint(placed_ids)
    assert len(state.embarked_model_ids()) == 22
    reserved_model_ids: set[str] = set()
    for unit_id, model_count, points in ((attached_id, 4, 220), (individual_id, 3, 130)):
        reserve = state.reserve_state_for_unit(unit_id)
        assert reserve is not None
        assert reserve.unit_instance_id == unit_id
        assert reserve.reserve_kind is ReserveKind.STRATEGIC_RESERVES
        assert reserve.status is ReserveStatus.IN_RESERVES
        assert reserve.points_contribution == points
        view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        assert len(view.alive_models()) == model_count
        reserved_model_ids.update(model.model_instance_id for model in view.alive_models())
    assert reserved_model_ids == set(state.unarrived_reserve_model_ids())
    assert reserved_model_ids.isdisjoint(placed_ids)
    for army in state.army_definitions:
        for unit in ("chaos-rhino", "lord-invocatus", "khorne-berzerkers-2"):
            assert set(army.unit_by_id(f"{army.army_id}:{unit}").own_model_ids()) <= set(placed_ids)

    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="berzerkers-native-reserve-deployment")
    ).run()
    assert replay.status is ReplayRunStatus.REPRODUCED, replay


def _deployment_pose(_index: int, player_id: str, model_id: str) -> Pose:
    if ":chaos-rhino:" in model_id:
        x, y = 3.3, 40.5
    elif ":lord-invocatus:" in model_id:
        x, y = 18.5, 52.1
    else:
        ordinal = int(model_id.rsplit(":", 1)[1]) - 1
        if ":khorne-berzerker-champion:" in model_id:
            ordinal = 9
        x = 12.9 + 2.0 * (ordinal % 4)
        y = 54.5 + 1.7 * (ordinal // 4)
    if player_id == "player-b":
        x, y = 44.0 - x, 60.0 - y
    return Pose.at(x, y)


def test_relentless_rage_applies_to_native_melee_profiles_without_charge(
    development_session: LocalGameSession,
) -> None:
    session = development_session
    config = session.lifecycle.config
    state = session.lifecycle.state
    assert state is not None
    bundle = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    unit = next(
        view
        for view in rules_unit_views_from_armies(armies=tuple(state.army_definitions))
        if view.unit_instance_id == "attached-unit:berzerkers-a:khorne-berzerkers-2"
    )
    target = "berzerkers-b:angron"
    model = next(
        model for model in unit.own_models if ":lord-invocatus:" in model.model_instance_id
    )
    profiles = tuple(
        profile
        for wargear in config.army_catalog.wargear
        if wargear.wargear_id in model.wargear_ids
        for profile in wargear.weapon_profiles
    )
    assert len(profiles) == 3
    for profile in profiles:
        melee = profile.range_profile.kind is RangeProfileKind.MELEE
        context = WeaponProfileModifierContext(
            state=state,
            source_phase=BattlePhase.FIGHT if melee else BattlePhase.SHOOTING,
            attacking_unit_instance_id=unit.unit_instance_id,
            attacker_model_instance_id=model.model_instance_id,
            target_unit_instance_id=target,
            weapon_profile=profile,
        )
        modified = bundle.runtime_modifier_registry.modified_weapon_profile(context)
        if melee:
            assert modified.strength == profile.strength
            count = profile.attack_profile.fixed_attacks
            assert count is not None
            assert modified.attack_profile.fixed_attacks == count + 1
            assert (
                world_eaters_faction_pack_2026_09.RELENTLESS_RAGE_SOURCE_ID in modified.source_ids
            )
        else:
            assert modified == profile


def test_meet_any_challenge_uses_hull_range_and_only_qualifying_enemy_endpoints(
    native_opening_placements: LocalGameSession,
    section18_definitions: Section02Definitions,
) -> None:
    # Constructed endpoints isolate the trigger on the exact mustered Rhino.
    state = native_opening_placements.fork().lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    state.active_player_id = "player-b"
    enemy = state.army_definitions[1]
    moved = enemy.unit_by_id("berzerkers-b:eightbound-1")
    baseline = state.battlefield_state
    assert baseline is not None
    decisions = DecisionController()
    for direction, action, expected in (
        (-1, "normal_move", True),
        (1, "normal_move", False),
        (-1, "advance", True),
        (-1, "fall_back", True),
        (-1, "set_up", True),
        (-1, "remain_stationary", False),
        (-1, "charge_move", False),
    ):
        # Align the nearest 40 mm base with the middle of the 115 mm Rhino hull.
        edge = 3.3 + (57.5 + 20.0) / 25.4 + 8.0
        state.replace_battlefield_state(
            baseline.with_added_unit_placement(
                UnitPlacement(
                    enemy.army_id,
                    enemy.player_id,
                    moved.unit_instance_id,
                    tuple(
                        ModelPlacement(
                            enemy.army_id,
                            enemy.player_id,
                            moved.unit_instance_id,
                            model.model_instance_id,
                            Pose.at(edge + direction * 0.001, 40.5 + i * 2.0),
                        )
                        for i, model in enumerate(moved.own_models)
                    ),
                )
            )
        )
        candidate = reactive_disembark_candidates(
            UnitMoveCompletedContext(
                state=state,
                decisions=decisions,
                ruleset_descriptor=state.runtime_ruleset_descriptor(),
                runtime_modifier_registry=RuntimeModifierRegistry.empty(),
                completed_phase=BattlePhase.MOVEMENT,
                trigger_event_id=f"berzerkers-rhino-distance:{action}:{direction}",
                trigger_event_payload={"unit_instance_id": moved.unit_instance_id},
                triggering_unit_instance_id=moved.unit_instance_id,
                triggering_player_id=enemy.player_id,
                movement_action=action,
            )
        )
        assert bool(candidate) is expected
        if expected:
            (reaction,) = candidate
            assert reaction.participant.player_id == "player-a"
            assert (
                reaction.participant.source_rule_id
                == world_eaters_faction_pack_2026_09.MEET_ANY_CHALLENGE_SOURCE_ID
            )
            if action == "normal_move":
                status = reaction.activate()
                assert isinstance(status, LifecycleStatus)
                request = status.decision_request
                assert request is not None
                assert request.decision_type == SELECT_REACTIVE_DISEMBARK
                interaction = interaction_descriptor_for_request(request)
                assert interaction["interaction_kind"] == "entity_selection"
                assert set(interaction["constraints"]["candidate_option_ids"]) == {
                    DECLINE_REACTIVE_DISEMBARK,
                    "attached-unit:berzerkers-a:khorne-berzerkers-1",
                }
    rhino = state.army_definitions[0].unit_by_id("berzerkers-a:chaos-rhino")
    _check_native_reactive_disembark_modes(rhino, section18_definitions)


def _check_native_reactive_disembark_modes(
    rhino: UnitInstance, definitions: Section02Definitions
) -> None:
    from tests.support.section18_fixtures import contact_poses, elevate_carrier, transport_scene

    from warhammer40k_core.adapters.decisions import result_for_parameterized_payload
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import (
        MovementProposalRequest,
        PlacementProposalPayload,
        ProposalKind,
    )
    from warhammer40k_core.engine.reactive_transport_disembark import (
        apply_reactive_disembark_decision,
        validate_reactive_disembark_placement,
    )
    from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
    from warhammer40k_core.engine.transports import DisembarkModeKind, TransportMovementStatus

    (ability,) = (
        ability
        for ability in rhino.datasheet_abilities
        if ability.source_id == world_eaters_faction_pack_2026_09.MEET_ANY_CHALLENGE_SOURCE_ID
    )
    # This one-passenger Core geometry isolates mode priority from the 11-model solver budget.
    for elevated, expected_mode in (
        (False, DisembarkModeKind.TACTICAL_DISEMBARK),
        (True, DisembarkModeKind.COMBAT_DISEMBARK),
    ):
        scene = transport_scene(definitions, enemy_poses=(Pose.at(24, 23),))
        state = scene.state
        owner = state.army_definition_for_player("owner")
        enemy = state.army_definition_for_player("opponent")
        assert owner is not None
        assert enemy is not None
        carrier = replace(
            scene.transport, datasheet_abilities=(*scene.transport.datasheet_abilities, ability)
        )
        state.army_definitions[state.army_definitions.index(owner)] = replace(
            owner,
            units=tuple(
                carrier if unit.unit_instance_id == carrier.unit_instance_id else unit
                for unit in owner.units
            ),
        )
        scene.transport = carrier
        if elevated:
            elevate_carrier(scene)
        state.active_player_id = enemy.player_id
        state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
        decisions = DecisionController()
        moved = enemy.units[0]
        reactions = reactive_disembark_candidates(
            UnitMoveCompletedContext(
                state=state,
                decisions=decisions,
                ruleset_descriptor=state.runtime_ruleset_descriptor(),
                runtime_modifier_registry=RuntimeModifierRegistry.empty(),
                completed_phase=BattlePhase.MOVEMENT,
                trigger_event_id="test-reactive-disembark-modes-enemy-endpoint",
                trigger_event_payload={"unit_instance_id": moved.unit_instance_id},
                triggering_unit_instance_id=moved.unit_instance_id,
                triggering_player_id=enemy.player_id,
                movement_action="normal_move",
            )
        )
        assert len(reactions) == 1, (elevated, state.current_battle_phase, state.active_player_id)
        opened = reactions[0].activate()
        assert isinstance(opened, LifecycleStatus)
        assert opened.decision_request is not None
        unit_id = scene.passenger.unit_instance_id
        selection = DecisionResult.for_request(
            result_id="reactive-disembark-select-cargo",
            request=opened.decision_request,
            selected_option_id=unit_id,
        )
        decisions.submit_result(selection)
        status = apply_reactive_disembark_decision(
            state=state, decisions=decisions, request=opened.decision_request, result=selection
        )
        assert status is not None
        request = status.decision_request
        assert request is not None
        assert request.actor_id == owner.player_id
        offer = MovementProposalRequest.from_decision_request_payload(request.payload)
        assert offer.context is not None
        assert offer.context["allowed_disembark_modes"] == [
            DisembarkModeKind.TACTICAL_DISEMBARK.value,
            DisembarkModeKind.COMBAT_DISEMBARK.value,
        ]
        proposed = scene.selection(poses=contact_poses(scene)).attempted_placement
        submission = PlacementProposalPayload(
            proposal_request_id=request.request_id,
            proposal_kind=ProposalKind.DISEMBARK,
            unit_instance_id=unit_id,
            placement_kind=BattlefieldPlacementKind.DISEMBARK,
            attempted_rules_unit_placement=RulesUnitPlacement(unit_id, (proposed,)),
            transport_unit_instance_id=carrier.unit_instance_id,
            disembark_mode=expected_mode,
            transport_movement_status=TransportMovementStatus.NOT_MOVED,
        )
        other_mode = (
            DisembarkModeKind.TACTICAL_DISEMBARK if elevated else DisembarkModeKind.COMBAT_DISEMBARK
        )
        result = result_for_parameterized_payload(
            result_id="reactive-disembark-accept-required-mode",
            request=request,
            payload=validate_json_value(submission.to_payload()),
        )
        events_before = tuple(decisions.event_log.records)
        rejected = validate_reactive_disembark_placement(
            state=state,
            decisions=decisions,
            request=request,
            result=replace(
                result,
                result_id="reactive-disembark-reject-other-mode",
                payload=validate_json_value(
                    replace(submission, disembark_mode=other_mode).to_payload()
                ),
            ),
        )
        assert rejected is not None
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        assert tuple(decisions.event_log.records) == events_before
        assert scene.cargo.contains_unit(unit_id)
        invalid = validate_reactive_disembark_placement(
            state=state, decisions=decisions, request=request, result=result
        )
        assert invalid is None, invalid.to_payload() if invalid else None
        decisions.submit_result(result)
        apply_reactive_disembark_decision(
            state=state, decisions=decisions, request=request, result=result
        )
        assert state.active_player_id == enemy.player_id
        assert not scene.cargo.contains_unit(unit_id)
        applied = state.disembarked_unit_state_for_unit(
            player_id=owner.player_id,
            battle_round=state.battle_round,
            unit_instance_id=unit_id,
        )
        assert applied is not None
        assert applied.disembark_mode is expected_mode
        assert not applied.can_move_further
        if elevated:
            assert not applied.can_declare_charge
            assert applied.battle_shocked_until == "until_cleared"
            assert unit_id in state.battle_shocked_unit_ids
            assert (
                sum(
                    "combat_disembark.hazard_roll" in str(event.payload)
                    for event in decisions.event_log.records
                    if event.event_type == "dice_rolled"
                )
                == 1
            )


def test_native_meatgrinder_turn_end_scores_control_of_the_enemy_home() -> None:
    from tests.phase17n_primary_mission_helpers import phase17n_state_with_setup
    from tests.phase17n_step5g_pairing_certification_helpers import (
        pairing_certification_config,
        setup_for_lifecycle_row,
    )
    from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture

    from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
    from warhammer40k_core.engine.primary_scoring_pairing_certification import (
        event_companion_pairing_lifecycle_certification_rows,
    )

    row = next(
        row
        for row in event_companion_pairing_lifecycle_certification_rows()
        if row.layout_id == "purge-the-foe-vs-purge-the-foe-layout-1"
    )
    setup = setup_for_lifecycle_row(row)
    state = phase17n_state_with_setup(
        setup=setup,
        active_player_id="player-a",
        phase=BattlePhase.FIGHT,
        battle_round=2,
    )
    board = state.battlefield_state
    assert board is not None
    for player_id, enemy_home_suffix in (
        ("player-a", "defender-home"),
        ("player-b", "attacker-home"),
    ):
        marker = next(
            marker
            for marker in setup.objective_markers
            if marker.objective_marker_id.endswith(enemy_home_suffix)
        )
        army = next(army for army in state.army_definitions if army.player_id == player_id)
        (unit,) = army.units
        placement = board.unit_placement_by_id(unit.unit_instance_id)
        anchor = placement.model_placements[0].pose.position
        dx = marker.x_inches + 1.0 - anchor.x
        dy = marker.y_inches - anchor.y
        placement = placement.with_model_placements(
            tuple(
                model.with_pose(
                    Pose.at(
                        model.pose.position.x + dx,
                        model.pose.position.y + dy,
                        model.pose.position.z,
                        facing_degrees=model.pose.facing.degrees,
                    )
                )
                for model in placement.model_placements
            )
        )
        board = board.with_unit_placement(placement)
    state.replace_battlefield_state(board)
    decisions = record_primary_turn_start_evidence_for_fixture(state)
    config = pairing_certification_config(row=row, setup_game_id=state.game_id)
    payload = cast(
        GameLifecyclePayload,
        {
            "config": config.to_payload(),
            "parameterized_movement_proposals": True,
            "state": state.to_payload(),
            "decisions": decisions.to_payload(),
            "reaction_queue": {"frames": []},
        },
    )
    lifecycle = GameLifecycle.from_payload(payload)
    live = lifecycle.state
    assert live is not None
    assert live.victory_point_total("player-a") == 0
    status = LocalGameSession(lifecycle).advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert live.active_player_id == "player-b"
    assert live.current_battle_phase is BattlePhase.MOVEMENT
    (award,) = live.victory_point_ledger_for_player("player-a").transactions
    assert award.source_id == "primary-meatgrinder"
    assert award.amount == 5
    assert award.battle_round == 2
    assert isinstance(award.metadata, dict)
    assert award.metadata["scoring_rule_id"] == "meatgrinder-opponent-home-turn-end"
    assert all(
        not isinstance(transaction.metadata, dict)
        or transaction.metadata.get("scoring_rule_id") != "meatgrinder-opponent-home-turn-end"
        for transaction in live.victory_point_ledger_for_player("player-b").transactions
    )
    payload = lifecycle.to_payload()
    assert GameLifecycle.from_payload(payload).to_payload() == payload


def test_native_rhino_firing_deck_selects_actual_cargo_and_enforces_two_model_limit(
    native_opening_placements: LocalGameSession,
) -> None:
    # Check the native Shooting phase weapon projection without staging a target attack.
    session = native_opening_placements.fork()
    state = session.lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.active_player_id = "player-a"
    army = state.army_definitions[0]
    carrier = army.unit_by_id("berzerkers-a:chaos-rhino")
    cargo = state.transport_cargo_state_for_transport(carrier.unit_instance_id)
    assert cargo is not None
    catalog = session.lifecycle.config.army_catalog
    available = _available_firing_deck_weapons(
        state=state, transport_unit=carrier, army_catalog=catalog
    )
    selections: dict[str, FiringDeckWeaponSelection] = {}
    for weapon in available:
        assert weapon["model_instance_id"] == carrier.own_models[0].model_instance_id
        source_model_id = weapon.get("firing_deck_source_model_instance_id")
        source_unit_id = weapon.get("firing_deck_source_unit_instance_id")
        assert source_model_id is not None
        assert source_unit_id is not None
        selections[source_model_id] = FiringDeckWeaponSelection(
            weapon_instance_id=weapon["weapon_instance_id"],
            embarked_unit_instance_id=source_unit_id,
            model_instance_id=source_model_id,
            wargear_id=weapon["wargear_id"],
            weapon_profile=weapon["weapon_profile"],
        )
    assert len(selections) == 11
    leader = next(
        row for row in selections.values() if ":kharn-the-betrayer:" in row.model_instance_id
    )
    bodyguards = tuple(
        row
        for row in selections.values()
        if row.embarked_unit_instance_id == "berzerkers-a:khorne-berzerkers-1"
    )
    assert len(bodyguards) == 10
    assert leader.wargear_id.endswith(":plasma-pistol")
    selection = FiringDeckSelection(
        player_id="player-a",
        battle_round=1,
        transport_unit_instance_id=carrier.unit_instance_id,
        firing_deck_value=2,
        weapon_selections=(leader, bodyguards[0]),
    )
    embarked = tuple(army.unit_by_id(unit_id) for unit_id in cargo.embarked_unit_instance_ids)
    valid = resolve_firing_deck_selection(
        cargo_state=cargo, selection=selection, embarked_units=embarked
    )
    assert valid.is_valid
    assert len(valid.temporary_weapon_profiles) == 2
    assert set(valid.ineligible_unit_instance_ids) == set(cargo.embarked_unit_instance_ids)
    rejected = resolve_firing_deck_selection(
        cargo_state=cargo,
        selection=replace(
            selection, weapon_selections=(*selection.weapon_selections, bodyguards[1])
        ),
        embarked_units=embarked,
    )
    assert {violation.violation_code for violation in rejected.violations} == {
        TransportOperationViolationCode.FIRING_DECK_CAPACITY_EXCEEDED,
    }
    state.active_player_id = "player-b"
    assert not _available_firing_deck_weapons(
        state=state,
        transport_unit=carrier,
        army_catalog=catalog,
    )


def test_murderous_charge_uses_completed_charge_scope_on_the_native_formation(
    native_opening_placements: LocalGameSession,
) -> None:
    # Focused context for the modifier after ordinary native setup of this formation.
    # The successful Charge handler has its own tests for emitting this effect.
    session = native_opening_placements.fork()
    state = session.lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    state.active_player_id = "player-a"
    config = session.lifecycle.config
    registry = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    ).runtime_modifier_registry
    unit = rules_unit_view_by_id(
        state=state, unit_instance_id="attached-unit:berzerkers-a:khorne-berzerkers-2"
    )
    sampled_models = (
        unit.model_by_id(unit.character_model_ids(unit.own_models)[0]),
        unit.model_by_id(unit.bodyguard_model_ids(unit.own_models)[0]),
    )
    before_charge = tuple(
        WeaponProfileModifierContext(
            state=state,
            source_phase=BattlePhase.FIGHT,
            attacking_unit_instance_id=attacking_id,
            attacker_model_instance_id=model.model_instance_id,
            target_unit_instance_id="berzerkers-b:angron",
            weapon_profile=profile,
        )
        for model in sampled_models
        for attacking_id in (
            unit.unit_instance_id,
            unit.component_unit_id_for_model(model.model_instance_id),
        )
        for wargear in config.army_catalog.wargear
        if wargear.wargear_id in model.wargear_ids
        for profile in wargear.weapon_profiles
    )
    assert len(before_charge) >= 8
    for context in before_charge:
        assert registry.modified_weapon_profile(context).strength == context.weapon_profile.strength

    state.record_persisting_effect(
        PersistingEffect(
            effect_id="berzerkers-proof-completed-charge",
            source_rule_id="core-rules:charge:fights-first",
            owner_player_id="player-a",
            target_unit_instance_ids=(unit.unit_instance_id,),
            started_battle_round=1,
            started_phase=BattlePhase.CHARGE,
            expiration=EffectExpiration.end_turn(battle_round=1, player_id="player-a"),
            effect_payload={"effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND},
        )
    )
    for context in before_charge:
        profile = context.weapon_profile
        modified = registry.modified_weapon_profile(context)
        assert isinstance(profile.strength, CharacteristicValue)
        assert isinstance(modified.strength, CharacteristicValue)
        assert modified.strength.final == profile.strength.final + (
            1 if profile.range_profile.kind is RangeProfileKind.MELEE else 0
        )


@pytest.mark.parametrize(
    ("enemy_x", "reaction_available"), [(16.8, False), (20.0, True), (28.0, False)]
)
def test_loping_speed_uses_native_reactive_move_source_and_distance(
    native_opening_placements: LocalGameSession,
    enemy_x: float,
    reaction_available: bool,
) -> None:
    # Focused movement-end hook with constructed endpoints and the exact current catalog.
    session = native_opening_placements.fork()
    state = session.lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    state.active_player_id = "player-b"
    source, opponent = state.army_definitions
    goremongers = source.unit_by_id("berzerkers-a:goremongers")
    enemy = opponent.unit_by_id("berzerkers-b:forgefiend-1")
    assert state.battlefield_state is not None
    battlefield = state.battlefield_state.with_added_unit_placement(
        UnitPlacement(
            source.army_id,
            source.player_id,
            goremongers.unit_instance_id,
            tuple(
                ModelPlacement(
                    source.army_id,
                    source.player_id,
                    goremongers.unit_instance_id,
                    model.model_instance_id,
                    Pose.at(10.0 + 1.35 * (i % 4), 10.0 + 1.4 * (i // 4)),
                )
                for i, model in enumerate(goremongers.own_models)
            ),
        )
    ).with_added_unit_placement(
        UnitPlacement(
            opponent.army_id,
            opponent.player_id,
            enemy.unit_instance_id,
            (
                ModelPlacement(
                    opponent.army_id,
                    opponent.player_id,
                    enemy.unit_instance_id,
                    enemy.own_models[0].model_instance_id,
                    Pose.at(enemy_x, 11.0),
                ),
            ),
        )
    )
    state.replace_battlefield_state(battlefield)
    bundle = build_runtime_content_bundle_for_armies(
        config=session.lifecycle.config, armies=tuple(state.army_definitions)
    )
    hooks = bundle.movement_end_surge_hook_registry.all_bindings()
    source_hook = next(
        hook
        for hook in hooks
        if hook.hook_id == CATALOG_IR_MOVEMENT_END_REACTIVE_NORMAL_MOVE_CONSUMER_ID
    )
    context = MovementEndSurgeContext(
        state=state,
        ruleset_descriptor=session.lifecycle.config.ruleset_descriptor,
        triggering_unit_instance_id=enemy.unit_instance_id,
        triggering_player_id=opponent.player_id,
        reacting_player_id=source.player_id,
        trigger_event_id="berzerkers-loping-speed-test-enemy-moved",
        movement_phase_action="normal_move",
        trigger_event_payload={"unit_instance_id": enemy.unit_instance_id},
    )
    assert not state.normal_move_states
    state.active_player_id = source.player_id
    assert not source_hook.handler(context)
    state.active_player_id = opponent.player_id
    grant = source_hook.handler(context)
    assert bool(grant) is reaction_available
    if reaction_available:
        (reaction,) = grant
        assert reaction.unit_instance_id == goremongers.unit_instance_id
        assert reaction.descriptor_source_rule_id == (
            world_eaters_faction_pack_2026_09.loping_speed_rule_ir().source_id
        )
        assert reaction.distance_spec.dice_expression == DiceExpression(quantity=1, sides=6)

        second_enemy = opponent.unit_by_id("berzerkers-b:forgefiend-2")
        second_placement = UnitPlacement(
            opponent.army_id,
            opponent.player_id,
            second_enemy.unit_instance_id,
            (
                ModelPlacement(
                    opponent.army_id,
                    opponent.player_id,
                    second_enemy.unit_instance_id,
                    second_enemy.own_models[0].model_instance_id,
                    Pose.at(20.0, 17.0),
                ),
            ),
        )
        state.replace_battlefield_state(battlefield.with_added_unit_placement(second_placement))
        second_context = replace(
            context,
            triggering_unit_instance_id=second_enemy.unit_instance_id,
            trigger_event_id="berzerkers-loping-speed-test-second-enemy-moved",
            trigger_event_payload={"unit_instance_id": second_enemy.unit_instance_id},
        )
        assert source_hook.handler(second_context)
        state.record_normal_move_state(
            NormalMoveState(
                source.player_id,
                opponent.player_id,
                state.battle_round,
                BattlePhase.MOVEMENT,
                goremongers.unit_instance_id,
                reaction.descriptor_source_rule_id or reaction.source_id,
                NormalMoveSourceKind.TRIGGERED,
                "constructed:loping-speed-accepted-move",
                "constructed:loping-speed-move-result",
            )
        )
        assert not source_hook.handler(second_context)


def test_development_stratagems_offer_one_current_attached_fight_target(
    development_session: LocalGameSession,
) -> None:
    from warhammer40k_core.engine.stratagems import (
        GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
        StratagemAvailabilityKind,
        StratagemEligibilityContext,
        stratagem_use_options_for_handler_from_index,
    )
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    lifecycle = development_session.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-a"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_id="test-aspire-command-point",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    index = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    ).stratagem_indexes_by_player_id["player-a"]
    source = world_eaters_faction_pack_2026_09
    assert {
        record.definition.stratagem_id
        for record in index.all_records()
        if record.availability_kind is StratagemAvailabilityKind.DETACHMENT
    } == {
        source.APOPLECTIC_FRENZY_STRATAGEM_ID,
        source.ASPIRE_TO_INFAMY_STRATAGEM_ID,
        source.BERZERKERS_WRATH_STRATAGEM_ID,
        source.BLOOD_OFFERING_STRATAGEM_ID,
        source.FRENZIED_RESILIENCE_STRATAGEM_ID,
        source.HACK_AND_SLASH_STRATAGEM_ID,
        source.PUNISH_THE_CRAVEN_STRATAGEM_ID,
        source.SCORN_THE_WITCH_STRATAGEM_ID,
        source.SKULLS_FOR_THE_SKULL_THRONE_STRATAGEM_ID,
    }

    formation_id = "attached-unit:berzerkers-a:exalted-eightbound-1"
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id="player-a",
        trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT,
        timing_window_id="test-aspire-selection",
        trigger_payload={"selected_unit_instance_id": formation_id},
    )
    (option,) = stratagem_use_options_for_handler_from_index(
        state=state, index=index, context=context, handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID
    )
    expected = f"use-stratagem:{source.ASPIRE_TO_INFAMY_STRATAGEM_ID}:target:{formation_id}"
    assert option.option_id == expected
    for excluded in (
        "berzerkers-a:angron",
        "attached-unit:berzerkers-a:khorne-berzerkers-1",
        "attached-unit:berzerkers-a:khorne-berzerkers-2",
        "berzerkers-a:exalted-eightbound-2",
    ):
        assert (
            stratagem_use_options_for_handler_from_index(
                state=state,
                index=index,
                context=replace(context, trigger_payload={"selected_unit_instance_id": excluded}),
                handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            )
            == ()
        )


def test_wrath_of_khorne_fight_grants_are_exclusive_character_only_and_activation_scoped(
    development_session: LocalGameSession,
) -> None:
    # A focused rule kernel on the real muster. This supplies the Fight timing and
    # activation record without playing to combat or claiming that combat is complete.
    session = development_session.fork()
    state = session.lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    state.active_player_id = "player-a"
    config = session.lifecycle.config
    bundle = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    owner = "attached-unit:berzerkers-a:exalted-eightbound-1"
    context = FightUnitSelectedContext(
        state=state,
        player_id="player-a",
        battle_round=1,
        unit_instance_id=owner,
        fight_type=FightTypeKind.NORMAL.value,
        ordering_band=FightOrderingBandKind.REMAINING_COMBATS.value,
        request_id="constructed-wrath-activation",
        result_id="constructed-wrath-activation-result",
    )
    source = world_eaters_faction_pack_2026_09.WRATH_OF_KHORNE_SOURCE_ID
    registry = bundle.fight_unit_selected_grant_hook_registry
    grants = tuple(grant for grant in registry.grants_for(context) if grant.source_id == source)
    assert {grant.label for grant in grants} == {
        "Wrath of Khorne: Cleave 1",
        "Wrath of Khorne: Improve AP by 1",
    }
    options = fight_unit_selected_grant_options(
        unit_instance_id=owner,
        activation_request_id=context.request_id,
        activation_result_id=context.result_id,
        grants=grants,
    )
    grant_counts: list[int] = []
    for option in options:
        assert isinstance(option.payload, dict)
        selected = option.payload["selected_fight_unit_grants"]
        assert isinstance(selected, list)
        grant_counts.append(len(selected))
    assert sorted(grant_counts) == [0, 1, 1]
    for unit_id in (
        "berzerkers-a:angron",
        "attached-unit:berzerkers-a:khorne-berzerkers-1",
        "attached-unit:berzerkers-a:khorne-berzerkers-2",
        "berzerkers-a:exalted-eightbound-2",
    ):
        assert all(
            grant.source_id != source
            for grant in registry.grants_for(replace(context, unit_instance_id=unit_id))
        )
    selection = FightActivationSelection(
        player_id=context.player_id,
        battle_round=1,
        unit_instance_id=owner,
        ordering_band=FightOrderingBandKind.REMAINING_COMBATS,
        fight_type=FightTypeKind.NORMAL,
        eligibility_reasons=(FightEligibilityKind.CURRENTLY_ENGAGED,),
        request_id=context.request_id,
        result_id=context.result_id,
    )
    original_fight = FightPhaseState.start(
        battle_round=1,
        active_player_id="player-a",
        policy=config.ruleset_descriptor.fight_policy,
        engaged_at_fight_step_start_unit_ids=(owner,),
        fights_first_registry=FightsFirstRegistry(),
    )
    unit = rules_unit_view_by_id(state=state, unit_instance_id=owner)
    bodyguard = unit.bodyguard_model_ids(unit.own_models)[0]
    leader = unit.character_model_ids(unit.own_models)[0]

    for grant in grants:
        state.fight_phase_state = original_fight.with_active_activation(selection)
        result = DecisionResult(
            request_id="constructed-wrath-choice",
            result_id=grant.hook_id,
            decision_type=SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE,
            actor_id="player-a",
            selected_option_id=grant.hook_id,
            payload=None,
        )
        effects = record_fight_unit_selected_grant_effects(
            state=state,
            decisions=DecisionController(),
            result=result,
            activation=selection,
            grant=grant,
        )
        assert len(effects) == 1
        for model_id in (bodyguard, leader):
            model = unit.model_by_id(model_id)
            (base,) = tuple(
                profile
                for wargear in config.army_catalog.wargear
                if wargear.wargear_id in model.wargear_ids
                for profile in wargear.weapon_profiles
            )
            attack = WeaponProfileModifierContext(
                state=state,
                source_phase=BattlePhase.FIGHT,
                attacking_unit_instance_id=owner,
                attacker_model_instance_id=model_id,
                target_unit_instance_id="berzerkers-b:angron",
                weapon_profile=base,
            )
            modified = bundle.runtime_modifier_registry.modified_weapon_profile(attack)
            assert (WeaponKeyword.CLEAVE in modified.keywords) == (
                model_id == leader and grant.hook_id.endswith(":cleave")
            )
            assert modified.armor_penetration.final == base.armor_penetration.final - (
                model_id == leader and grant.hook_id.endswith(":ap")
            )
        state.fight_phase_state = original_fight.with_active_activation(
            replace(selection, result_id="constructed-another-fight")
        )
        modified = bundle.runtime_modifier_registry.modified_weapon_profile(attack)
        assert WeaponKeyword.CLEAVE not in modified.keywords
        assert modified.armor_penetration == attack.weapon_profile.armor_penetration
        state.persisting_effects.remove(effects[0])


def test_reborn_in_blood_enters_deep_strike_and_preserves_wrath_of_khorne(
    development_session: LocalGameSession,
) -> None:
    # Focus the real roster and source catalog on one authenticated death and
    # the ensuing round start. The untouched mission remains Purge the Foe.
    lifecycle = development_session.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    state.active_player_id = "player-b"
    state.private_rng_seed = f"{6:064x}"
    army = next(army for army in state.army_definitions if army.player_id == "player-a")
    angron = army.unit_by_id("berzerkers-a:angron")
    (model,) = angron.own_models
    battlefield = state.battlefield_state
    assert battlefield is not None
    state.replace_battlefield_state(
        battlefield.with_added_unit_placement(
            UnitPlacement(
                army.army_id,
                army.player_id,
                angron.unit_instance_id,
                (
                    ModelPlacement(
                        army.army_id,
                        army.player_id,
                        angron.unit_instance_id,
                        model.model_instance_id,
                        Pose.at(3.5, 40.5),
                    ),
                ),
            )
        )
    )
    state.record_persisting_effect(
        PersistingEffect(
            effect_id="reborn-test-destruction-effect",
            source_rule_id="reborn-test-destruction",
            owner_player_id="player-b",
            target_unit_instance_ids=(angron.unit_instance_id,),
            started_battle_round=1,
            started_phase=BattlePhaseKind.FIGHT,
            expiration=EffectExpiration.end_battle_round(battle_round=1),
            effect_payload={"effect_kind": "test_destruction"},
        )
    )
    decisions = DecisionController(event_log=EventLog())
    state.clear_model_destruction_reaction_sources(model_instance_id=model.model_instance_id)
    destroyed = destroy_model_with_rule_reactions(
        state=state,
        decisions=decisions,
        model_instance_id=model.model_instance_id,
        rules_unit_instance_id=angron.unit_instance_id,
        destroying_player_id="player-b",
        source_rule_id="reborn-test-destruction",
        source_effect_ids=("reborn-test-destruction-effect",),
        source_phase=BattlePhase.FIGHT,
        source_step="reborn-test-setup",
        source_result_id="reborn-test-destruction-result",
        completion_event_type="reborn_test_destruction_completed",
        completion_event_payload={},
    )
    assert destroyed.status is None
    assert model_by_id(state=state, model_instance_id=model.model_instance_id).wounds_remaining == 0
    state.battle_round = 2
    state.battle_phase_index = 0
    state.active_player_id = "player-a"

    round_context = BattleRoundStartRequestContext(state=state, decisions=decisions)
    request = round_sequencing.request_for(round_context, player_id="player-a")
    assert request is not None
    assert isinstance(request.payload, dict)
    assert request.payload["dice_values"] == [6, 1, 5, 5, 2, 6, 2, 6]
    assert any(
        ability.source_id == world_eaters_faction_pack_2026_09.REBORN_IN_BLOOD_SOURCE_ID
        for ability in angron.datasheet_abilities
    )
    assert state.battlefield_state is not None
    assert model.model_instance_id in state.battlefield_state.removed_model_ids
    assert any(
        cause.model_instance_id == model.model_instance_id
        and cause.model_destroyed_event is not None
        for cause in state.model_destruction_cause_authorities
    )
    reborn = request.option_by_id(reborn_in_blood.OPTION_ID)
    assert isinstance(reborn.payload, dict)
    assert reborn.payload["selected_blessing_ids"] == []
    selection = reborn.payload["reborn_in_blood"]
    assert isinstance(selection, dict)
    assert selection["spent_dice_indices"] == [0, 5, 7]
    assert (
        reborn_in_blood.selection_option(
            state=state,
            army=next(a for a in state.army_definitions if a.player_id == "player-a"),
            dice_values=(6, 1, 2, 6, 3, 4, 5, 5),
            no_blessing=request.option_by_id("world_eaters:blessings:none"),
        )
        is None
    )
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        request=request, selected_option_id=reborn.option_id, result_id="reborn-test-return"
    )
    decisions.submit_result(result)
    assert army_rule.apply_blessings_selection_result(
        BattleRoundStartResultContext(
            state=state,
            decisions=decisions,
            request=request,
            result=result,
        )
    )
    assert army_rule.active_blessings_for_player(state, player_id="player-a") == ()
    restored = model_by_id(state=state, model_instance_id=model.model_instance_id)
    assert restored.wounds_remaining == 8
    assert state.battlefield_state is not None
    assert state.battlefield_state.model_placement_or_none(model.model_instance_id) is None
    assert model.model_instance_id not in state.battlefield_state.removed_model_ids
    reserve = state.reserve_state_for_unit(angron.unit_instance_id)
    assert reserve is not None
    assert reserve.reserve_kind is ReserveKind.DEEP_STRIKE
    assert reserve.arrival_is_required_at(battle_round=2, phase=BattlePhase.MOVEMENT)
    assert not reserve.arrival_is_eligible_at(battle_round=2, phase=BattlePhase.COMMAND)
    assert not reserve.arrival_is_eligible_at(battle_round=3, phase=BattlePhase.MOVEMENT)
    validate_primary_reserve_entry_lifecycle_integrity(
        state=state,
        event_records=decisions.event_log.records,
        decision_records=decisions.records,
        stratagem_indexes_by_player_id=None,
    )
    (restoration,) = model_restoration_events_for_event_log_interval(
        state=state,
        event_log=decisions.event_log,
        start_order_exclusive=-1,
        decision_records=decisions.records,
    )
    assert restoration[2] == (model.model_instance_id,)
    events = decisions.event_log.records
    return_event = next(
        event for event in events if event.event_type == RESERVE_RESTORATION_EVENT_TYPE
    )
    assert isinstance(return_event.payload, dict)
    forged = replace(return_event, payload={**return_event.payload, "wounds_remaining": 9})
    with pytest.raises(GameLifecycleError, match="return event drifted"):
        reborn_in_blood.validated_primary_reserve_entry_occurrences(
            state=state,
            event_records=tuple(forged if event == return_event else event for event in events),
            decision_records=decisions.records,
            event_index_by_id={event.event_id: i for i, event in enumerate(events)},
        )

    board = state.battlefield_state
    assert board is not None
    mission = state.mission_setup
    assert mission is not None
    arrival = resolve_reserve_arrival(
        scenario=BattlefieldScenario(tuple(state.army_definitions), board),
        ruleset_descriptor=lifecycle.config.ruleset_descriptor,
        reserve_state=reserve,
        attempted_placement=UnitPlacement(
            army.army_id,
            army.player_id,
            angron.unit_instance_id,
            (
                ModelPlacement(
                    army.army_id,
                    army.player_id,
                    angron.unit_instance_id,
                    model.model_instance_id,
                    Pose.at(3.5, 40.5),
                ),
            ),
        ),
        battle_round=2,
        placement_kind=BattlefieldPlacementKind.DEEP_STRIKE,
        battlefield_width_inches=board.battlefield_width_inches,
        battlefield_depth_inches=board.battlefield_depth_inches,
        terrain_features=board.terrain_features,
        objective_markers=tuple(
            marker.to_objective_marker() for marker in mission.objective_markers
        ),
    )
    assert arrival.is_valid, arrival.violations
    arrived = arrival.arrived_reserve_state()
    assert arrived.status is ReserveStatus.ARRIVED
    after_arrival = apply_reinforcement_placement_to_battlefield(
        battlefield_state=board, placement=arrival
    )
    assert after_arrival.placed_model_ids().count(model.model_instance_id) == 1
    state.replace_reserve_state(arrived)
    state.replace_battlefield_state(after_arrival)

    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    bundle = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    )
    context = FightUnitSelectedContext(
        state=state,
        player_id="player-a",
        battle_round=2,
        unit_instance_id="attached-unit:berzerkers-a:exalted-eightbound-1",
        fight_type=FightTypeKind.NORMAL.value,
        ordering_band=FightOrderingBandKind.REMAINING_COMBATS.value,
        request_id="reborn-test-slaughterbound",
        result_id="reborn-test-slaughterbound-result",
    )
    assert {
        grant.label
        for grant in bundle.fight_unit_selected_grant_hook_registry.grants_for(context)
        if grant.source_id == world_eaters_faction_pack_2026_09.WRATH_OF_KHORNE_SOURCE_ID
    } == {
        "Wrath of Khorne: Cleave 1",
        "Wrath of Khorne: Improve AP by 1",
    }


def test_rend_and_tear_follows_the_source_unit_and_its_attached_leader(
    development_session: LocalGameSession,
) -> None:
    lifecycle = development_session.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    registry = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    ).runtime_modifier_registry
    group = rules_unit_view_by_id(
        state=state, unit_instance_id="attached-unit:berzerkers-a:exalted-eightbound-1"
    )
    independent = rules_unit_view_by_id(
        state=state, unit_instance_id="berzerkers-a:exalted-eightbound-2"
    )
    other = rules_unit_view_by_id(state=state, unit_instance_id="berzerkers-a:eightbound-1")
    source_id = world_eaters_faction_pack_2026_09.rend_and_tear_rule_ir().source_id
    army = next(army for army in state.army_definitions if army.player_id == "player-a")
    board = state.battlefield_state
    assert board is not None
    for rules_unit, (x, y) in zip(
        (group, independent, other), ((2.4, 54.8), (15.0, 48.0), (2.4, 35.8)), strict=True
    ):
        rank = 0
        for component in rules_unit.components:
            placements: list[ModelPlacement] = []
            for model in component.unit.own_models:
                placements.append(
                    ModelPlacement(
                        army.army_id,
                        army.player_id,
                        component.unit.unit_instance_id,
                        model.model_instance_id,
                        Pose.at(x + 1.85 * (rank % 3), y + 1.85 * (rank // 3)),
                    )
                )
                rank += 1
            board = board.with_added_unit_placement(
                UnitPlacement(
                    army.army_id,
                    army.player_id,
                    component.unit.unit_instance_id,
                    tuple(placements),
                )
            )
    state.replace_battlefield_state(board)
    for rules_unit in (group, independent, other):
        for model in rules_unit.own_models:
            (profile,) = (
                profile
                for equipment in lifecycle.config.army_catalog.wargear
                if equipment.wargear_id in model.wargear_ids
                for profile in equipment.weapon_profiles
            )
            original_damage = profile.damage_profile.fixed_damage
            assert original_damage is not None
            for target, eligible in (
                ("berzerkers-b:angron", True),
                ("berzerkers-b:chaos-rhino", True),
                ("berzerkers-b:goremongers", False),
            ):
                modified = registry.modified_weapon_profile(
                    WeaponProfileModifierContext(
                        state=state,
                        source_phase=BattlePhase.FIGHT,
                        attacking_unit_instance_id=rules_unit.unit_instance_id,
                        attacker_model_instance_id=model.model_instance_id,
                        target_unit_instance_id=target,
                        weapon_profile=profile,
                    )
                )
                applies = eligible and rules_unit is not other
                assert modified.damage_profile.fixed_damage == original_damage + int(applies)
                assert (source_id in modified.source_ids) == applies

    for model in army.unit_by_id("berzerkers-a:exalted-eightbound-1").own_models:
        destroy_model_by_rule(state=state, model_instance_id=model.model_instance_id)
    (leader,) = army.unit_by_id("berzerkers-a:slaughterbound").own_models
    (leader_profile,) = (
        profile
        for equipment in lifecycle.config.army_catalog.wargear
        if equipment.wargear_id in leader.wargear_ids
        for profile in equipment.weapon_profiles
    )
    no_source = registry.modified_weapon_profile(
        WeaponProfileModifierContext(
            state=state,
            source_phase=BattlePhase.FIGHT,
            attacking_unit_instance_id="berzerkers-a:slaughterbound",
            attacker_model_instance_id=leader.model_instance_id,
            target_unit_instance_id="berzerkers-b:angron",
            weapon_profile=leader_profile,
        )
    )
    assert no_source.damage_profile == leader_profile.damage_profile
    assert source_id not in no_source.source_ids


def test_blood_surge_requires_an_attack_casualty_and_surviving_source(
    native_opening_placements: LocalGameSession,
) -> None:
    lifecycle = native_opening_placements.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.active_player_id = "player-b"
    registry = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    ).shooting_end_surge_hook_registry
    source_id = world_eaters_faction_pack_2026_09.blood_surge_rule_ir().source_id
    attached = "attached-unit:berzerkers-a:khorne-berzerkers-2"
    context = ShootingEndSurgeContext(
        state=state,
        shooting_unit_instance_id="berzerkers-b:chaos-rhino",
        shooting_player_id="player-b",
        reacting_player_id="player-a",
        trigger_event_id="native-surge-source-contract",
        hit_target_unit_instance_ids=(attached,),
    )
    assert registry.grants_for(context) == ()
    casualty = replace(context, casualty_target_unit_instance_ids=(attached,))
    (grant,) = registry.grants_for(casualty)
    assert grant.source_id == source_id
    assert grant.unit_instance_id == attached
    assert grant.max_distance_bonus_inches == 2
    assert grant.independent_unit_reaction
    assert (
        registry.grants_for(
            replace(casualty, casualty_target_unit_instance_ids=("berzerkers-a:chaos-rhino",))
        )
        == ()
    )


def test_wrathful_presence_binds_one_mode_and_rerolls_at_most_six_existing_dice(
    native_opening_placements: LocalGameSession,
) -> None:
    lifecycle = native_opening_placements.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = 0
    state.active_player_id = "player-a"
    army = next(army for army in state.army_definitions if army.player_id == "player-a")
    angron = army.unit_by_id("berzerkers-a:angron")
    (model,) = angron.own_models
    state.replace_battlefield_state(
        state.battlefield_state.with_added_unit_placement(
            UnitPlacement(
                army.army_id,
                army.player_id,
                angron.unit_instance_id,
                (
                    ModelPlacement(
                        army.army_id,
                        army.player_id,
                        angron.unit_instance_id,
                        model.model_instance_id,
                        Pose.at(3.5, 48.0),
                    ),
                ),
            )
        )
    )
    decisions = DecisionController(event_log=EventLog())
    context = BattleRoundStartRequestContext(state=state, decisions=decisions)
    source = world_eaters_faction_pack_2026_09

    def next_request() -> DecisionRequest:
        request = round_sequencing.request_for(context, player_id=army.player_id)
        assert request is not None
        return request

    def submit(request: DecisionRequest, option_id: str) -> None:
        decisions.request_decision(request)
        result = DecisionResult.for_request(
            request=request,
            selected_option_id=option_id,
            result_id=f"wrathful:{request.request_id}",
        )
        decisions.submit_result(result)
        assert army_rule.apply_blessings_selection_result(
            BattleRoundStartResultContext(
                state=state,
                decisions=decisions,
                request=request,
                result=result,
            )
        )

    choice = next_request()
    assert {option.option_id for option in choice.options} == set(source.WRATHFUL_PRESENCE_MODES)
    submit(choice, source.BLOOD_GODS_FAVOUR_MODE)
    assert wrathful_presence.available_source(state, army=army) is None
    assert (
        wrathful_presence.placed_mode_source(
            state, player_id=army.player_id, mode_id=source.DRIVEN_BY_ULTIMATE_RAGE_MODE
        )
        is None
    )
    first = next_request()
    assert isinstance(first.payload, dict)
    assert first.payload["submission_kind"] == blessings_reroll.SUBMISSION_KIND
    roll_id = first.payload["roll_id"]
    assert isinstance(roll_id, str)
    initial = latest_roll_state(decisions=decisions, roll_id=roll_id)
    submit(first, "add-die-0")
    for index in range(1, 6):
        pending = next_request()
        assert f"add-die-{index - 1}" not in {option.option_id for option in pending.options}
        submit(pending, f"add-die-{index}")
    final = next_request()
    assert tuple(option.option_id for option in final.options) == ("finish",)
    assert latest_roll_state(decisions=decisions, roll_id=roll_id) == initial
    submit(final, "finish")
    updated = latest_roll_state(decisions=decisions, roll_id=roll_id)
    assert updated.current_values[6:] == initial.current_values[6:]
    assert updated != initial
    blessings = next_request()
    assert isinstance(blessings.payload, dict)
    assert blessings.payload["dice_values"] == list(updated.current_values)
    assert sum(event.event_type == "dice_rolled" for event in decisions.event_log.records) == 2
    submit(blessings, "world_eaters:blessings:none")
    assert round_sequencing.request_for(context, player_id=army.player_id) is None
    state.battle_round = 2
    assert wrathful_presence.available_source(state, army=army) is not None

    submit(next_request(), source.DRIVEN_BY_ULTIMATE_RAGE_MODE)
    registry = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    ).runtime_modifier_registry
    rhino = army.unit_by_id("berzerkers-a:chaos-rhino")
    (rhino_model,) = rhino.own_models
    profiles = tuple(
        profile
        for item in lifecycle.config.army_catalog.wargear
        if item.wargear_id in rhino_model.wargear_ids
        for profile in item.weapon_profiles
    )
    melee = next(p for p in profiles if p.range_profile.kind is RangeProfileKind.MELEE)
    ranged = next(p for p in profiles if p.range_profile.kind is RangeProfileKind.DISTANCE)
    attack_context = AttackRerollPermissionContext(
        state=state,
        player_id=army.player_id,
        attacking_unit_instance_id=rhino.unit_instance_id,
        attacker_model_instance_id=rhino_model.model_instance_id,
        target_unit_instance_id="berzerkers-b:chaos-rhino",
        source_phase=BattlePhase.FIGHT,
        roll_type="attack_sequence.hit",
        timing_window="attack_sequence.hit",
        weapon_profile=melee,
    )
    for kind in ("hit", "wound"):
        roll_type = f"attack_sequence.{kind}"
        (permission,) = registry.attack_reroll_permission_contexts(
            replace(attack_context, roll_type=roll_type, timing_window=roll_type)
        )
        assert isinstance(permission.source_payload, dict)
        assert permission.source_payload[f"conditional_{kind}_reroll"] == {
            "reroll_unmodified_values": [1],
        }
    assert (
        registry.attack_reroll_permission_contexts(
            replace(attack_context, source_phase=BattlePhase.SHOOTING, weapon_profile=ranged)
        )
        == ()
    )
    assert state.battlefield_state is not None
    board = state.battlefield_state
    rhino_placement = board.unit_placement_by_id(rhino.unit_instance_id)
    (placed,) = rhino_placement.model_placements
    state.replace_battlefield_state(
        board.with_unit_placement(
            rhino_placement.with_model_placements((placed.with_pose(Pose.at(25, 40.5)),))
        )
    )
    assert registry.attack_reroll_permission_contexts(attack_context) == ()


def _place_rule_test_unit(
    state: GameState, *, unit_id: str, positions: tuple[tuple[float, float], ...]
) -> None:
    board = state.battlefield_state
    assert board is not None
    owner = next(
        army
        for army in state.army_definitions
        if any(unit.unit_instance_id == unit_id for unit in army.units)
    )
    unit = owner.unit_by_id(unit_id)
    placements = tuple(
        ModelPlacement(
            owner.army_id, owner.player_id, unit_id, model.model_instance_id, Pose.at(*position)
        )
        for model, position in zip(unit.own_models, positions, strict=True)
    )
    placement = UnitPlacement(owner.army_id, owner.player_id, unit_id, placements)
    if any(
        existing.unit_instance_id == unit_id
        for placed in board.placed_armies
        for existing in placed.unit_placements
    ):
        state.replace_battlefield_state(board.with_unit_placement(placement))
    else:
        state.replace_battlefield_state(board.with_added_unit_placement(placement))


def test_bloody_stampede_targets_the_physical_bearer_and_has_one_tiered_d6(
    development_session: LocalGameSession,
) -> None:
    from warhammer40k_core.engine.phase import LifecycleStatus
    from warhammer40k_core.engine.physical_engagement import (
        current_physically_engaged_enemy_rules_unit_ids,
    )
    from warhammer40k_core.engine.unit_move_completed_hooks import (
        MoveCompletedDamageTiers,
        UnitMoveCompletedContext,
    )

    lifecycle = development_session.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.CHARGE)
    state.active_player_id = "player-a"
    state.battle_round = 1
    leader_id = "berzerkers-a:lord-invocatus"
    guard_id = "berzerkers-a:khorne-berzerkers-2"
    formation_id = f"attached-unit:{guard_id}"
    bearer_target = "berzerkers-b:eightbound-1"
    bodyguard_target = "berzerkers-b:goremongers"
    _place_rule_test_unit(state, unit_id=leader_id, positions=((20, 20),))
    _place_rule_test_unit(
        state,
        unit_id=guard_id,
        positions=tuple((16.6 + 1.7 * (i % 5), 22.7 + 1.7 * (i // 5)) for i in range(10)),
    )
    _place_rule_test_unit(
        state, unit_id=bearer_target, positions=((23.6, 20), (25.4, 20), (27.2, 20))
    )
    _place_rule_test_unit(
        state,
        unit_id=bodyguard_target,
        positions=tuple((16.6 + 1.4 * (i % 4), 27 + 1.4 * (i // 4)) for i in range(8)),
    )
    assert set(
        current_physically_engaged_enemy_rules_unit_ids(state=state, unit_instance_id=formation_id)
    ) == {bearer_target, bodyguard_target}
    (leader_model,) = state.army_definitions[0].unit_by_id(leader_id).own_models
    bundle = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    )
    decisions = DecisionController()
    context = UnitMoveCompletedContext(
        state=state,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        runtime_modifier_registry=bundle.runtime_modifier_registry,
        completed_phase=BattlePhase.CHARGE,
        trigger_event_id="test-physical-charge-edge",
        trigger_event_payload={},
        triggering_unit_instance_id=formation_id,
        triggering_player_id="player-a",
        movement_action="charge_move",
        decisions=decisions,
    )
    (hook,) = (
        binding
        for binding in bundle.unit_move_completed_mortal_wound_hook_registry.all_bindings()
        if binding.hook_id == "catalog-ir:unit-move-completed-mortal-wounds"
    )
    assert hook.candidate_handler is not None
    (candidate,) = hook.candidate_handler(context)
    status = candidate.activate()
    assert isinstance(status, LifecycleStatus)
    assert status.decision_request is not None
    request = status.decision_request
    assert isinstance(request.payload, dict)
    assert request.payload["roll_model_instance_ids"] == [leader_model.model_instance_id]
    assert request.payload["engagement_range_source_model_id"] == leader_model.model_instance_id
    assert request.payload["available_target_unit_instance_ids"] == [bearer_target]
    assert request.payload["mortal_wounds_expression"] == ["1", "1", "D3", "D3", "D3+3"]
    assert len(request.options) == 1

    board = state.battlefield_state
    assert board is not None
    state.replace_battlefield_state(board.without_unit_placement(leader_id))
    assert hook.candidate_handler(context) == ()

    d3 = DiceExpression(1, 3)
    d3_plus_three = DiceExpression(1, 3, modifier=3)
    outcomes = (1, 1, d3, d3, d3_plus_three)
    tiers = MoveCompletedDamageTiers(outcomes)
    assert tuple(tiers.expression_for_success(face) for face in range(2, 7)) == outcomes


def test_legendary_killer_and_beacons_use_the_native_melee_modifier_scopes(
    development_session: LocalGameSession,
) -> None:
    lifecycle = development_session.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    state.active_player_id = "player-a"
    kharn_id = "berzerkers-a:kharn-the-betrayer"
    bodyguard_id = "berzerkers-a:khorne-berzerkers-1"
    formation_id = f"attached-unit:{bodyguard_id}"
    target_id = "berzerkers-b:goremongers"
    state.remove_transport_cargo_state("berzerkers-a:chaos-rhino")
    _place_rule_test_unit(state, unit_id=kharn_id, positions=((19, 25),))
    _place_rule_test_unit(
        state,
        unit_id=bodyguard_id,
        positions=tuple((16.5 + 1.7 * (i % 5), 27 + 1.7 * (i // 5)) for i in range(10)),
    )
    for suffix, x in ((1, 12.5), (2, 25.5)):
        _place_rule_test_unit(
            state,
            unit_id=f"berzerkers-a:eightbound-{suffix}",
            positions=tuple((x, 24.0 + 1.8 * i) for i in range(3)),
        )
    _place_rule_test_unit(
        state,
        unit_id=target_id,
        positions=tuple((33 + 1.5 * (i % 4), 25 + 1.5 * (i // 4)) for i in range(8)),
    )
    bundle = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    )
    modifiers = bundle.runtime_modifier_registry
    group = rules_unit_view_by_id(state=state, unit_instance_id=formation_id)
    kharn = group.component_unit_for_model(
        next(
            model.model_instance_id
            for model in group.own_models
            if model.model_instance_id.startswith(kharn_id + ":")
        )
    )
    (leader,) = kharn.own_models
    guard = next(
        model
        for model in group.own_models
        if model.model_instance_id.startswith(bodyguard_id + ":")
    )

    def check_rerolls(model: ModelInstance) -> RerollPermission:
        permissions: dict[str, RerollPermission] = {}
        profiles = tuple(
            profile
            for item in lifecycle.config.army_catalog.wargear
            if item.wargear_id in model.wargear_ids
            for profile in item.weapon_profiles
        )
        melee = next(
            profile for profile in profiles if profile.range_profile.kind is RangeProfileKind.MELEE
        )
        pistol = next(
            profile
            for profile in profiles
            if profile.range_profile.kind is RangeProfileKind.DISTANCE
        )
        for roll in ("hit", "wound"):
            kind = f"attack_sequence.{roll}"
            context = AttackRerollPermissionContext(
                state=state,
                player_id="player-a",
                attacking_unit_instance_id=formation_id,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id=target_id,
                source_phase=BattlePhase.FIGHT,
                roll_type=kind,
                timing_window=kind,
                weapon_profile=melee,
            )
            (permission,) = modifiers.attack_reroll_permission_contexts(context)
            assert permission.permission.mandatory
            permissions[roll] = permission.permission
            assert isinstance(permission.source_payload, dict)
            assert permission.source_payload[f"conditional_{roll}_reroll"] == {
                "reroll_unmodified_values": [1],
            }
            assert (
                modifiers.attack_reroll_permission_contexts(
                    replace(context, source_phase=BattlePhase.SHOOTING, weapon_profile=pistol)
                )
                == ()
            )

        return permissions["hit"]

    hit_reroll = check_rerolls(leader)
    check_rerolls(guard)
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_id="legendary-killer-command-control",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    command_points = state.command_point_total("player-a")
    use_records = tuple(state.stratagem_use_records)
    decisions = DecisionController()
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    roll = manager.roll_fixed(
        DiceRollSpec(
            DiceExpression(1, 6),
            reason="Legendary Killer test Hit",
            roll_type="attack_sequence.hit",
            actor_id="player-a",
        ),
        (1,),
    )
    command_control = DecisionController.from_payload(decisions.to_payload())
    request = manager.build_reroll_request(
        roll, request_id="legendary-required", permission=hit_reroll
    )
    assert tuple(option.option_id for option in request.options) == ("reroll:0",)
    with pytest.raises(DecisionError):
        manager.resolve_reroll(
            roll,
            request=request,
            result=DecisionResult(
                result_id="illegal-decline",
                request_id=request.request_id,
                decision_type=request.decision_type,
                actor_id=request.actor_id,
                selected_option_id="decline",
                payload={"selected_indices": []},
            ),
        )
    updated = manager.resolve_reroll(
        roll,
        request=request,
        result=DecisionResult.for_request(
            result_id="required-reroll", request=request, selected_option_id="reroll:0"
        ),
    )
    assert updated.rerolled_indices() == (0,)
    with pytest.raises(DiceRollSpecError, match="reroll a die twice"):
        manager.build_reroll_request(updated, request_id="legendary-repeat", permission=hit_reroll)

    command_index = eleventh_edition_core_stratagem_index()

    def command_reroll_for(
        roll_state: DiceRollState, controller: DecisionController
    ) -> LifecycleStatus | None:
        return request_command_reroll_if_available(
            state=state,
            decisions=controller,
            roll_state=roll_state,
            affected_unit_instance_id=formation_id,
            source_phase=BattlePhase.FIGHT,
            stratagem_index=command_index,
            stratagem_cost_modifier_registry=None,
            phase_body_status="test-command-reroll",
        )

    assert command_reroll_for(updated, decisions) is None
    assert command_reroll_for(roll, command_control) is not None
    assert state.command_point_total("player-a") == command_points
    assert tuple(state.stratagem_use_records) == use_records
    profile = next(
        profile
        for item in lifecycle.config.army_catalog.wargear
        if item.wargear_id in leader.wargear_ids
        for profile in item.weapon_profiles
        if profile.range_profile.kind is RangeProfileKind.MELEE
    )
    attack = HitRollModifierContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id=formation_id,
        attacker_model_instance_id=leader.model_instance_id,
        target_unit_instance_id=target_id,
        weapon_profile=profile,
    )
    wound = WoundRollModifierContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id=formation_id,
        attacker_model_instance_id=leader.model_instance_id,
        target_unit_instance_id=target_id,
        weapon_profile=profile,
        strength=7,
        toughness=4,
    )
    assert modifiers.hit_roll_modifier(attack) == 1
    assert (
        modifiers.hit_roll_modifier(replace(attack, target_unit_instance_id="berzerkers-b:angron"))
        == 0
    )
    assert (
        modifiers.hit_roll_modifier(
            replace(attack, target_unit_instance_id="berzerkers-b:chaos-rhino")
        )
        == 0
    )
    assert modifiers.wound_roll_modifier(wound) == 0
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    for model in target.own_models[:4]:
        destroy_model_by_rule(state=state, model_instance_id=model.model_instance_id)
    assert modifiers.wound_roll_modifier(wound) == 0
    destroy_model_by_rule(state=state, model_instance_id=target.own_models[4].model_instance_id)
    assert modifiers.wound_roll_modifier(wound) == 1


def test_furious_onslaught_rerolls_only_against_the_nearest_eligible_ranged_target(
    development_session: LocalGameSession,
) -> None:
    lifecycle = development_session.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.active_player_id = "player-a"
    mission = _mission_setup()
    state.mission_setup = mission
    state.replace_battlefield_state(
        replace(
            state.battlefield_state,
            terrain_features=(),
            battlefield_width_inches=mission.battlefield_width_inches,
            battlefield_depth_inches=mission.battlefield_depth_inches,
        )
    )
    firer_id = "berzerkers-a:forgefiend-1"
    near = "berzerkers-b:chaos-rhino"
    far = "berzerkers-b:forgefiend-1"
    _place_rule_test_unit(state, unit_id=firer_id, positions=((5, 29),))
    _place_rule_test_unit(state, unit_id=near, positions=((14, 25),))
    _place_rule_test_unit(state, unit_id=far, positions=((20, 34),))
    modifiers = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    ).runtime_modifier_registry
    (model,) = rules_unit_view_by_id(state=state, unit_instance_id=firer_id).own_models
    profile = next(
        profile
        for item in lifecycle.config.army_catalog.wargear
        if item.wargear_id in model.wargear_ids and item.wargear_id.endswith(":hades-autocannon")
        for profile in item.weapon_profiles
    )
    context = AttackRerollPermissionContext(
        state=state,
        player_id="player-a",
        attacking_unit_instance_id=firer_id,
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id=near,
        source_phase=BattlePhase.SHOOTING,
        roll_type="attack_sequence.hit",
        timing_window="attack_sequence.hit",
        weapon_profile=profile,
        shooting_type=ShootingType.NORMAL,
    )
    (permission,) = modifiers.attack_reroll_permission_contexts(context)
    assert not permission.permission.mandatory
    assert isinstance(permission.source_payload, dict)
    assert "conditional_hit_reroll" not in permission.source_payload
    assert (
        modifiers.attack_reroll_permission_contexts(replace(context, target_unit_instance_id=far))
        == ()
    )
    _place_rule_test_unit(state, unit_id=far, positions=((38, 34),))
    _place_rule_test_unit(state, unit_id=near, positions=((29, 25),))
    assert modifiers.attack_reroll_permission_contexts(context) == ()


def test_berzerker_and_jakhal_icons_add_two_dice_only_after_unit_destruction(
    development_session: LocalGameSession,
) -> None:
    lifecycle = development_session.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    state.active_player_id = "player-a"
    state.remove_transport_cargo_state("berzerkers-a:chaos-rhino")
    berzerkers = "berzerkers-a:khorne-berzerkers-1"
    jakhals = "berzerkers-a:jakhals"
    kharn = "berzerkers-a:kharn-the-betrayer"
    _place_rule_test_unit(state, unit_id=kharn, positions=((8, 25),))
    for unit_id, origin, count in (
        (berzerkers, 6, 10),
        (jakhals, 16, 10),
        ("berzerkers-b:goremongers", 26, 8),
        ("berzerkers-b:eightbound-1", 36, 3),
    ):
        _place_rule_test_unit(
            state,
            unit_id=unit_id,
            positions=tuple((origin + 1.8 * (i % 5), 27 + 1.8 * (i // 5)) for i in range(count)),
        )
    decisions = DecisionController()
    victims = rules_unit_view_by_id(state=state, unit_instance_id="berzerkers-b:goremongers")
    second = rules_unit_view_by_id(state=state, unit_instance_id="berzerkers-b:eightbound-1")
    (kharn_model,) = (
        rules_unit_view_by_id(state=state, unit_instance_id=f"attached-unit:{berzerkers}")
        .component_unit_for_model(
            next(
                model.model_instance_id
                for model in rules_unit_view_by_id(state=state, unit_instance_id=kharn).own_models
                if model.model_instance_id.startswith(kharn + ":")
            )
        )
        .own_models
    )
    jakhal_model = rules_unit_view_by_id(state=state, unit_instance_id=jakhals).own_models[0]

    def points() -> int:
        return army_rule.bloodshed_points_available(
            state, event_log=decisions.event_log, player_id="player-a"
        )

    for index, model in enumerate(victims.own_models):
        destroy_rule_model_for_fixture(
            state=state,
            decisions=decisions,
            model_id=model.model_instance_id,
            destroying_player_id="player-a",
            source_unit_id=f"attached-unit:{berzerkers}",
            source_model_id=kharn_model.model_instance_id,
        )
        assert points() == int(index == len(victims.own_models) - 1)
    for index, model in enumerate(second.own_models):
        destroy_rule_model_for_fixture(
            state=state,
            decisions=decisions,
            model_id=model.model_instance_id,
            destroying_player_id="player-a",
            source_unit_id=jakhals,
            source_model_id=jakhal_model.model_instance_id,
        )
        assert points() == 1 + int(index == len(second.own_models) - 1)

    state.battle_round = 2
    state.battle_phase_index = 0
    context = BattleRoundStartRequestContext(state=state, decisions=decisions)

    def choose(request: DecisionRequest, option_id: str) -> None:
        decisions.request_decision(request)
        result = DecisionResult.for_request(
            request=request, selected_option_id=option_id, result_id=f"icons:{request.request_id}"
        )
        decisions.submit_result(result)
        assert army_rule.apply_blessings_selection_result(
            BattleRoundStartResultContext(
                state=state, decisions=decisions, request=request, result=result
            )
        )

    mode = round_sequencing.request_for(context, player_id="player-a")
    assert mode is not None
    choose(mode, world_eaters_faction_pack_2026_09.DRIVEN_BY_ULTIMATE_RAGE_MODE)
    blessings = round_sequencing.request_for(context, player_id="player-a")
    assert blessings is not None
    assert isinstance(blessings.payload, dict)
    dice_values = blessings.payload["dice_values"]
    assert isinstance(dice_values, list)
    assert len(dice_values) == 10
    assert blessings.payload["bloodshed_points_spent"] == 2
    choose(blessings, "world_eaters:blessings:none")
    assert points() == 0


def test_lord_of_the_eightbound_enables_deep_strike_in_native_reserve_setup(
    development_session: LocalGameSession,
) -> None:
    session = development_session.fork()
    state = session.lifecycle.state
    assert state is not None
    formation_id = "attached-unit:berzerkers-a:exalted-eightbound-1"
    view = rules_unit_view_by_id(state=state, unit_instance_id=formation_id)
    (leader,) = (component.unit for component in view.components if component.role == "leader")
    (bodyguard,) = (
        component.unit for component in view.components if component.role == "bodyguard"
    )
    assert unit_has_deep_strike(leader)
    (scout,) = scouts_ability_descriptors_for_unit(leader)
    assert scouts_distance_inches_from_descriptor(scout) == 6.0
    assert unit_has_deep_strike(bodyguard)
    assert scouts_ability_descriptors_for_unit(bodyguard) == ()
    simple = rules_unit_view_by_id(state=state, unit_instance_id="berzerkers-a:eightbound-1")
    assert not unit_has_deep_strike(simple.components[0].unit)
    for i in range(8):
        request = session.advance_until_decision_or_terminal().decision_request
        assert request is not None
        if request.decision_type == "select_secondary_missions":
            option_id = "fixed:assassination:bring_it_down"
        else:
            assert request.decision_type == "select_reserve_declaration"
            if request.actor_id == "player-a":
                option_id = f"declare_deep_strike:{formation_id}"
                assert option_id in {option.option_id for option in request.options}
            else:
                option_id = "complete_reserve_declarations"
        status = session.submit_option(
            request_id=request.request_id,
            result_id=f"lord-of-eightbound-native:{i}",
            option_id=option_id,
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
        if option_id == f"declare_deep_strike:{formation_id}":
            break
    else:
        pytest.fail("No native Deep Strike prompt for the submitted Slaughterbound formation.")
    reserve = state.reserve_state_for_unit(formation_id)
    assert reserve is not None
    assert reserve.reserve_kind is ReserveKind.DEEP_STRIKE
    assert reserve.status is ReserveStatus.IN_RESERVES


def test_fire_riders_grant_only_the_living_leaders_formation_deep_strike(
    development_session: LocalGameSession,
) -> None:
    from warhammer40k_core.core.ruleset_descriptor import MovementMode
    from warhammer40k_core.engine.movement_legality import MovementCapabilitySet
    from warhammer40k_core.engine.while_leading_rule_effects import (
        leading_movement_permissions,
        rules_unit_has_deep_strike,
    )

    session = development_session.fork()
    state = session.lifecycle.state
    assert state is not None
    formation_id = "attached-unit:berzerkers-a:khorne-berzerkers-2"
    view = rules_unit_view_by_id(state=state, unit_instance_id=formation_id)
    kharn = rules_unit_view_by_id(state=state, unit_instance_id="berzerkers-a:kharn-the-betrayer")
    assert rules_unit_has_deep_strike(view)
    assert not rules_unit_has_deep_strike(kharn)
    permissions = leading_movement_permissions(view, phase=BattlePhaseKind.MOVEMENT)
    assert leading_movement_permissions(kharn, phase=BattlePhaseKind.MOVEMENT) == ()
    for mode in (
        MovementMode.NORMAL,
        MovementMode.ADVANCE,
        MovementMode.FALL_BACK,
        MovementMode.CHARGE,
    ):
        capabilities = MovementCapabilitySet.from_keywords(
            ("MOUNTED",),
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            movement_mode=mode,
            unit_persisting_effects=permissions,
            owner_player_id="player-a",
        )
        assert capabilities.can_move_through_friendly_models
        assert capabilities.can_move_through_enemy_models
        assert capabilities.can_move_through_terrain
        assert capabilities.desperate_escape_tests_auto_passed is (mode is not MovementMode.CHARGE)

    for index in range(9):
        request = session.advance_until_decision_or_terminal().decision_request
        assert request is not None
        if request.decision_type == "select_secondary_missions":
            option = "fixed:assassination:bring_it_down"
        else:
            assert request.decision_type == "select_reserve_declaration"
            option = f"declare_deep_strike:{formation_id}"
            assert option in {row.option_id for row in request.options}
        status = session.submit_option(
            request_id=request.request_id,
            result_id=f"fire-riders-native:{index}",
            option_id=option,
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID
        if option.startswith("declare_deep_strike:"):
            break
    reserve = state.reserve_state_for_unit(formation_id)
    assert reserve is not None
    assert reserve.reserve_kind is ReserveKind.DEEP_STRIKE
    assert reserve.status is ReserveStatus.IN_RESERVES


def _cavalcade_vs_berzerkers_retreat_session(
    development_session: LocalGameSession,
) -> LocalGameSession:
    from tests.support.cavalcade_v995 import ROOT

    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_cavalcade_2026_11,
    )

    world_eaters = development_session.lifecycle.config
    package = chaos_daemons_cavalcade_2026_11.catalog_package()
    daemons = package.army_catalog
    world_catalog = world_eaters.army_catalog
    assert world_catalog is not None
    assert world_eaters.model_geometries is not None
    catalog = replace(
        world_catalog,
        datasheets=(*world_catalog.datasheets, *daemons.datasheets),
        wargear=(*world_catalog.wargear, *daemons.wargear),
        factions=(*world_catalog.factions, *daemons.factions),
        army_rules=(*world_catalog.army_rules, *daemons.army_rules),
        detachments=(*world_catalog.detachments, *daemons.detachments),
        enhancements=(*world_catalog.enhancements, *daemons.enhancements),
        stratagems=(*world_catalog.stratagems, *daemons.stratagems),
        source_ids=tuple(dict.fromkeys((*world_catalog.source_ids, *daemons.source_ids))),
        model_keyword_assignments=(
            *world_catalog.model_keyword_assignments,
            *daemons.model_keyword_assignments,
        ),
    )
    daemon_list = load_player_army_list(
        ROOT / "data/army_lists/cavalcade-shadow-bloodthirster.json"
    )
    daemon_request = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=daemon_list,
        points_source_package=mfm_2026_10.source_package(),
        army_id="cavalcade-a",
        player_id="player-a",
    )
    session = LocalGameSession()
    session.start(
        replace(
            world_eaters,
            army_catalog=catalog,
            army_muster_requests=(daemon_request, world_eaters.army_muster_requests[1]),
            model_geometries=(*world_eaters.model_geometries, *package.model_geometries),
        )
    )
    assert session.advance_until_decision_or_terminal().status_kind is (
        LifecycleStatusKind.WAITING_FOR_DECISION
    )
    return session


@pytest.mark.parametrize(
    ("variant", "enemy_name", "shocked", "expected_mortals"),
    [
        ("paid", "goremongers", False, None),
        ("paid", "goremongers", True, None),
        ("paid", "exalted-eightbound-1", False, None),
        ("paid", "exalted-eightbound-1", True, None),
        ("paid", "exalted-eightbound-1", True, 0),
        ("cavalcade", "exalted-eightbound-1", False, 0),
        ("cavalcade", "chaos-rhino", False, 0),
        ("paid", "chaos-rhino", False, 0),
        ("paid", "chaos-rhino", True, 3),
        ("paid", "angron", True, 3),
        ("decline", "chaos-rhino", False, 0),
        ("no_cp", "chaos-rhino", False, 0),
        ("no_detachment", "chaos-rhino", False, 0),
        ("no_character", "chaos-rhino", False, 0),
        ("no_engaged_character", "chaos-rhino", False, 0),
    ],
)
def test_punish_the_craven_native_fall_back(
    development_session: LocalGameSession,
    variant: str,
    enemy_name: str,
    shocked: bool,
    expected_mortals: int | None,
) -> None:
    from tests.support.private_randomness import fixture_private_rng_seed
    from tests.support.section09_fixtures import (
        anchor_hazard_scene,
        events,
        finish_hazard_choices,
        propose,
    )

    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplication,
        MortalWoundApplicationPayload,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.forced_desperate_escape_history_authority import (
        validate_paid_escape_proposal_history,
    )
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.movement_proposals import (
        MOVEMENT_PROPOSAL_DECISION_TYPE,
        MovementProposalPayload,
        MovementProposalRequest,
    )
    from warhammer40k_core.engine.phases.movement import (
        DesperateEscapeRoll,
        DesperateEscapeRollPayload,
        FellBackUnitState,
    )
    from warhammer40k_core.engine.phases.movement_handler import MovementPhaseHandler
    from warhammer40k_core.engine.physical_engagement import (
        current_physically_engaged_enemy_rules_unit_ids,
    )
    from warhammer40k_core.engine.stratagems import (
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        FALL_BACK_UNIT_CONTEXT_KEY,
        STRATAGEM_DECISION_TYPE,
        stratagem_window_context_from_request,
    )
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind
    from warhammer40k_core.geometry.pathing import PathWitness

    attached_enemy = enemy_name == "exalted-eightbound-1"
    kickoff = (
        _cavalcade_vs_berzerkers_retreat_session(development_session)
        if variant == "cavalcade"
        else development_session.fork()
    )
    state = kickoff.lifecycle.state
    assert state is not None
    config = kickoff.lifecycle.config
    seed: int | None = {"chaos-rhino": 5, "angron": 3}.get(enemy_name)
    if enemy_name == "goremongers" and shocked:
        seed = 18
    if attached_enemy:
        seed = 9 if shocked and expected_mortals is None else 454
    if seed is not None:
        state.private_rng_seed = fixture_private_rng_seed(f"craven-heavy:{seed}")
        config = replace(config, private_rng_seed=state.private_rng_seed)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    assert state.mission_setup is not None
    state.mission_setup = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    assert state.battlefield_state is not None
    state.replace_battlefield_state(replace(state.battlefield_state, terrain_features=()))
    if variant == "no_detachment":
        army = state.army_definitions[0]
        assert army.player_id == "player-a"
        state.army_definitions[0] = replace(
            army,
            detachment_selection=replace(
                army.detachment_selection, detachment_ids=("berzerker-warband",)
            ),
        )
    lifecycle = GameLifecycle(
        state=state,
        _config=config,
        _movement_phase_handler=MovementPhaseHandler(
            ruleset_descriptor=config.ruleset_descriptor, army_catalog=config.army_catalog
        ),
    )
    lifecycle._refresh_runtime_content_bundle_if_armies_mustered()  # pyright: ignore[reportPrivateUsage]
    session = LocalGameSession(lifecycle)
    if variant != "no_cp":
        state.gain_command_points(
            player_id="player-a",
            amount=1,
            source_id="craven-fixture-cp",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )
    leader_id = "berzerkers-a:lord-invocatus"
    guard_id = "berzerkers-a:khorne-berzerkers-2"
    formation_id = f"attached-unit:{guard_id}"
    enemy_component_id = f"berzerkers-b:{enemy_name}"
    enemy_id = f"attached-unit:{enemy_component_id}" if attached_enemy else enemy_component_id
    enemy_component_ids = {enemy_component_id}
    enemy_leader_id = "berzerkers-b:slaughterbound"
    enemy_army = state.army_definition_for_player("player-b")
    assert enemy_army is not None
    enemy = enemy_army.unit_by_id(enemy_component_id)
    enemy_positions = tuple(
        (21.0 + 1.5 * (i % 4), 16.0 - 1.5 * (i // 4)) for i, _ in enumerate(enemy.own_models)
    )
    if attached_enemy:
        enemy_positions = ((21.0, 16.0), (22.8, 16.0), (24.6, 16.0))
        enemy_component_ids.add(enemy_leader_id)
        _place_rule_test_unit(state, unit_id=enemy_leader_id, positions=((22.8, 14.0),))
    _place_rule_test_unit(state, unit_id=enemy_component_id, positions=enemy_positions)
    bloodcrushers_id = "cavalcade-a:bloodcrushers-1"
    if variant == "cavalcade":
        _place_rule_test_unit(
            state,
            unit_id=bloodcrushers_id,
            positions=tuple((19.5 + 3.5 * (i % 3), 19.6 + 3.5 * (i // 3)) for i in range(6)),
        )
        friendly_ids = {bloodcrushers_id}
    else:
        # Engagement is with a bodyguard model. The attached Epic Hero supplies CHARACTER.
        front_y = 18.8 if enemy_name == "goremongers" or attached_enemy else 19.3
        formation_x = 4.0 if variant in ("no_character", "no_engaged_character") else 17.6
        _place_rule_test_unit(state, unit_id=leader_id, positions=((formation_x + 3.4, 24.4),))
        _place_rule_test_unit(
            state,
            unit_id=guard_id,
            positions=tuple(
                (formation_x + 1.7 * (i % 5), front_y + 1.7 * (i // 5)) for i in range(10)
            ),
        )
        jakhals_id = "berzerkers-a:jakhals"
        jakhals_x = 18.0 if variant == "no_character" else 28.0
        _place_rule_test_unit(
            state,
            unit_id=jakhals_id,
            positions=tuple((jakhals_x + 1.5 * (i % 5), 19.1 + 1.5 * (i // 5)) for i in range(10)),
        )
        friendly_ids = {leader_id, guard_id, jakhals_id}
    embarked_model_ids = set(state.embarked_model_ids())
    other_units = (
        unit
        for army in state.army_definitions
        for unit in army.units
        if unit.unit_instance_id not in friendly_ids | enemy_component_ids
        and not embarked_model_ids.intersection(unit.own_model_ids())
    )
    for slot, unit in enumerate(other_units):
        x, y = 4.0 + 8.0 * (slot % 5), 30.0 + 6.0 * (slot // 5)
        _place_rule_test_unit(
            state,
            unit_id=unit.unit_instance_id,
            positions=tuple(
                (x + 1.5 * (i % 4), y + 1.5 * (i // 4)) for i, _ in enumerate(unit.own_models)
            ),
        )
    if shocked:
        state.battle_shocked_unit_ids.append(enemy_id)

    anchor_hazard_scene(session)
    status = lifecycle._movement_phase_handler.begin_phase(  # pyright: ignore[reportPrivateUsage]
        state=state, decisions=lifecycle.decision_controller
    )
    request = status.decision_request
    assert request is not None
    assert request.actor_id == "player-b"
    status = session.submit_option(
        request_id=request.request_id, option_id=enemy_id, result_id="craven-select"
    )
    request = status.decision_request
    assert request is not None
    if variant == "no_engaged_character":
        assert all(not choice.option_id.startswith("fall_back") for choice in request.options)
        return
    status = session.submit_option(
        request_id=request.request_id,
        option_id=f"fall_back:{'desperate_escape' if shocked else 'ordered_retreat'}",
        result_id="craven-fall-back",
    )
    request = status.decision_request
    assert request is not None, status
    cp_before = state.command_point_total("player-a")
    if variant == "cavalcade":
        if attached_enemy:
            assert request.decision_type == STRATAGEM_DECISION_TYPE
            assert request.actor_id == "player-a"
            window = stratagem_window_context_from_request(request)
            assert window.phase is BattlePhase.MOVEMENT
            assert window.active_player_id == "player-b"
            assert (
                window.trigger_kind is TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_SELECTED_TO_FALL_BACK
            )
            assert isinstance(window.trigger_payload, dict)
            assert window.trigger_payload[FALL_BACK_UNIT_CONTEXT_KEY] == enemy_id
            assert bloodcrushers_id in current_physically_engaged_enemy_rules_unit_ids(
                state=state, unit_instance_id=enemy_id
            )
            assert {choice.option_id for choice in request.options} == {
                "use-stratagem:chaos-daemons:cavalcade-of-chaos:inescapable-manifestations"
                f":target:{bloodcrushers_id}",
                DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            }
            status = session.submit_option(
                request_id=request.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id="craven-decline-inescapable-manifestations",
            )
            proposal = status.decision_request
            assert proposal is not None, status
            assert proposal.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
            assert proposal.actor_id == "player-b"
            movement = MovementProposalRequest.from_decision_request_payload(proposal.payload)
            assert movement.unit_instance_id == enemy_id
            assert movement.movement_phase_action == "fall_back"
            assert movement.context is not None
            assert movement.context["fall_back_mode"] == "ordered_retreat"
            assert state.command_point_total("player-a") == cp_before == 1
            assert not state.stratagem_use_records
        else:
            assert request.decision_type == STRATAGEM_DECISION_TYPE
            assert request.actor_id == "player-a"
            assert {choice.option_id for choice in request.options} == {
                "use-stratagem:chaos-daemons:cavalcade-of-chaos:inescapable-manifestations"
                f":target:{bloodcrushers_id}",
                DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            }
        return
    source = world_eaters_faction_pack_2026_09
    if variant in ("paid", "decline"):
        assert request.decision_type == STRATAGEM_DECISION_TYPE
        assert request.actor_id == "player-a"
        option = f"use-stratagem:{source.PUNISH_THE_CRAVEN_STRATAGEM_ID}:target:{formation_id}"
        assert {choice.option_id for choice in request.options} == {
            option,
            DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        }
        status = session.submit_option(
            request_id=request.request_id,
            option_id=option if variant == "paid" else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id="craven-choice",
        )
        request = status.decision_request
        assert request is not None, status
    assert request.decision_type != STRATAGEM_DECISION_TYPE
    assert request.actor_id == "player-b"
    movement = MovementProposalRequest.from_decision_request_payload(request.payload)
    context = movement.context
    assert context is not None
    assert state.command_point_total("player-a") == cp_before - (variant == "paid")
    if variant != "paid":
        assert context["fall_back_mode"] == "ordered_retreat"
        assert "forced_desperate_escape_sources" not in context
        return

    assert context["fall_back_mode"] == "desperate_escape"
    assert context["forced_desperate_escape_source_rule_ids"] == [
        source.PUNISH_THE_CRAVEN_SOURCE_ID
    ]
    (use,) = state.stratagem_use_records
    assert use.targeted_unit_instance_ids == (formation_id,)
    if enemy_name == "chaos-rhino" and not shocked:
        validate_paid_escape_proposal_history(
            state=state,
            event_records=lifecycle.decision_controller.event_log.records,
            decision_records=lifecycle.decision_controller.records,
            runtime_content_bundle=lifecycle._require_runtime_content_bundle(),  # pyright: ignore[reportPrivateUsage]
        )
    if attached_enemy:
        assert movement.movement_phase_action == "fall_back"
        assert state.battlefield_state is not None
        placements = tuple(
            model
            for component_id in sorted(enemy_component_ids)
            for model in state.battlefield_state.unit_placement_by_id(component_id).model_placements
        )
        witness = PathWitness.for_paths(
            tuple(
                (
                    model.model_instance_id,
                    (model.pose, Pose.at(model.pose.position.x, model.pose.position.y - 5.0)),
                )
                for model in placements
            )
        )
        outcome = session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id="craven-path",
            payload=validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=request.request_id,
                    proposal_kind=movement.proposal_kind,
                    unit_instance_id=enemy_id,
                    movement_phase_action="fall_back",
                    movement_mode="fall_back",
                    fall_back_mode="desperate_escape",
                    witness=witness,
                ).to_payload()
            ),
        )
    else:
        ends = tuple(Pose.at(x, y - 5.0) for x, y in enemy_positions)
        outcome = propose(session, request, enemy, ends, result_id="craven-path")
    assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome
    outcome = finish_hazard_choices(session, outcome)
    assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome
    rolls = [
        DesperateEscapeRoll.from_payload(
            cast(DesperateEscapeRollPayload, event["desperate_escape_roll"])
        )
        for event in events(session, "desperate_escape_roll_resolved")
    ]
    model_owners = {
        model.model_instance_id: component_id
        for component_id in enemy_component_ids
        for model in enemy_army.unit_by_id(component_id).own_models
    }
    assert {
        roll.requirement.model_instance_id: roll.requirement.unit_instance_id for roll in rolls
    } == model_owners
    fell_back = state.fell_back_unit_state_for_unit(
        player_id="player-b", battle_round=1, unit_instance_id=enemy_id
    )
    assert fell_back is not None
    assert set(fell_back.desperate_escape_rolls) == set(rolls)
    assert FellBackUnitState.from_payload(fell_back.to_payload()) == fell_back
    assert not events(session, "forced_desperate_escape_battle_shock_requested")
    if not shocked:
        game_events = lifecycle.decision_controller.event_log.records
        moved = next(
            i for i, e in enumerate(game_events) if e.event_type == "fall_back_move_applied"
        )
        test = next(
            i for i, e in enumerate(game_events) if e.event_type == "battle_shock_test_requested"
        )
        assert moved < test
        request_payload = game_events[test].payload
        assert isinstance(request_payload, dict)
        assert request_payload["unit_instance_id"] == enemy_id
    else:
        assert not events(session, "battle_shock_test_requested")
    raw_values = tuple(roll.roll_state.original_result.values[0] for roll in rolls)
    if not (attached_enemy and expected_mortals == 0):
        assert 3 in raw_values, raw_values
    assert [roll.is_failed for roll in rolls] == [
        raw <= (3 if shocked else 2) for raw in raw_values
    ]
    (army,) = (a for a in state.army_definitions if a.player_id == "player-b")
    remaining = army.unit_by_id(enemy_component_id)
    wounds_lost = sum(model.current_wounds for model in enemy.own_models) - sum(
        model.current_wounds for model in remaining.own_models
    )
    if attached_enemy:
        original_leader = enemy_army.unit_by_id(enemy_leader_id)
        current_leader = army.unit_by_id(enemy_leader_id)
        assert current_leader.own_models == original_leader.own_models
        if shocked and expected_mortals is None:
            (hazard,) = events(session, "desperate_escape_hazard_mortals_resolved")
            application = MortalWoundApplication.from_payload(
                cast(MortalWoundApplicationPayload, hazard["mortal_application"])
            )
            assert application.target_unit_instance_id == enemy_id
            assert application.applications
            for damage in application.applications:
                assert damage.target_unit_instance_id == enemy_id
                assert model_owners[damage.model_instance_id] == enemy_component_id
                assert damage.wounds_lost > 0
    if expected_mortals is None:
        assert wounds_lost == sum(roll.is_failed for roll in rolls)
    else:
        assert wounds_lost == expected_mortals


_HACK_AND_SLASH_OPTION_PREFIX = (
    f"use-stratagem:{world_eaters_faction_pack_2026_09.HACK_AND_SLASH_STRATAGEM_ID}:target:"
)


def _hack_and_slash_session(
    development_package: CanonicalCatalogPackage, *, scenario: Literal["charge", "heroic", "pass"]
) -> LocalGameSession:
    from tests.factions.world_eaters.world_eaters_helpers import _world_eaters_catalog
    from tests.phase15c_fight_order_helpers import fight_lifecycle

    from warhammer40k_core.core.weapon_profiles import AttackProfile

    source = world_eaters_faction_pack_2026_09
    heroic = scenario == "heroic"
    fight_pass = scenario == "pass"
    mirror = heroic or fight_pass
    catalog = _world_eaters_catalog()
    character = catalog.datasheet_by_id("core-character-leader")
    world_eater = replace(
        character,
        datasheet_id="test-warband-character",
        keywords=DatasheetKeywordSet(keywords=("CHARACTER",), faction_keywords=("WORLD EATERS",)),
    )
    catalog = replace(
        catalog,
        datasheets=(*catalog.datasheets, world_eater),
        detachments=tuple(
            replace(
                detachment,
                unit_datasheet_ids=(*detachment.unit_datasheet_ids, world_eater.datasheet_id),
                force_disposition_ids=("purge-the-foe",),
                stratagem_ids=(source.HACK_AND_SLASH_STRATAGEM_ID,),
            )
            if detachment.detachment_id == source.BERZERKER_WARBAND_ID
            else detachment
            for detachment in catalog.detachments
        ),
        stratagems=(
            *catalog.stratagems,
            next(
                rule
                for rule in development_package.army_catalog.stratagems
                if rule.stratagem_id == source.HACK_AND_SLASH_STRATAGEM_ID
            ),
        ),
        wargear=tuple(
            replace(
                gear,
                weapon_profiles=tuple(
                    replace(
                        weapon,
                        attack_profile=AttackProfile.fixed(5),
                        skill=CharacteristicValue.from_raw(Characteristic.WEAPON_SKILL, 2),
                        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 12),
                        armor_penetration=CharacteristicValue.from_raw(
                            Characteristic.ARMOR_PENETRATION, 0
                        ),
                    )
                    for weapon in gear.weapon_profiles
                ),
            )
            if gear.wargear_id == "core-leader-blade"
            else gear
            for gear in catalog.wargear
        ),
    )
    warband = {
        "charger": (world_eater.datasheet_id, "core-character-leader", 1),
        "first": (world_eater.datasheet_id, "core-character-leader", 1),
        "uncharged": (world_eater.datasheet_id, "core-character-leader", 1),
    }
    lifecycle, _ = fight_lifecycle(
        game_id={
            "charge": "hack-and-slash",
            "heroic": "hack-and-slash-two-chargers",
            "pass": "hack-and-slash-fight-pass",
        }[scenario],
        alpha_unit_ids=("first",) if mirror else tuple(warband),
        enemy_unit_ids={
            "charge": ("defender", "first-target"),
            "heroic": ("charger", "first-target"),
            "pass": ("charger",),
        }[scenario],
        origins={
            "first": Pose.at(10, 10),
            "first-target": Pose.at(14, 10),
            "charger": Pose.at(14 - 40 / 25.4, 14) if heroic else Pose.at(10, 20),
            "defender": Pose.at(14, 20),
            "uncharged": Pose.at(10, 30),
        },
        catalog=catalog,
        datasheet_id=character.datasheet_id,
        model_profile_id="core-character-leader",
        model_count=1,
        alpha_unit_specs=warband,
        enemy_unit_specs={**warband, "first-target": warband["first"]} if mirror else None,
        alpha_faction_id="world-eaters",
        enemy_faction_id="world-eaters" if mirror else "core-marine-force",
        alpha_detachment_ids=(source.BERZERKER_WARBAND_ID,),
        enemy_detachment_ids=(source.BERZERKER_WARBAND_ID,) if mirror else ("core-combined-arms",),
        battle_phase=BattlePhase.FIGHT if fight_pass else BattlePhase.CHARGE,
        charge_fights_first_unit_keys=("first", "charger") if fight_pass else (),
        record_deployment=True,
    )
    state = lifecycle.state
    assert state is not None
    funded_players = {
        "charge": ("player-a",),
        "heroic": state.player_ids,
        "pass": ("player-b",),
    }[scenario]
    for player_id in funded_players:
        gained = state.gain_command_points(
            player_id=player_id,
            amount=4,
            source_kind=CommandPointSourceKind.OTHER,
            source_id="test-hack-and-slash",
            cap_exempt=True,
        )
        lifecycle.decision_controller.event_log.append("command_points_gained", gained.to_payload())
    return LocalGameSession(lifecycle)


def _complete_hack_and_slash_charge(
    session: LocalGameSession, *, unit_id: str, target_id: str, endpoint: Pose | None = None
) -> None:
    from tests.charge_distance_helpers import select_targets
    from tests.psychic_modifier_helpers import pending_request
    from tests.support.section04_fixtures import choose

    from warhammer40k_core.core.ruleset_descriptor import MovementMode
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import ProposalKind
    from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
    from warhammer40k_core.geometry.pathing import PathWitness

    request = pending_request(session)
    assert request.decision_type == "select_charging_unit"
    choose(session, request, unit_id)
    request = select_targets(
        session, pending_request(session), (target_id,), result_id=f"charge-targets:{unit_id}"
    )
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    (model,) = state.battlefield_state.unit_placement_by_id(unit_id).model_placements
    # The two 40 mm bases finish in contact.
    contact = endpoint or Pose.at(14 - 40 / 25.4, model.pose.position.y)
    proposal = ChargeMoveProposal(
        proposal_request_id=request.request_id,
        proposal_kind=ProposalKind.CHARGE_MOVE,
        unit_instance_id=unit_id,
        movement_phase_action="charge_move",
        movement_mode=MovementMode.CHARGE,
        charge_target_unit_instance_ids=(target_id,),
        witness=PathWitness.for_paths(((model.model_instance_id, (model.pose, contact)),)),
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=f"charge-move:{unit_id}",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status


def _hack_and_slash_options(request: DecisionRequest) -> tuple[str, ...]:
    return tuple(
        option.option_id
        for option in request.options
        if option.option_id.startswith(_HACK_AND_SLASH_OPTION_PREFIX)
    )


def test_hack_and_slash_later_fight_window_changes_armour_saves_and_expires(
    development_package: CanonicalCatalogPackage,
) -> None:
    from tests.factions.world_eaters.gameplay_helpers import events
    from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
    from tests.support.section04_fixtures import choose

    from warhammer40k_core.engine.saves import SavingThrowPayload
    from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID

    session = _hack_and_slash_session(development_package, scenario="charge")
    state = session.lifecycle.state
    assert state is not None
    player_id = "player-a"
    first, charger = "army-alpha:first", "army-alpha:charger"
    first_use = f"{_HACK_AND_SLASH_OPTION_PREFIX}{first}"
    charger_use = f"{_HACK_AND_SLASH_OPTION_PREFIX}{charger}"
    _complete_hack_and_slash_charge(session, unit_id=first, target_id="army-beta:first-target")
    _complete_hack_and_slash_charge(session, unit_id=charger, target_id="army-beta:defender")
    assert [row["unit_instance_id"] for row in events(session, "charge_move_completed")] == [
        first,
        charger,
    ]
    choose(session, pending_request(session), "complete_charge_phase")
    for _ in range(35):
        request = pending_request(session)
        if _hack_and_slash_options(request):
            break
        submit_fixture_request(session, request)
    else:
        raise AssertionError("First native pre-selection window was never offered")
    assert set(_hack_and_slash_options(request)) == {first_use, charger_use}
    choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert state.command_point_total(player_id) == 4
    request = pending_request(session)
    assert request.decision_type == "select_fight_activation"
    first_activation = next(o.option_id for o in request.options if o.option_id.endswith(first))
    choose(session, request, first_activation)
    for _ in range(45):
        request = pending_request(session)
        if _hack_and_slash_options(request):
            break
        assert not events(session, "command_points_spent")
        submit_fixture_request(session, request)
    else:
        raise AssertionError("Later native pre-selection window was never offered")
    assert events(session, "fight_activation_completed")[0]["unit_instance_id"] == first
    assert _hack_and_slash_options(request) == (charger_use,)
    for forbidden_option in (first_use, f"{_HACK_AND_SLASH_OPTION_PREFIX}army-alpha:uncharged"):
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=request.request_id,
                option_id=forbidden_option,
                result_id=f"illegal:{forbidden_option}",
            )
        assert state.command_point_total(player_id) == 4
        assert pending_request(session) == request
    assert not events(session, "command_points_spent")

    control = session.fork()
    for branch, option, expected_ap in (
        (session, charger_use, -1),
        (control, DECLINE_STRATAGEM_WINDOW_OPTION_ID, 0),
    ):
        branch_state = branch.lifecycle.state
        assert branch_state is not None
        choose(branch, pending_request(branch), option)
        assert branch_state.command_point_total(player_id) == 4 + expected_ap
        source_id = world_eaters_faction_pack_2026_09.HACK_AND_SLASH_SOURCE_ID
        active_effects = tuple(
            effect.expiration
            for effect in branch_state.persisting_effects
            if effect.source_rule_id == source_id
        )
        assert active_effects == (
            (
                EffectExpiration.end_phase(
                    battle_round=1, phase=BattlePhase.FIGHT, player_id=player_id
                ),
            )
            if expected_ap == -1
            else ()
        )
        for _ in range(90):
            request = pending_request(branch)
            if branch_state.current_battle_phase is not BattlePhase.FIGHT:
                break
            assert not _hack_and_slash_options(request)
            submit_fixture_request(branch, request)
        else:
            raise AssertionError("Fight phase failed to finish")
        sequences = events(branch, "attack_sequence_completed")
        (sequence,) = (
            row["sequence_id"] for row in sequences if row["attacking_unit_instance_id"] == charger
        )
        saves = [
            cast(SavingThrowPayload, raw_save)
            for row in events(branch, "attack_sequence_step")
            if row["sequence_id"] == sequence
            and isinstance(step := row["payload"], dict)
            and isinstance(raw_save := step.get("saving_throw"), dict)
        ]
        assert saves
        for save in saves:
            assert save["save_kind"] == "armour"
            assert save["target_number"] == 3
            assert save["option"]["armor_penetration"] == expected_ap
            assert save["option"]["target_number"] == 3 - expected_ap
            assert save["final_roll"] == max(1, save["unmodified_roll"] + expected_ap)
            assert save["successful"] is (save["unmodified_roll"] >= 3 - expected_ap)
        assert all(e.source_rule_id != source_id for e in branch_state.persisting_effects)


def test_hack_and_slash_offers_both_players_before_first_fight_selection(
    development_package: CanonicalCatalogPackage,
) -> None:
    from tests.factions.world_eaters.gameplay_helpers import events
    from tests.phase15a_charge_test_support import _heroic_proposal_from_request
    from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
    from tests.support.section04_fixtures import choose

    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.stratagems import (
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        StratagemTargetBinding,
        StratagemTargetKind,
    )

    session = _hack_and_slash_session(development_package, scenario="heroic")
    first, intervener = "army-alpha:first", "army-beta:charger"
    _complete_hack_and_slash_charge(session, unit_id=first, target_id="army-beta:first-target")
    request = pending_request(session)
    proposal = _heroic_proposal_from_request(request).with_binding(
        StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id="player-b",
            target_unit_instance_id=intervener,
        ),
        effect_selection={"mode": "into_the_fray"},
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="hack-and-slash-heroic-intervention",
        payload=validate_json_value({"proposal": proposal.to_payload()}),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    _complete_hack_and_slash_charge(
        session,
        unit_id=intervener,
        target_id=first,
        endpoint=Pose.at(14 - 40 / 25.4, 10 + 40 / 25.4),
    )
    assert [row["unit_instance_id"] for row in events(session, "charge_move_completed")] == [
        first,
        intervener,
    ]
    for _ in range(35):
        opportunity = pending_request(session)
        assert opportunity.decision_type != "select_fight_activation"
        if _hack_and_slash_options(opportunity):
            break
        submit_fixture_request(session, opportunity)
    else:
        raise AssertionError("The simultaneous pre-selection windows were never offered")

    # Both players can use the Stratagem at this boundary. Core 01.03.02 offers A first.
    assert opportunity.actor_id == "player-a"
    assert _hack_and_slash_options(opportunity) == (f"{_HACK_AND_SLASH_OPTION_PREFIX}{first}",)
    choose(session, opportunity, DECLINE_STRATAGEM_WINDOW_OPTION_ID)

    opponent_window = pending_request(session)
    assert opponent_window.decision_type == "use_stratagem"
    assert opponent_window.actor_id == "player-b"
    state = session.lifecycle.state
    assert state is not None
    assert FightsFirstRegistry.from_state(state).charged_unit_ids() == (first, intervener)
    assert not events(session, "fight_activation_selected")
    option = f"{_HACK_AND_SLASH_OPTION_PREFIX}{intervener}"
    assert _hack_and_slash_options(opponent_window) == (option,)

    control = session.fork()
    for branch, answer, expected_cost in (
        (session, option, 1),
        (control, DECLINE_STRATAGEM_WINDOW_OPTION_ID, 0),
    ):
        state = branch.lifecycle.state
        assert state is not None
        assert state.active_player_id == "player-a"
        assert state.command_point_total("player-b") == 2
        choose(branch, pending_request(branch), answer)
        assert state.command_point_total("player-a") == 4
        assert state.command_point_total("player-b") == 2 - expected_cost
        effects = tuple(
            effect
            for effect in state.persisting_effects
            if effect.source_rule_id == world_eaters_faction_pack_2026_09.HACK_AND_SLASH_SOURCE_ID
        )
        assert len(effects) == expected_cost
        for effect in effects:
            assert effect.target_unit_instance_ids == (intervener,)
            assert effect.expiration == EffectExpiration.end_phase(
                battle_round=1, phase=BattlePhase.FIGHT, player_id="player-a"
            )

        # The next native decision proves the defender's window did not reopen.
        selection = pending_request(branch)
        assert selection.decision_type == "select_fight_activation"
        assert selection.actor_id == "player-a"
        first_activation = next(
            o.option_id for o in selection.options if o.option_id.endswith(first)
        )
        choose(branch, selection, first_activation)
        fight_state = state.fight_phase_state
        assert fight_state is not None
        assert fight_state.fight_order_state.selected_to_fight_unit_ids == (first,)


def test_hack_and_slash_reopens_after_an_eligible_fight_pass(
    development_package: CanonicalCatalogPackage,
) -> None:
    from tests.factions.world_eaters.gameplay_helpers import events
    from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
    from tests.support.section04_fixtures import choose

    from warhammer40k_core.engine.fight_order import ELIGIBLE_TO_FIGHT_PASS_OPTION_ID
    from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID

    # Construct the Fight boundary after the charged units lost their nearby targets.
    session = _hack_and_slash_session(development_package, scenario="pass")
    intervener = "army-beta:charger"
    option = f"{_HACK_AND_SLASH_OPTION_PREFIX}{intervener}"
    for _ in range(20):
        window = pending_request(session)
        assert window.decision_type != "select_fight_activation"
        if _hack_and_slash_options(window):
            break
        submit_fixture_request(session, window)
    else:
        raise AssertionError("The first defensive Stratagem window was never offered")
    assert window.actor_id == "player-b"
    assert _hack_and_slash_options(window) == (option,)

    already_used = session.fork()
    for branch, answer in (
        (session, DECLINE_STRATAGEM_WINDOW_OPTION_ID),
        (already_used, option),
    ):
        state = branch.lifecycle.state
        assert state is not None
        assert state.command_point_total("player-b") == 4
        choose(branch, pending_request(branch), answer)
        assert state.command_point_total("player-b") == (4 if branch is session else 3)

        active_selection = pending_request(branch)
        assert active_selection.decision_type == "select_fight_activation"
        assert active_selection.actor_id == "player-a"
        choose(branch, active_selection, ELIGIBLE_TO_FIGHT_PASS_OPTION_ID)
        assert len(events(branch, "eligible_to_fight_pass_recorded")) == 1
        assert not events(branch, "fight_activation_selected")

        if branch is session:
            renewed_window = pending_request(branch)
            assert renewed_window.decision_type == "use_stratagem"
            assert renewed_window.actor_id == "player-b"
            assert _hack_and_slash_options(renewed_window) == (option,)
            window_events = events(branch, "active_fight_phase_stratagem_window_opened")
            assert len(window_events) == 2
            opening, renewed = (
                cast(dict[str, JsonValue], event["stratagem_context"]) for event in window_events
            )
            assert opening["timing_window_id"] != renewed["timing_window_id"]
            for context, next_player in ((opening, "player-a"), (renewed, "player-b")):
                trigger = cast(dict[str, JsonValue], context["trigger_payload"])
                assert trigger["ordering_band"] == "fights_first"
                assert trigger["selected_to_fight_unit_instance_ids"] == []
                assert trigger["next_player_id"] == next_player
            choose(branch, renewed_window, option)

        opponent_selection = pending_request(branch)
        assert opponent_selection.decision_type == "select_fight_activation"
        assert opponent_selection.actor_id == "player-b"
        assert state.command_point_total("player-b") == 3
        assert len(events(branch, "stratagem_used")) == 1
        activation = next(
            o.option_id for o in opponent_selection.options if o.option_id.endswith(intervener)
        )
        choose(branch, opponent_selection, activation)
        fight_state = state.fight_phase_state
        assert fight_state is not None
        assert fight_state.fight_order_state.selected_to_fight_unit_ids == (intervener,)
