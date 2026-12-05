from __future__ import annotations

from dataclasses import replace
from math import isclose
from pathlib import Path

import pytest

from tests.destruction_occurrence_fixture_helpers import begin_rule_model_destruction_for_fixture
from tests.factions.emperors_children.court_spectacle_v995 import (
    faction_option_id,
    new_session,
    october_catalog,
    punishment_option_id,
)
from tests.generic_modifier_helpers import generic_effect
from tests.order93_modifier_helpers import reach_modifier_request
from tests.psychic_modifier_helpers import submit_fixture_request
from tests.shared.category_migration.ws14_generic_ir_lifecycle_court import (
    _court_battle_lifecycle,
    _court_blade_profile,
    _court_shoota_profile,
    _court_stratagem_decision_result,
)
from tests.shared.category_migration.ws14_generic_ir_lifecycle_shared_lifecycle import (
    _apply_battle_formation_hooks_from_bundle,
    _grant_cp,
    _prepare_battle_phase,
    _replace_unit_poses,
    _runtime_content_bundle,
)
from tests.support.faction_batch01 import Scene, anchor, events
from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section03_fixtures import geometry, paths, scenario
from tests.support.section03_session import movement_session
from tests.support.section04_fixtures import (
    combat_state,
    declare_shooting,
    finish_attacks,
    pending,
    shooting_payload,
    shooting_request,
    weapon_rows,
)
from tests.support.section05_sequence import fixed_sequence_dice, native_sequence, resolve
from tests.support.section09_fixtures import attach_mission
from tests.support.section09_fixtures import propose as propose_movement
from tests.support.section11_fixtures import (
    begin,
    choose,
    select,
    session_for,
    state_case,
    targets,
)
from tests.support.section12_fixtures import (
    add_native,
    checkpoint,
    decline_moves,
    engaged_case,
    finite_default,
    select_fight,
    set_pose,
)
from tests.support.section12_fixtures import (
    declare as declare_melee,
)
from tests.support.section12_fixtures import session_for as fight_session_for
from tests.support.sorcerer_native import native_request, native_selection
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.ruleset_descriptor import FightPhaseStepKind, RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword
from warhammer40k_core.engine.army_mustering import ArmyMusteringError, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    attack_sequence_completed_event_id,
    wound_loss_target_unit_ids_for_sequence,
)
from warhammer40k_core.engine.catalog_modifier_ignore import (
    ModifierIgnoreKind,
    modifier_ignore_permissions_for_subject,
)
from warhammer40k_core.engine.charge_path_contexts import charge_model_path_contexts
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.damage_allocation import (
    DestructionReactionKind,
    DestructionReactionSource,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_queue import DecisionQueue
from warhammer40k_core.engine.decision_request import DecisionError, DecisionOption, DecisionRequest
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    EffectExpirationBoundary,
    PersistingEffect,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.runtime import (
    build_runtime_content_bundle,
    build_runtime_content_bundle_for_armies,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.court_of_the_phoenician import (  # noqa: E501
    stratagems as court_stratagems,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.spectacle_of_slaughter import (  # noqa: E501
    stratagems as spectacle_stratagems,
)
from warhammer40k_core.engine.fight_activation_target_history import (
    current_fight_attack_targets_after_activation_restrictions,
)
from warhammer40k_core.engine.fight_order import CHARGE_FIGHTS_FIRST_EFFECT_KIND
from warhammer40k_core.engine.fight_resolution import (
    melee_declaration_proposal_from_payload,
    melee_target_unit_ids,
)
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import BattleSize
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.modifier_permission_context import ModifierPermissionAttackContext
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.movement_state import MovementPhaseState
from warhammer40k_core.engine.phases.shooting_completion_candidates import (
    shooting_completion_candidates,
)
from warhammer40k_core.engine.phases.shooting_handler import ShootingPhaseHandler
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.primary_mission_choice_payloads import (
    PUNISHMENT_CHOICE_KIND,
    PrimaryMissionChoiceData,
)
from warhammer40k_core.engine.primary_mission_choices import (
    PUNISHMENT_CHOICE_RULE_ID,
    SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE,
    primary_mission_choice_option_id,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.source_backed_rerolls import (
    source_backed_reroll_permission_context_for_unit,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierContext
from warhammer40k_core.engine.stratagems import (
    NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
    NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    StratagemCatalogIndex,
    StratagemCatalogRecord,
    StratagemTargetBinding,
)
from warhammer40k_core.engine.stratagems_model import (
    ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY,
    WOUND_LOSS_TARGET_UNIT_CONTEXT_KEY,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.stratagems_requests import (
    request_phase_preselection_stratagem,
    request_phase_stratagem_opportunity,
    stratagem_window_context_from_request,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.triggered_movement import (
    DECLINE_TRIGGERED_MOVEMENT_OPTION_ID,
    SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE,
)
from warhammer40k_core.engine.turn_start_engagement import (
    record_turn_start_engagement_snapshot,
)
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08,
    mfm_2026_07,
    mfm_2026_10,
)

_ROSTER = Path(__file__).resolve().parents[4] / "data/army_lists/court-of-slaughter.json"


@pytest.mark.parametrize(
    ("records", "expected_costs"),
    [
        (
            court_stratagems.runtime_contribution().stratagem_records,
            {
                "000010655002": 1,
                "000010655003": 2,
                "000010655004": 1,
                "000010655005": 1,
                "000010655006": 1,
                "000010655007": 1,
            },
        ),
        (
            spectacle_stratagems.runtime_contribution().stratagem_records,
            {"000010901002": 1, "000010901003": 1, "000010901004": 1},
        ),
    ],
    ids=("court", "spectacle"),
)
def test_detachment_stratagem_costs_match_september_faction_pack(
    records: tuple[StratagemCatalogRecord, ...], expected_costs: dict[str, int]
) -> None:
    assert {record.definition.stratagem_id for record in records} == expected_costs.keys()
    for record in records:
        assert (
            record.definition.command_point_cost == expected_costs[record.definition.stratagem_id]
        )


@pytest.mark.parametrize(
    ("record_id", "expected_policy"),
    [
        (
            "phase17s:stratagem:emperors-children:court-of-the-phoenician:000010655003",
            NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
        ),
        (
            "phase17s:stratagem:emperors-children:court-of-the-phoenician:000010655004:charge",
            NOT_SELECTED_TO_MOVE_OR_CHARGE_TARGET_POLICY_ID,
        ),
        (
            "phase17s:stratagem:emperors-children:court-of-the-phoenician:000010655005",
            NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID,
        ),
        (
            "phase17s:stratagem:emperors-children:spectacle-of-slaughter:000010901002",
            SELECTED_TO_FIGHT_TARGET_POLICY_ID,
        ),
    ],
)
def test_detachment_records_bind_native_selected_unit_policies(
    record_id: str, expected_policy: str
) -> None:
    records = (
        *court_stratagems.runtime_contribution().stratagem_records,
        *spectacle_stratagems.runtime_contribution().stratagem_records,
    )
    spec = next(
        record.definition.target_spec for record in records if record.record_id == record_id
    )
    assert spec.target_policy_id == expected_policy


def test_spectacle_targets_the_native_flawless_blades_unit_keyword() -> None:
    catalog = court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog
    blades = catalog.datasheet_by_id("000004089")
    for record in spectacle_stratagems.runtime_contribution().stratagem_records:
        spec = record.definition.target_spec
        assert spec.required_keywords == ("FLAWLESS BLADES",)
        assert set(spec.required_keywords).issubset(blades.keywords.keywords)
        assert set(spec.required_faction_keywords).issubset(blades.keywords.faction_keywords)


def test_court_of_slaughter_mfm_repricing_preserves_native_muster_selections() -> None:
    roster = load_player_army_list(_ROSTER)
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    historical_catalog = package.army_catalog
    historical_source = mfm_2026_07.source_package()
    historical_request = army_muster_request_from_player_army_list(
        catalog=historical_catalog,
        army_list=roster,
        points_source_package=historical_source,
        army_id="court-of-slaughter",
        player_id="player-a",
    )
    original = muster_army(catalog=historical_catalog, request=historical_request)
    historical_prices = calculate_mfm_army_points(
        catalog=historical_catalog, request=historical_request, source_package=historical_source
    )
    assert historical_prices.total_points == roster.declared_total_points == 2000

    current_source = mfm_2026_10.source_package()
    current_catalog = october_catalog(historical_catalog)
    current_prices = calculate_mfm_army_points(
        catalog=current_catalog, request=historical_request, source_package=current_source
    )
    original_prices = {
        line.unit_selection_id: line.total_points for line in historical_prices.unit_lines
    }
    assert {
        line.unit_selection_id: line.total_points - original_prices[line.unit_selection_id]
        for line in current_prices.unit_lines
        if line.total_points != original_prices[line.unit_selection_id]
    } == {
        "lucius": 10,
        "lord-exultant": 15,
        "infractors": 10,
        "noise-marines-1": 15,
        "noise-marines-2": 15,
        "daemon-prince-of-slaanesh": -5,
        "tormentors": 5,
    }
    assert current_prices.total_points == 2065
    assert {
        (line.enhancement_id, line.target_unit_selection_id): line.points
        for line in current_prices.enhancement_lines
    } == {
        (line.enhancement_id, line.target_unit_selection_id): line.points
        for line in historical_prices.enhancement_lines
    }
    source_by_assignment = {
        (line.enhancement_id, line.target_unit_selection_id): line.source_id
        for line in current_prices.enhancement_lines
    }
    current_request = replace(
        historical_request,
        points_source_package_id=current_source.source_package_id,
        unit_points=current_prices.roster_unit_point_values(),
        enhancement_point_values=current_prices.roster_enhancement_point_values(),
        enhancement_assignments=tuple(
            replace(
                assignment,
                source_id=source_by_assignment[
                    (assignment.enhancement_id, assignment.target_unit_selection_id)
                ],
            )
            for assignment in historical_request.enhancement_assignments
        ),
    )
    with pytest.raises(ArmyMusteringError, match="points_limit_exceeded"):
        muster_army(catalog=current_catalog, request=current_request)

    onslaught = muster_army(
        catalog=current_catalog, request=replace(current_request, battle_size=BattleSize.ONSLAUGHT)
    )
    assert onslaught.roster_legality_report.is_legal
    assert [unit.unit_instance_id for unit in onslaught.units] == [
        unit.unit_instance_id for unit in original.units
    ]
    assert (
        tuple(
            replace(new, attachment_source_ids=old.attachment_source_ids)
            for old, new in zip(original.attached_units, onslaught.attached_units, strict=True)
        )
        == original.attached_units
    )
    assert onslaught.warlord_selection == original.warlord_selection
    assert (
        tuple(
            replace(new, source_id=old.source_id)
            for old, new in zip(
                original.enhancement_assignments, onslaught.enhancement_assignments, strict=True
            )
        )
        == original.enhancement_assignments
    )


@pytest.mark.parametrize("reverse_offers", [False, True], ids=("native-order", "reordered"))
def test_smoke_chooses_stable_issued_punishment_targets(reverse_offers: bool) -> None:
    choice = PrimaryMissionChoiceData(
        game_id="smoke",
        choice_kind=PUNISHMENT_CHOICE_KIND,
        player_id="player-a",
        primary_mission_id="primary-punishment",
        source_descriptor_id=PUNISHMENT_CHOICE_RULE_ID,
        source_rule_id="source:punishment",
        battle_round=1,
        phase="command",
        subject_id=None,
        source_action_id=None,
        legal_target_ids=("target-a", "target-b", "target-c"),
        selected_target_ids=(),
        evidence_ids=("turn-start:1:player-a",),
        used_fallback_candidates=False,
    )
    target_sets: tuple[tuple[str, ...], ...] = (
        ("target-a",),
        ("target-b", "target-c"),
        ("target-a", "target-c"),
    )
    if reverse_offers:
        target_sets = target_sets[::-1]
    options = tuple(
        DecisionOption(
            option_id=primary_mission_choice_option_id(choice=choice, selected_ids=targets),
            label="Select targets",
            payload=validate_json_value(choice.with_selected_targets(targets).to_payload()),
        )
        for targets in target_sets
    )
    request = DecisionRequest(
        request_id="decision-request-000043",
        decision_type=SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE,
        actor_id=choice.player_id,
        payload=validate_json_value(choice.to_payload()),
        options=options,
    )
    assert punishment_option_id(request) == primary_mission_choice_option_id(
        choice=choice, selected_ids=("target-a", "target-c")
    )
    with pytest.raises(RuntimeError, match="Unscripted primary mission choice"):
        punishment_option_id(replace(request, actor_id="player-b"))
    forged_option = replace(
        options[0],
        payload=validate_json_value(
            replace(choice, legal_target_ids=("outside-request",))
            .with_selected_targets(("outside-request",))
            .to_payload()
        ),
    )
    with pytest.raises(GameLifecycleError, match="targets are not legal"):
        punishment_option_id(replace(request, options=(forged_option,)))


@pytest.mark.parametrize(
    ("decision_type", "hook_id", "source_unit", "option_key", "preferred", "other"),
    [
        (
            "select_faction_rule_command_phase_start_option",
            "catalog-ir:command-phase-ability-mode",
            "court-b:fulgrim",
            "selected_mode_semantic",
            "defensive_hit_roll_modifier",
            "fights_first",
        ),
        (
            "select_faction_rule_fight_phase_start_option",
            "catalog-ir:once-per-battle-ability",
            "court-b:lord-exultant",
            "activate",
            False,
            True,
        ),
    ],
    ids=("fulgrim-beguiling-form", "lord-exultant-explicit-decline"),
)
def test_smoke_chooses_only_issued_faction_options(
    decision_type: str,
    hook_id: str,
    source_unit: str,
    option_key: str,
    preferred: str | bool,
    other: str | bool,
) -> None:
    common = {
        "player_id": "player-b",
        "hook_id": hook_id,
        "source_unit_instance_id": source_unit,
        "ability_name": "Euphoric Strikes",
    }
    request = DecisionRequest(
        request_id="smoke-faction-choice",
        decision_type=decision_type,
        actor_id="player-b",
        payload=validate_json_value(common),
        options=(
            DecisionOption(
                option_id="other-issued-option",
                label="Alternative",
                payload=validate_json_value({**common, option_key: other}),
            ),
            DecisionOption(
                option_id="preferred-issued-option",
                label="Scripted choice",
                payload=validate_json_value({**common, option_key: preferred}),
            ),
        ),
    )
    assert faction_option_id(request) == "preferred-issued-option"
    with pytest.raises(RuntimeError, match="Expected one scripted faction option"):
        faction_option_id(replace(request, options=request.options[:1]))
    with pytest.raises(RuntimeError, match="Invalid faction choice authority"):
        faction_option_id(replace(request, actor_id="player-a"))


def test_strike_force_variant_cuts_only_tormentors() -> None:
    original = load_player_army_list(_ROSTER)
    variant = load_player_army_list(
        Path(__file__).with_name("fixtures") / "court-of-slaughter-strike-force-v995.json"
    )
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    catalog = october_catalog(package.army_catalog)
    request = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=variant,
        points_source_package=mfm_2026_10.source_package(),
        army_id=variant.army_list_id,
        player_id="player-a",
    )
    army = muster_army(catalog=catalog, request=request, model_geometries=package.model_geometries)

    assert variant.declared_total_points == 1980
    assert variant.provenance.data_version == "v995"
    assert request.battle_size is BattleSize.STRIKE_FORCE
    assert army.roster_legality_report.is_legal
    assert request.unit_selections == tuple(
        unit.selection
        for unit in original.units
        if unit.selection.unit_selection_id != "tormentors"
    )
    assert len(army.units) == 13
    assert request.detachment_selection == original.detachment_selection
    assert request.force_disposition_id == original.force_disposition_id
    assert request.attachment_declarations == original.attachment_declarations
    assert len(army.attached_units) == 4
    assert len(army.enhancement_assignments) == 5
    assert {
        (a.enhancement_id, a.target_unit_selection_id, a.model_profile_id, a.model_index)
        for a in army.enhancement_assignments
    } == {
        (a.enhancement_id, a.target_unit_selection_id, a.model_profile_id, a.model_index)
        for a in original.enhancement_assignments
    }
    assert army.warlord_selection == original.warlord_selection
    assert army.warlord_selection is not None
    assert army.warlord_selection.unit_selection_id == "fulgrim"


@pytest.mark.parametrize(
    ("datasheet_id", "characteristic", "value"),
    [
        ("000004083", Characteristic.TOUGHNESS, 6),
        ("000004084", Characteristic.TOUGHNESS, 6),
        ("000004078", Characteristic.TOUGHNESS, 5),
        ("000004080", Characteristic.TOUGHNESS, 5),
        ("000004079", Characteristic.TOUGHNESS, 5),
        ("000004088", Characteristic.WOUNDS, 3),
    ],
)
def test_court_roster_catalog_matches_september_model_errata(
    datasheet_id: str, characteristic: Characteristic, value: int
) -> None:
    catalog = court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog
    profiles = catalog.datasheet_by_id(datasheet_id).model_profiles
    assert {profile.characteristic(characteristic).base for profile in profiles} == {value}


@pytest.mark.parametrize(
    ("wargear_id", "strength", "armor_penetration", "attacks"),
    [
        ("000004078:bolt-pistol", 5, -1, 1),
        ("000004078:close-combat-weapon", 5, 0, 6),
        ("000004079:bolt-pistol", 5, -1, 1),
        ("000004079:boltgun", 5, -1, 2),
        ("000004079:close-combat-weapon", 5, 0, 3),
        ("000004079:power-sword", 5, -2, 4),
        ("000004080:bolt-pistol", 5, -1, 1),
        ("000004080:duelling-sabre", 5, -1, 4),
        ("000004080:power-sword", 5, -2, 4),
        ("000004084:close-combat-weapon", 5, 0, 6),
        ("000004088:close-combat-weapon", 5, 0, 3),
        ("000004089:blissblade", 6, -3, 4),
        ("000004089:bolt-pistol", 5, -1, 1),
    ],
)
def test_court_roster_catalog_matches_september_weapon_errata(
    wargear_id: str, strength: int, armor_penetration: int, attacks: int
) -> None:
    catalog = court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog
    wargear = next(item for item in catalog.wargear if item.wargear_id == wargear_id)
    (profile,) = wargear.weapon_profiles
    assert (
        profile.strength.base,
        profile.armor_penetration.base,
        profile.attack_profile.fixed_attacks,
    ) == (strength, armor_penetration, attacks)


def test_court_roster_catalog_uses_fulgrims_mobile_keyword() -> None:
    catalog = court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog
    fulgrim = catalog.datasheet_by_id("000004077")
    assert "MOBILE" in fulgrim.keywords.keywords
    assert all(ability.name != "Serpentine" for ability in fulgrim.abilities)


def test_native_runtime_bundle_selects_both_detachments_for_their_owner() -> None:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    owner = native_request(
        player="owner",
        leader_sheet="000004078",
        bodyguard=None,
        attached=False,
        extra_units=(native_selection("000004089", "blades"),),
    )
    owner = replace(
        owner,
        battle_size=BattleSize.STRIKE_FORCE,
        detachment_selection=replace(
            owner.detachment_selection,
            detachment_ids=("court-of-the-phoenician", "spectacle-of-slaughter"),
        ),
    )
    opponent = replace(
        native_request(player="opponent", leader_sheet="000004078", bodyguard=None, attached=False),
        battle_size=BattleSize.STRIKE_FORCE,
    )
    config = GameConfig(
        game_id="court-spectacle-detachment-admission",
        private_rng_seed=fixture_private_rng_seed("court-spectacle-detachment-admission"),
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        army_catalog=package.army_catalog,
        army_muster_requests=(owner, opponent),
        player_ids=("owner", "opponent"),
        turn_order=("owner", "opponent"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down"),
        model_geometries=package.model_geometries,
    )

    bundle = build_runtime_content_bundle(config)
    restored_bundle = build_runtime_content_bundle(GameConfig.from_payload(config.to_payload()))
    assert restored_bundle.activation.to_payload() == bundle.activation.to_payload()

    court_ids = {
        record.definition.stratagem_id
        for record in court_stratagems.runtime_contribution().stratagem_records
    }
    spectacle_ids = {
        record.definition.stratagem_id
        for record in spectacle_stratagems.runtime_contribution().stratagem_records
    }
    for player_id, expected_ids in (("owner", court_ids | spectacle_ids), ("opponent", court_ids)):
        index = bundle.stratagem_indexes_by_player_id[player_id]
        restored_index = restored_bundle.stratagem_indexes_by_player_id[player_id]
        assert restored_index.all_records() == index.all_records()
        records = tuple(
            record
            for record in index.all_records()
            if record.detachment_id in {"court-of-the-phoenician", "spectacle-of-slaughter"}
        )
        assert {record.definition.stratagem_id for record in records} == expected_ids
        (prideful,) = (
            record
            for record in records
            if record.definition.stratagem_id == court_stratagems.PRIDEFUL_SUPERIORITY_ID
        )
        assert prideful.definition.command_point_cost == 2


@pytest.mark.parametrize(
    ("save", "devastating"),
    [(1, False), (6, False), (1, True)],
    ids=("wound-lost", "save-passed", "devastating-wounds"),
)
def test_shooting_wound_loss_evidence_survives_restore(save: int, devastating: bool) -> None:
    definitions = Section02Definitions(court_of_slaughter_anvanth_2026_08.catalog_package(), 0.0)
    state, target, sequence = native_sequence(definitions)
    if devastating:
        (pool,) = sequence.attack_pools
        weapon = pool.weapon_profile
        profile = replace(
            weapon,
            keywords=(*weapon.keywords, WeaponKeyword.DEVASTATING_WOUNDS),
            abilities=(*weapon.abilities, AbilityDescriptor.devastating_wounds()),
        )
        sequence = replace(sequence, attack_pools=(replace(pool, weapon_profile=profile),))
    state.army_definitions[:] = [
        replace(
            army,
            detachment_selection=replace(
                army.detachment_selection,
                faction_id="emperors-children",
                detachment_ids=("court-of-the-phoenician",),
            ),
        )
        for army in state.army_definitions
    ]
    state.gain_command_points(
        player_id="opponent",
        amount=1,
        source_id="fixture",
        source_kind=CommandPointSourceKind.OTHER,
    )
    dice = fixed_sequence_dice(sequence, target, (6,), (6,), (save,))
    decisions, _, blocked = resolve(state, sequence, dice[:2] if devastating else dice)
    assert blocked is None
    assert (
        any(
            event.event_type == "devastating_wounds_mortal_wounds_applied"
            for event in decisions.event_log.records
        )
        is devastating
    )
    expected = (target.unit_instance_id,) if save == 1 else ()
    assert (
        wound_loss_target_unit_ids_for_sequence(decisions=decisions, sequence=sequence) == expected
    )
    restored = DecisionController.from_payload(decisions.to_payload())
    assert (
        wound_loss_target_unit_ids_for_sequence(decisions=restored, sequence=sequence) == expected
    )
    index = StratagemCatalogIndex.from_records(
        court_stratagems.runtime_contribution().stratagem_records
    )
    handler = ShootingPhaseHandler(stratagem_index=index)
    event_id = attack_sequence_completed_event_id(decisions=decisions, attack_sequence=sequence)
    for controller in (decisions, restored):
        candidates = shooting_completion_candidates(
            handler=handler,
            state=state,
            decisions=controller,
            sequence=sequence,
            completed_event_id=event_id,
        )
        assert len(candidates) == (1 if save == 1 else 0)
        for candidate in candidates:
            participant = candidate.participant
            assert participant.player_id == "opponent"
            assert participant.label == "CATALYTIC STIMULUS"


def _court_spectacle_phase_session(
    definitions: Section02Definitions,
    state: GameState,
    *,
    initial_cp: int = 1,
    court_player_id: str | None = None,
) -> LocalGameSession:
    assert state.active_player_id is not None
    mission = MissionSetup.from_mission_pack(
        mission_pack=warhammer_event_companion_2026_07_mission_pack(),
        mission_pool_entry_id="mission-purge-the-foe-vs-disruption-layout-2",
        terrain_layout_id="purge-the-foe-vs-disruption-layout-2",
        attacker_player_id=state.active_player_id,
        defender_player_id=next(p for p in state.player_ids if p != state.active_player_id),
        attacker_force_disposition_id="purge-the-foe",
        defender_force_disposition_id="disruption",
    )
    state.mission_setup = mission
    state.ruleset_descriptor_hash = state.runtime_ruleset_descriptor().descriptor_hash
    assert state.battlefield_state is not None
    state.replace_battlefield_state(
        replace(
            state.battlefield_state,
            battlefield_width_inches=mission.battlefield_width_inches,
            battlefield_depth_inches=mission.battlefield_depth_inches,
            terrain_features=mission.terrain_features,
        )
    )

    state.army_definitions[:] = [
        replace(
            army,
            force_disposition_id=mission.primary_mission_assignment_for_player(
                army.player_id
            ).force_disposition_id,
            detachment_selection=replace(
                army.detachment_selection,
                faction_id="emperors-children",
                detachment_ids=(
                    ("court-of-the-phoenician", "spectacle-of-slaughter")
                    if army.player_id in (state.active_player_id, court_player_id)
                    else ("spectacle-of-slaughter",)
                ),
            ),
        )
        for army in state.army_definitions
    ]
    if initial_cp:
        state.gain_command_points(
            player_id="owner",
            amount=initial_cp,
            source_id="fixture",
            source_kind=CommandPointSourceKind.OTHER,
        )
    native_lifecycle = state.current_battle_phase is not BattlePhase.CHARGE
    fixture = (
        movement_session(definitions, state)
        if native_lifecycle
        else session_for(definitions, state)
    )
    config = replace(fixture.lifecycle.config, mission_setup=mission)
    state.army_definitions[:] = sorted(
        (
            muster_army(
                catalog=config.army_catalog,
                request=muster_request,
                model_geometries=config.model_geometries,
            )
            for muster_request in config.army_muster_requests
        ),
        key=lambda army: army.army_id,
    )
    state.starting_strength_records.sort(key=lambda record: record.unit_instance_id)
    if native_lifecycle:
        lifecycle = GameLifecycle()
        lifecycle.start(config)
        lifecycle.state = state
        return LocalGameSession(lifecycle)
    return LocalGameSession(replace(fixture.lifecycle, _config=config))


@pytest.mark.parametrize(
    ("blocker_datasheet", "use_stratagem", "passes"),
    [
        ("000004078", True, True),
        ("000004078", False, False),
        ("000004086", True, False),
        ("000004091", True, False),
    ],
    ids=("infantry", "decline", "monster", "vehicle"),
)
def test_single_minded_strike_after_charge_target_selection(
    blocker_datasheet: str, use_stratagem: bool, passes: bool
) -> None:
    definitions = Section02Definitions(court_of_slaughter_anvanth_2026_08.catalog_package(), 0.0)
    state, charger, enemy = state_case(definitions, datasheet="000004089")
    session = _court_spectacle_phase_session(definitions, state)
    request = select(session, charger)
    if request.decision_type == "use_stratagem":
        assert stratagem_window_context_from_request(request).trigger_kind is not (
            TimingTriggerKind.BEFORE_UNIT_STARTS_MOVE
        )
        request = choose(session, "decline_stratagem_window", result_id="decline-charge-reroll")
    assert request.decision_type == "select_charge_targets"
    request = targets(session, (enemy.unit_instance_id,))
    assert request.decision_type == "use_stratagem"
    context = stratagem_window_context_from_request(request)
    assert context.trigger_kind is TimingTriggerKind.BEFORE_UNIT_STARTS_MOVE
    assert isinstance(context.trigger_payload, dict)
    assert context.trigger_payload["charge_move_unit_instance_ids"] == [charger.unit_instance_id]
    assert context.trigger_payload["charge_target_unit_instance_ids"] == [enemy.unit_instance_id]
    decline, use = request.options
    assert decline.option_id == "decline_stratagem_window"
    assert use.label.startswith("SINGLE-MINDED STRIKE")
    assert isinstance(use.payload, dict)
    assert isinstance(binding := use.payload["target_binding"], dict)
    assert binding["target_unit_instance_id"] == charger.unit_instance_id
    with pytest.raises(DecisionError, match="finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id=use.option_id.replace(charger.unit_instance_id, enemy.unit_instance_id),
            result_id="single-minded-strike-invalid-target",
        )
    assert pending(session) == request

    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert pending(restored) == request
    option_id = use.option_id if use_stratagem else decline.option_id
    for run in (session, restored):
        proposal = choose(run, option_id, result_id="single-minded-strike-result")
        assert proposal.decision_type == "submit_movement_proposal"
        assert run.lifecycle.state is not None
        assert run.lifecycle.state.command_point_ledger_for_player("owner").command_points == (
            0 if use_stratagem else 1
        )
    assert session.lifecycle.to_payload() == restored.lifecycle.to_payload()
    # Isolate the witness collision layer. The native Stratagem window above
    # supplies the actual effect, and the normal Charge path builder consumes it.
    blocker = definitions.unit(blocker_datasheet, army_id="enemy", identity="transit-blocker")
    starts = tuple(Pose.at(10, 36 + 3 * i) for i in range(len(charger.own_models)))
    mover = geometry(charger, starts)[0]
    (obstruction,) = geometry(blocker, (Pose.at(14, 36),), enemy=True)
    witness = PathWitness.for_paths(((mover.model_id, (starts[0], Pose.at(18, 36))),))
    path, _terrain = charge_model_path_contexts(
        unit=charger,
        moving_model=mover,
        witness=witness,
        ruleset=state.runtime_ruleset_descriptor(),
        owner_player_id="owner",
        current_model_instance_ids=charger.own_model_ids(),
        take_to_the_skies=False,
        ability_index=None,
        effects=state.persisting_effects_for_unit(charger.unit_instance_id),
        battlefield_width_inches=60,
        battlefield_depth_inches=44,
        friendly_models=(),
        enemy_models=(obstruction,),
        units_by_model_id={obstruction.model_id: blocker},
        retained_model_ids=frozenset(),
        maximum_distance_inches=8,
        terrain=(),
        terrain_features=(),
    )
    checked = path.validate()
    assert checked.is_valid is passes, checked
    if not passes:
        assert checked.violations
        assert checked.violations[0].blocker_id == obstruction.model_id


def _move_in_opponent_movement(
    session: LocalGameSession, unit: UnitInstance, action: str, ends: tuple[Pose, ...]
) -> None:
    assert pending(session).decision_type == "select_movement_unit"
    assert (
        choose(
            session, unit.unit_instance_id, result_id=f"select:{unit.unit_instance_id}"
        ).decision_type
        == "select_movement_action"
    )
    proposal = choose(session, action, result_id=f"action:{unit.unit_instance_id}")
    assert proposal.decision_type == "submit_movement_proposal"
    result = propose_movement(
        session, proposal, unit, ends, result_id=f"path:{unit.unit_instance_id}"
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result


@pytest.mark.integration
@pytest.mark.parametrize("accept", [True, False], ids=("use", "decline"))
def test_intoxicated_by_triumph_at_enemy_fall_back_completion(accept: bool) -> None:
    definitions = Section02Definitions(court_of_slaughter_anvanth_2026_08.catalog_package(), 0.0)
    state, blades, retreating = state_case(
        definitions, datasheet="000004089", gap=0.25, origin=8, seed="intoxicated-by-triumph"
    )
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    state.active_player_id = "opponent"
    still_engaged = definitions.unit("000004089", identity="still-engaged")
    elsewhere = definitions.unit("000004089", identity="elsewhere")
    normal_mover = definitions.unit("000004078", identity="normal", army_id="enemy")
    blocker = definitions.unit("000004078", identity="blocker", army_id="enemy")
    add_native(state, still_engaged, tuple(Pose.at(12, 10 + 3 * i) for i in range(3)))
    add_native(state, elsewhere, tuple(Pose.at(8, 27 + 3 * i) for i in range(3)))
    add_native(state, normal_mover, (Pose.at(6, 19),), enemy=True)
    add_native(state, blocker, (Pose.at(14.25, 10),), enemy=True)
    session = _court_spectacle_phase_session(definitions, state)
    anchor(Scene(session, state, {}))
    opening = begin(session)
    assert opening.decision_type == "select_movement_unit"
    _move_in_opponent_movement(session, normal_mover, "normal_move", (Pose.at(6, 19.5),))
    assert pending(session).decision_type == "select_movement_unit"
    assert state.command_point_total("owner") == 1

    assert state.battlefield_state is not None
    position = (
        state.battlefield_state.unit_placement_by_id(retreating.unit_instance_id)
        .model_placements[0]
        .pose.position
    )
    _move_in_opponent_movement(
        session, retreating, "fall_back:ordered_retreat", (Pose.at(position.x, 5.75),)
    )
    offer = pending(session)
    assert offer.decision_type == "use_stratagem"
    assert offer.actor_id == "owner"
    window = stratagem_window_context_from_request(offer)
    assert window.trigger_kind is TimingTriggerKind.AFTER_ENEMY_UNIT_ENDS_MOVE
    assert isinstance(window.trigger_payload, dict)
    assert window.trigger_payload[ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY] == sorted(
        [blades.unit_instance_id, still_engaged.unit_instance_id]
    )
    completion_id = window.trigger_payload["fall_back_completion_event_id"]
    assert isinstance(completion_id, str)
    assert any(
        e.event_id == completion_id for e in session.lifecycle.decision_controller.event_log.records
    )
    decline, use = offer.options
    assert decline.option_id == "decline_stratagem_window"
    assert use.label.startswith("INTOXICATED BY TRIUMPH")
    assert isinstance(use.payload, dict)
    assert isinstance(binding := use.payload["target_binding"], dict)
    blades_id = blades.unit_instance_id
    assert binding["target_unit_instance_id"] == blades_id
    for illegal in (still_engaged, elsewhere, retreating):
        with pytest.raises(DecisionError, match="finite action space"):
            session.submit_option(
                request_id=offer.request_id,
                option_id=use.option_id.replace(blades_id, illegal.unit_instance_id),
                result_id="intoxicated-invalid-target",
            )
    assert pending(session) == offer

    checkpoint_payload = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint_payload)
    assert restored.to_persistence_payload() == checkpoint_payload
    for run in (session, restored):
        request = choose(
            run, use.option_id if accept else decline.option_id, result_id="intoxicated-choice"
        )
        live = run.lifecycle.state
        assert live is not None
        assert live.command_point_total("owner") == int(not accept)
        assert live.active_player_id == "opponent"
        if accept:
            assert request.decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
            assert request.actor_id == "owner"
            assert isinstance(request.payload, dict)
            assert isinstance(descriptor := request.payload["descriptor"], dict)
            assert descriptor["movement_kind"] == "triggered"
            assert descriptor["movement_mode"] == "normal"
            (move_evidence,) = events(run, "generic_stratagem_triggered_normal_move_requested")
            distance_roll = move_evidence["distance_roll"]
            assert isinstance(distance_roll, dict)
            raw_d3 = distance_roll["value"]
            assert raw_d3 in (1, 2, 3)
            assert isinstance(raw_d3, int)
            assert descriptor["max_distance_inches"] == raw_d3 + 3
            assert descriptor["optional"] is True
            assert isinstance(trigger := descriptor["trigger_timing"], dict)
            assert trigger["source_event_id"] == completion_id
            assert DECLINE_TRIGGERED_MOVEMENT_OPTION_ID in {
                option.option_id for option in request.options
            }
            request = choose(run, f"triggered:{blades_id}", result_id="intoxicated-mover")
            assert request.decision_type == "submit_movement_proposal"
            proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
            assert proposal.movement_phase_action is not None
            assert live.battlefield_state is not None
            before = live.battlefield_state.unit_placement_by_id(blades_id)
            witness = paths(
                blades,
                tuple(model.pose for model in before.model_placements),
                tuple(Pose.at(7.5, 10 + 3 * i) for i in range(3)),
            )
            result = run.submit_parameterized_payload(
                request_id=request.request_id,
                result_id="intoxicated-move",
                payload=validate_json_value(
                    MovementProposalPayload(
                        proposal_request_id=proposal.request_id,
                        proposal_kind=proposal.proposal_kind,
                        unit_instance_id=blades_id,
                        movement_phase_action=proposal.movement_phase_action,
                        witness=witness,
                    ).to_payload()
                ),
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID, result
            assert live.battlefield_state is not None
            moved = live.battlefield_state.unit_placement_by_id(blades_id)
            assert [model.pose.position.x for model in moved.model_placements] == [7.5] * 3
        else:
            assert request.decision_type == "select_movement_unit"
            assert not events(run, "generic_stratagem_triggered_normal_move_requested")
        assert live.current_battle_phase is BattlePhase.MOVEMENT
        assert pending(run).actor_id == "opponent"
    assert session.to_persistence_payload() == restored.to_persistence_payload()
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="intoxicated-by-triumph")
    ).run()
    assert replay.reproduced_exactly, replay


def test_terrifying_crescendo_accepts_its_owner_after_normal_shooting() -> None:
    definitions = Section02Definitions(court_of_slaughter_anvanth_2026_08.catalog_package(), 0.0)
    noise = definitions.unit("000004088", identity="noise")
    target = definitions.unit("000004078", identity="target", army_id="enemy")
    state = combat_state(definitions, noise, target=target)
    attach_mission(state)
    state.army_definitions[:] = [
        replace(
            army,
            detachment_selection=replace(
                army.detachment_selection,
                faction_id="emperors-children",
                detachment_ids=("court-of-the-phoenician",),
            ),
        )
        for army in state.army_definitions
    ]
    lifecycle = GameLifecycle()
    lifecycle.start(movement_session(definitions, state).lifecycle.config)
    lifecycle.state = state
    session = LocalGameSession(lifecycle)
    session.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    anchor(Scene(session, state, {}))
    opening = begin(session)
    if opening.decision_type == "start_mission_action":
        opening = choose(session, "continue_to_shooting", result_id="crescendo-skip-action")
    assert opening.decision_type == "select_shooting_unit"
    request = shooting_request(session, noise.unit_instance_id)
    rows = weapon_rows(request)
    declare_shooting(session, request, rows, (target.unit_instance_id, *([None] * (len(rows) - 1))))
    finish_attacks(session)

    selection = pending(session)
    assert selection.decision_type == "select_catalog_post_shoot_hit_target_effect"
    assert selection.actor_id == state.active_player_id == "owner"
    assert isinstance(selection.payload, dict)
    assert selection.payload["ability_name"] == "Terrifying Crescendo"
    assert selection.payload["available_target_unit_instance_ids"] == [target.unit_instance_id]
    assert selection.payload["phase"] == "shooting"
    (option,) = selection.options
    with pytest.raises(GameLifecycleError, match="does not own the pending decision"):
        session.submit_viewer_option(
            viewer=ViewerContext.for_player("opponent"),
            request_id=selection.request_id,
            option_id=option.option_id,
            result_id="crescendo-wrong-owner",
        )
    assert pending(session) == selection
    viewer = ViewerContext.for_player("owner")
    public_selection = session.view(viewer_player_id="owner")["pending_decision"]
    assert public_selection is not None
    (public_option,) = public_selection["options"]
    status = session.submit_viewer_option(
        viewer=viewer,
        request_id=public_selection["request_id"],
        option_id=public_option["option_id"],
        result_id="crescendo-owner",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    with pytest.raises(GameLifecycleError, match=r"pending decision|stale or unissued"):
        session.submit_viewer_option(
            viewer=viewer,
            request_id=public_selection["request_id"],
            option_id=public_option["option_id"],
            result_id="crescendo-outside-window",
        )
    (selected,) = events(session, "catalog_post_shoot_hit_target_effect_selected")
    assert selected["target_unit_instance_id"] == target.unit_instance_id


def _finish_sensational_fight_activation(session: LocalGameSession) -> None:
    state = session.lifecycle.state
    assert state is not None
    for _ in range(12):
        request = decline_moves(session)
        assert state.fight_phase_state is not None
        if state.fight_phase_state.active_activation is None:
            return
        if request.decision_type == "submit_melee_declaration":
            result = declare_melee(session)
            assert result.status_kind is not LifecycleStatusKind.INVALID, result
        else:
            finite_default(session)
    raise AssertionError("The Fight activation did not complete.")


def _assert_sensational_retained_shooting_targets(
    native_lifecycle: GameLifecycle,
    fighter: UnitInstance,
    previous: UnitInstance,
    fresh: UnitInstance,
    *,
    restricted: bool,
) -> None:
    # Branch from the accepted declarations to isolate the subsequent destruction source.
    lifecycle = GameLifecycle.from_payload(native_lifecycle.to_payload())
    lifecycle.decision_controller.queue = DecisionQueue()
    branch = lifecycle.state
    assert branch is not None
    session = LocalGameSession(lifecycle)
    model = fighter.own_model_ids()[0]
    branch.record_model_destruction_reaction_sources(
        model_instance_id=model,
        sources=(
            DestructionReactionSource(
                source_id="fixture:fighting-shooter",
                source_rule_id="fixture:fighting-shooter",
                reaction_kind=DestructionReactionKind.SHOOT_ON_DEATH,
            ),
        ),
    )
    begin_rule_model_destruction_for_fixture(
        state=branch,
        decisions=lifecycle.decision_controller,
        model_id=model,
        destroying_player_id="opponent",
        source_unit_id=previous.unit_instance_id,
        source_model_id=previous.own_model_ids()[0],
    )
    keep = begin(session)
    assert keep.decision_type == "select_destruction_reaction"
    request = choose(session, "fixture:fighting-shooter", result_id="sensational-retained-fighter")
    assert request.decision_type == "submit_shooting_declaration"
    assert request.actor_id == "owner"
    assert isinstance(request.payload, dict)
    proposal = request.payload["proposal_request"]
    assert isinstance(proposal, dict)
    candidates = proposal["target_candidates"]
    assert isinstance(candidates, list)
    legal_targets = {
        target_id
        for candidate in candidates
        if isinstance(candidate, dict)
        and candidate["is_legal"]
        and isinstance(target_id := candidate["target_unit_instance_id"], str)
    }
    assert fresh.unit_instance_id in legal_targets
    assert (previous.unit_instance_id in legal_targets) is not restricted
    rows = weapon_rows(request)[:1]

    def close_quarters_payload(target_id: str) -> JsonValue:
        payload = shooting_payload(request, rows, (target_id,))
        assert isinstance(payload, dict)
        declarations = payload["declarations"]
        assert isinstance(declarations, list)
        (declaration,) = declarations
        assert isinstance(declaration, dict)
        declaration["shooting_type"] = "close_quarters"
        return payload

    if restricted:
        invalid = session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id="sensational-forbidden-retained-target",
            payload=close_quarters_payload(previous.unit_instance_id),
        )
        assert invalid.status_kind is LifecycleStatusKind.INVALID
        assert isinstance(invalid.payload, dict)
        validation = invalid.payload["proposal_validation"]
        assert isinstance(validation, dict)
        assert validation["violations"] == [
            {
                "violation_code": "target_runtime_target_restriction",
                "message": "Retained shot target is forbidden by a Fight phase activation effect.",
                "field": "declarations",
            }
        ]
        assert pending(session) == request
    allowed = fresh if restricted else previous
    initial = lifecycle.to_payload() if restricted else None
    accepted = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="sensational-legal-retained-target",
        payload=close_quarters_payload(allowed.unit_instance_id),
    )
    assert accepted.status_kind is not LifecycleStatusKind.INVALID, accepted
    record = events(session, "out_of_phase_shooting_declaration_accepted")[-1]
    assert record["unit_instance_id"] == fighter.unit_instance_id
    assert record["parent_phase"] == BattlePhase.FIGHT.value
    for _ in range(12):
        if any(
            completed["sequence_id"] == record["attack_sequence_id"]
            for completed in events(session, "attack_sequence_completed")
        ):
            break
        finite_default(session)
    else:
        raise AssertionError("The retained shot did not complete.")
    if initial is not None:
        restored = GameLifecycle.from_payload(initial)
        assert restored.to_payload() == initial
        replay = ReplayRunner.from_payload(
            ReplayArtifact.capture(
                artifact_id="sensational-performance-after-later-melee",
                initial_lifecycle_payload=initial,
                final_lifecycle=lifecycle,
            ).to_payload()
        ).run()
        assert replay.reproduced_exactly, replay


@pytest.mark.parametrize("accept", [True, False], ids=("use", "decline"))
def test_sensational_performance_restricts_melee_targets_on_acceptance(accept: bool) -> None:
    definitions = Section02Definitions(court_of_slaughter_anvanth_2026_08.catalog_package(), 0.0)
    state, fighter, engaged_at_start = engaged_case(definitions)
    new_enemy = definitions.unit("000004078", identity="new-enemy", army_id="enemy")
    own_target = definitions.unit("000004086", identity="self-only", army_id="enemy")
    untouched_enemy = definitions.unit("000004086", identity="untouched", army_id="enemy")
    teammate = definitions.unit("000004078", identity="later-fighter")
    add_native(state, own_target, (Pose.at(27, 28),), enemy=True)
    add_native(state, teammate, (Pose.at(22, 26),))
    shooter = definitions.unit("000004088", identity="retained-shooter")
    add_native(state, new_enemy, (Pose.at(28, 20),), enemy=True)
    add_native(state, untouched_enemy, (Pose.at(28, 25),), enemy=True)
    add_native(
        state, shooter, tuple(Pose.at(6, 13.1 + 2 * i) for i in range(len(shooter.own_models)))
    )
    session = _court_spectacle_phase_session(definitions, state, initial_cp=0)
    set_pose(state, fighter, (Pose.at(10, 58.1),))
    set_pose(state, engaged_at_start, (Pose.at(10, 54.8),), enemy=True)
    set_pose(state, shooter, tuple(Pose.at(x, y) for y in (59.0, 57.0) for x in (31, 29, 27)))
    record_turn_start_engagement_snapshot(state=state, player_id="owner")
    set_pose(state, new_enemy, (Pose.at(39, 59.0),), enemy=True)
    set_pose(state, own_target, (Pose.at(13.2, 58.1),), enemy=True)
    set_pose(state, untouched_enemy, (Pose.at(6.8, 58.1),), enemy=True)
    set_pose(state, teammate, (Pose.at(5.9, 55.0),))
    state.record_persisting_effect(
        PersistingEffect(
            effect_id="fixture:later-charge",
            source_rule_id="core-rules:charge-move",
            owner_player_id="owner",
            target_unit_instance_ids=(teammate.unit_instance_id,),
            started_battle_round=1,
            started_phase=BattlePhase.CHARGE,
            expiration=EffectExpiration.end_turn(battle_round=1, player_id="owner"),
            effect_payload={"effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND},
        )
    )
    state.record_persisting_effect(
        PersistingEffect(
            effect_id="fixture:charge",
            source_rule_id="core-rules:charge-move",
            owner_player_id="owner",
            target_unit_instance_ids=(fighter.unit_instance_id,),
            started_battle_round=1,
            started_phase=BattlePhase.CHARGE,
            expiration=EffectExpiration.end_turn(battle_round=1, player_id="owner"),
            effect_payload={"effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND},
        )
    )
    checkpoint(state, FightPhaseStepKind.FIGHT)
    session.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    _apply_battle_formation_hooks_from_bundle(session.lifecycle)
    anchor(Scene(session, state, {}))
    shooter_model = shooter.own_model_ids()[0]
    state.record_model_destruction_reaction_sources(
        model_instance_id=shooter_model,
        sources=(
            DestructionReactionSource(
                source_id="fixture:shoot-on-death",
                source_rule_id="fixture:shoot-on-death",
                reaction_kind=DestructionReactionKind.SHOOT_ON_DEATH,
            ),
        ),
    )
    begin_rule_model_destruction_for_fixture(
        state=state,
        decisions=session.lifecycle.decision_controller,
        model_id=shooter_model,
        destroying_player_id="opponent",
        source_unit_id=new_enemy.unit_instance_id,
        source_model_id=new_enemy.own_model_ids()[0],
    )
    keep = begin(session)
    assert keep.decision_type == "select_destruction_reaction"
    shooting = choose(session, "fixture:shoot-on-death", result_id="performance-shoot-on-death")
    assert shooting.decision_type == "submit_shooting_declaration"
    assert shooting.actor_id == "owner"
    with pytest.raises(GameLifecycleError, match="does not own the pending decision"):
        session.submit_viewer_parameterized_payload(
            viewer=ViewerContext.for_player("opponent"),
            request_id=shooting.request_id,
            result_id="retained-shot-wrong-owner",
            payload={},
        )
    assert pending(session) == shooting
    retained_snapshot = (
        (session.lifecycle.to_payload(), session.to_persistence_payload()) if accept else None
    )
    declare_shooting(session, shooting, weapon_rows(shooting)[:1], (new_enemy.unit_instance_id,))
    finish_attacks(session)
    if retained_snapshot is not None:
        initial, saved = retained_snapshot
        restored = LocalGameSession.from_persistence_payload(saved)
        resumed = pending(restored)
        assert resumed == shooting
        declare_shooting(restored, resumed, weapon_rows(resumed)[:1], (new_enemy.unit_instance_id,))
        finish_attacks(restored)
        assert restored.to_persistence_payload() == session.to_persistence_payload()
        replay = ReplayRunner.from_payload(
            ReplayArtifact.capture(
                artifact_id="noise-marines-retained-shot",
                initial_lifecycle_payload=initial,
                final_lifecycle=session.lifecycle,
            ).to_payload()
        ).run()
        assert replay.reproduced_exactly, replay
    (shot,) = events(session, "out_of_phase_shooting_declaration_accepted")
    assert shot["parent_phase"] == "fight"
    assert shot["unit_instance_id"] == shooter.unit_instance_id
    for _ in range(12):
        request = begin(session)
        assert request.decision_type != "select_catalog_post_shoot_hit_target_effect"
        if request.decision_type == "select_fight_activation":
            break
        finite_default(session)
    else:
        raise AssertionError("Fight selection did not resume after the retained shot.")
    assert any(
        completed["sequence_id"] == shot["attack_sequence_id"]
        for completed in events(session, "attack_sequence_completed")
    )
    assert not events(session, "catalog_post_shoot_hit_target_effect_requested")
    request = select_fight(session, fighter.unit_instance_id)
    assert request.decision_type == "select_fight_activation_ability"
    decline, use = request.options
    assert use.option_id == "use:sensational_performance"
    assert isinstance(use.payload, dict)
    assert use.payload["replay_payload"] == {
        "track_friendly_fight_attacks": True,
        "forbidden_melee_target_unit_instance_ids": sorted(
            [engaged_at_start.unit_instance_id, new_enemy.unit_instance_id]
        ),
    }
    choose(session, use.option_id if accept else decline.option_id, result_id="sensational-choice")
    targets = melee_target_unit_ids(
        scenario=scenario(state),
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        unit_instance_id=fighter.unit_instance_id,
        state=state,
    )
    assert own_target.unit_instance_id in targets
    assert (engaged_at_start.unit_instance_id in targets) is not accept
    shot_and_fresh = (new_enemy.unit_instance_id, untouched_enemy.unit_instance_id)
    history_candidates = current_fight_attack_targets_after_activation_restrictions(
        state=state, unit_instance_id=fighter.unit_instance_id, target_ids=shot_and_fresh
    )
    assert (new_enemy.unit_instance_id in history_candidates) is not accept
    profile = next(
        wargear.weapon_profiles[0]
        for wargear in definitions.package.army_catalog.wargear
        if wargear.wargear_id == "000004078:close-combat-weapon"
    )
    modifiers = _runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    profile_context = WeaponProfileModifierContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id=fighter.unit_instance_id,
        attacker_model_instance_id=fighter.own_model_ids()[0],
        target_unit_instance_id=own_target.unit_instance_id,
        weapon_profile=profile,
    )
    actual = modifiers.modified_weapon_profile(profile_context)
    assert actual.strength.final == profile.strength.final + int(accept)
    assert actual.armor_penetration.final == profile.armor_penetration.final - int(accept)

    _finish_sensational_fight_activation(session)
    assert state.current_battle_phase is BattlePhase.FIGHT
    assert modifiers.modified_weapon_profile(profile_context) == actual
    later = select_fight(session, teammate.unit_instance_id)
    if later.decision_type == "select_fight_activation_ability":
        choose(session, "decline_fight_activation_ability", result_id="later-fighter-decline")
    _finish_sensational_fight_activation(session)
    history = session.lifecycle.decision_controller
    first, second = (
        melee_declaration_proposal_from_payload(event["proposal"])
        for event in events(session, "melee_declaration_accepted")
    )
    assert first.unit_instance_id == fighter.unit_instance_id
    assert second.unit_instance_id == teammate.unit_instance_id
    for declared, target in ((first, own_target), (second, untouched_enemy)):
        assert {
            allocation.target_unit_instance_id
            for weapon in declared.declarations
            for allocation in weapon.target_allocations
        } == {target.unit_instance_id}
    assert state.current_battle_phase is BattlePhase.FIGHT
    _assert_sensational_retained_shooting_targets(
        session.lifecycle,
        fighter,
        untouched_enemy,
        own_target,
        restricted=accept,
    )

    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.phase_end(
            battle_round=1, phase=BattlePhase.FIGHT, player_id="owner"
        )
    )
    expired = modifiers.modified_weapon_profile(profile_context)
    assert expired.strength == profile.strength
    assert expired.armor_penetration == profile.armor_penetration
    assert (
        current_fight_attack_targets_after_activation_restrictions(
            state=state,
            unit_instance_id=fighter.unit_instance_id,
            target_ids=shot_and_fresh,
            event_log=history.event_log,
        )
        == shot_and_fresh
    )
    assert engaged_at_start.unit_instance_id in melee_target_unit_ids(
        scenario=scenario(state),
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        unit_instance_id=fighter.unit_instance_id,
        state=state,
    )


@pytest.mark.parametrize(
    ("command_points", "option_id", "expected_cost"),
    [(0, "use_discount", 0), (1, "use_discount", 0), (1, "decline_discount", 1)],
    ids=("discount-required", "use", "decline"),
)
def test_master_of_the_pageant_commits_only_the_chosen_discount(
    command_points: int, option_id: str, expected_cost: int
) -> None:
    lifecycle = _court_battle_lifecycle()
    state = lifecycle.state
    assert state is not None
    result = _court_stratagem_decision_result(
        lifecycle,
        stratagem_id=court_stratagems.SINUOUS_BREACH_ID,
        target_unit_id="army-alpha:fulgrim-1",
        phase=BattlePhase.MOVEMENT,
        command_points=command_points,
        active_player_id="player-a",
        trigger_kind=TimingTriggerKind.START_PHASE,
        trigger_payload=None,
    )
    pending_cost = lifecycle.submit_decision(result).decision_request
    assert pending_cost is not None
    assert pending_cost.decision_type == "select_stratagem_cost_modifier_option"
    assert state.command_point_total("player-a") == command_points
    assert state.stratagem_use_records == []
    assert {option.option_id for option in pending_cost.options} == (
        {"use_discount"} if command_points == 0 else {"use_discount", "decline_discount"}
    )
    saved = lifecycle.to_payload()
    restored = GameLifecycle.from_payload(saved)
    assert restored.to_payload() == saved
    assert restored.pending_decision_request() == pending_cost
    for run in (lifecycle, restored):
        LocalGameSession(run).submit_option(
            request_id=pending_cost.request_id, result_id="pageant-cost-choice", option_id=option_id
        )
    assert lifecycle.to_payload() == restored.to_payload()
    (use,) = state.stratagem_use_records
    assert use.command_point_cost == expected_cost
    assert state.command_point_total("player-a") == command_points - expected_cost
    assert bool(use.command_point_modifier_ids) == (option_id == "use_discount")


def test_master_of_the_pageant_movement_offer_uses_real_attached_rules_unit() -> None:
    session = new_session()
    lifecycle = session.lifecycle
    state = lifecycle.state
    assert state is not None
    config = lifecycle.config
    armies = tuple(
        muster_army(
            catalog=config.army_catalog,
            request=request,
            model_geometries=config.model_geometries,
        )
        for request in config.army_muster_requests
    )
    for army in armies:
        state.record_army_definition(army)
    bundle = build_runtime_content_bundle_for_armies(config=config, armies=armies)
    formation = rules_unit_view_by_id(
        state=state, unit_instance_id="attached-unit:court-a:flawless-blades-lucius"
    )
    assert formation.component_unit_instance_ids == (
        "court-a:flawless-blades-lucius",
        "court-a:lucius",
    )

    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    _prepare_battle_phase(state, phase=BattlePhase.MOVEMENT, active_player_id="player-a")
    state.movement_phase_state = MovementPhaseState(battle_round=1, active_player_id="player-a")
    _grant_cp(state, player_id="player-a", amount=1)
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id="player-a",
        trigger_kind=TimingTriggerKind.DURING_PHASE,
        timing_window_id="movement-preselection:round-1:player-player-a:selected-0",
    )
    index = bundle.stratagem_indexes_by_player_id["player-a"]
    costs = bundle.stratagem_cost_modifier_registry
    status = request_phase_preselection_stratagem(
        state=state,
        decisions=lifecycle.decision_controller,
        stratagem_index=index,
        cost_modifiers=costs,
        context=context,
    )
    assert status is not None
    pending_request = status.decision_request
    assert pending_request is not None
    sinuous = next(
        row.definition
        for row in index.records_for(TimingTriggerKind.DURING_PHASE)
        if row.definition.stratagem_id == court_stratagems.SINUOUS_BREACH_ID
        and row.definition.timing.phase is BattlePhase.MOVEMENT
    )
    prefix = f"use-stratagem:{sinuous.stratagem_id}:target:"
    offered_ids = {option.option_id for option in pending_request.options}
    assert f"{prefix}court-a:fulgrim" in offered_ids
    forbidden_option = f"{prefix}{formation.unit_instance_id}"
    assert forbidden_option not in offered_ids
    with pytest.raises(DecisionError, match="finite action space"):
        session.submit_option(
            request_id=pending_request.request_id,
            option_id=forbidden_option,
            result_id="pageant-forbidden-formation",
        )
    assert lifecycle.pending_decision_request() == pending_request
    assert state.command_point_total("player-a") == 1

    with pytest.raises(GameLifecycleError, match="Rules unit_instance_id is unknown"):
        costs.modified_command_point_cost(
            StratagemCostModifierContext(
                state=state,
                definition=sinuous,
                eligibility_context=context,
                target_binding=StratagemTargetBinding(
                    target_kind=sinuous.target_spec.target_kind,
                    target_player_id="player-a",
                    target_unit_instance_id="attached-unit:court-a:unknown",
                ),
                effect_selection=None,
                base_command_point_cost=1,
                preview_optional_discounts=True,
            )
        )


def test_catalytic_stimulus_uses_one_native_d6(monkeypatch: pytest.MonkeyPatch) -> None:
    from warhammer40k_core.core.dice import DiceRollSpec, DiceRollState
    from warhammer40k_core.engine import stratagems_generic_rule_ir
    from warhammer40k_core.engine.decision import DiceRollManager

    class FixedDistanceRollManager(DiceRollManager):
        def roll(self, spec: DiceRollSpec) -> DiceRollState:
            assert spec.roll_type == "generic_rule_ir_triggered_normal_move"
            return self.roll_fixed(spec, (5,))

    monkeypatch.setattr(stratagems_generic_rule_ir, "DiceRollManager", FixedDistanceRollManager)
    lifecycle = _court_battle_lifecycle()
    target = "army-alpha:fulgrim-1"
    result = _court_stratagem_decision_result(
        lifecycle,
        stratagem_id=court_stratagems.CATALYTIC_STIMULUS_ID,
        target_unit_id=target,
        phase=BattlePhase.SHOOTING,
        command_points=1,
        active_player_id="player-b",
        trigger_kind=TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT,
        trigger_payload={WOUND_LOSS_TARGET_UNIT_CONTEXT_KEY: [target]},
    )
    status = lifecycle.submit_decision(result)
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    (movement,) = events(
        LocalGameSession(lifecycle), "generic_stratagem_triggered_normal_move_requested"
    )
    assert isinstance(roll := movement["distance_roll"], dict)
    assert isinstance(original := roll["original_result"], dict)
    assert isinstance(spec := original["spec"], dict)
    assert spec["expression"] == {"quantity": 1, "sides": 6, "modifier": 0}
    assert original["values"] == [5]
    assert movement["max_distance_inches"] == 5


def test_prideful_superiority_returns_after_passing_opening_fight_window() -> None:
    definitions = Section02Definitions(court_of_slaughter_anvanth_2026_08.catalog_package(), 0.0)
    state, first, _ = engaged_case(definitions)
    later = definitions.unit("000004077", identity="fulgrim")
    other_enemy = definitions.unit("000004078", army_id="enemy", identity="other-enemy")
    add_native(state, later, (Pose.at(29, 12),))
    add_native(state, other_enemy, (Pose.at(32.5, 12),), enemy=True)
    state.record_persisting_effect(
        PersistingEffect(
            effect_id="fixture:charge",
            source_rule_id="core-rules:charge-move",
            owner_player_id="owner",
            target_unit_instance_ids=(first.unit_instance_id,),
            started_battle_round=1,
            started_phase=BattlePhase.CHARGE,
            expiration=EffectExpiration.end_turn(battle_round=1, player_id="owner"),
            effect_payload={"effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND},
        )
    )
    for i, army in enumerate(state.army_definitions):
        state.army_definitions[i] = replace(
            army,
            detachment_selection=replace(
                army.detachment_selection,
                faction_id="emperors-children",
                detachment_ids=(
                    ("court-of-the-phoenician",)
                    if army.player_id == "owner"
                    else ("spectacle-of-slaughter",)
                ),
            ),
        )
    checkpoint(state, FightPhaseStepKind.FIGHT)
    state.gain_command_points(
        player_id="owner",
        amount=2,
        source_id="fixture",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    session = fight_session_for(definitions, state)
    _apply_battle_formation_hooks_from_bundle(session.lifecycle)
    opening = begin(session)
    assert opening.decision_type == "use_stratagem"
    assert any("PRIDEFUL SUPERIORITY" in option.label for option in opening.options)
    choose(session, "decline_stratagem_window", result_id="prideful-decline-opening")
    request = select_fight(session, first.unit_instance_id)
    if request.decision_type == "select_fight_activation_ability":
        choose(session, request.options[0].option_id, result_id="prideful-decline-performance")
    for _ in range(80):
        request = decline_moves(session)
        if request.decision_type == "use_stratagem":
            context = stratagem_window_context_from_request(request)
            if context.trigger_kind is TimingTriggerKind.DURING_PHASE:
                break
            choose(session, "decline_stratagem_window", result_id=f"{request.request_id}:pass")
        elif request.decision_type == "submit_melee_declaration":
            status = declare_melee(session)
            assert status.status_kind is not LifecycleStatusKind.INVALID, status
        elif request.is_parameterized_submission_request():
            assert request.decision_type == "submit_stratagem_target_proposal", request.to_payload()
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"{request.request_id}:decline",
                payload={"submission_kind": "decline_stratagem_window"},
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status
        else:
            finite_default(session)
    else:
        raise AssertionError("Fight did not reach a later Stratagem window")

    assert (
        stratagem_window_context_from_request(request).trigger_kind
        is TimingTriggerKind.DURING_PHASE
    )
    prideful = tuple(option for option in request.options if "PRIDEFUL SUPERIORITY" in option.label)
    assert prideful
    assert all(first.unit_instance_id not in option.option_id for option in prideful)
    option = next(o for o in prideful if later.unit_instance_id in o.option_id)
    cost = choose(session, option.option_id, result_id="prideful-late-use")
    assert cost.decision_type == "select_stratagem_cost_modifier_option"
    choose(session, "use_discount", result_id="prideful-late-fulgrim-discount")
    (record,) = state.stratagem_use_records
    assert record.command_point_cost == 1
    assert state.command_point_total("owner") == 1


@pytest.mark.parametrize("accept", [True, False], ids=("use", "decline"))
def test_euphoric_inspiration_grants_charge_rerolls_only_inside_its_aura(accept: bool) -> None:
    lifecycle = _court_battle_lifecycle()
    state = lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    source = "army-alpha:daemon-prince-1"
    nearby = "army-alpha:lord-exultant-1"
    distant = "army-alpha:soulstain-1"

    def place(unit_id: str, x: float) -> None:
        assert state.battlefield_state is not None
        size = len(state.battlefield_state.unit_placement_by_id(unit_id).model_placements)
        _replace_unit_poses(
            state,
            unit_instance_id=unit_id,
            poses=tuple(
                Pose.at(x + 1.5 * (model % 2), 10 + 1.5 * (model // 2)) for model in range(size)
            ),
        )

    place(source, 10.0)
    place(nearby, 14.0)
    place(distant, 25.0)
    place("army-beta:enemy-character-1", 19.0)
    _prepare_battle_phase(state, phase=BattlePhase.CHARGE, active_player_id="player-a")
    _grant_cp(state, player_id="player-a", amount=1)
    bundle = _runtime_content_bundle(lifecycle)
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id="player-a",
        trigger_kind=TimingTriggerKind.DURING_PHASE,
    )
    records = tuple(
        record
        for record in bundle.stratagem_indexes_by_player_id["player-a"].records_for(
            TimingTriggerKind.DURING_PHASE
        )
        if record.definition.stratagem_id == court_stratagems.EUPHORIC_INSPIRATION_ID
    )
    request_phase_stratagem_opportunity(
        state=state,
        decisions=lifecycle.decision_controller,
        cost_modifiers=bundle.stratagem_cost_modifier_registry,
        context=context,
        records=records,
        status="preselection",
    )
    session = LocalGameSession(lifecycle)
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    aura_options = [option for option in request.options if "EUPHORIC INSPIRATION" in option.label]
    assert any(source in option.option_id for option in aura_options)
    assert all(nearby not in option.option_id for option in aura_options)
    use_option = next(option.option_id for option in aura_options if source in option.option_id)
    invalid = use_option.replace(source, nearby)
    assert invalid != use_option
    with pytest.raises(DecisionError):
        session.submit_option(
            request_id=request.request_id, result_id="aura-invalid", option_id=invalid
        )

    def has_permission(game: GameState, unit_id: str) -> bool:
        return (
            source_backed_reroll_permission_context_for_unit(
                state=game,
                player_id="player-a",
                unit_instance_id=unit_id,
                roll_type="charge_roll",
                timing_window="after_charge_roll",
            )
            is not None
        )

    assert not has_permission(state, nearby)
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    choice = use_option if accept else "decline_stratagem_window"
    for game in (session, restored):
        status = game.submit_option(
            request_id=request.request_id, result_id="aura-choice", option_id=choice
        )
        assert status.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }
        restored_state = game.lifecycle.state
        assert restored_state is not None
        assert restored_state.command_point_total("player-a") == int(not accept)
        assert bool(restored_state.stratagem_use_records) is accept
        if accept:
            assert restored_state.current_battle_phase is BattlePhase.CHARGE
        assert has_permission(restored_state, nearby) is accept
        assert not has_permission(restored_state, distant)
    assert session.to_persistence_payload() == restored.to_persistence_payload()
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="euphoric-inspiration")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.phase_end(
            battle_round=state.battle_round, phase=BattlePhase.CHARGE, player_id="player-a"
        )
    )
    assert not has_permission(state, nearby)


def _court_place_models_for_rule_range(state: GameState, unit_id: str, x: float) -> None:
    assert state.battlefield_state is not None
    size = len(state.battlefield_state.unit_placement_by_id(unit_id).model_placements)
    _replace_unit_poses(
        state,
        unit_instance_id=unit_id,
        poses=tuple(
            Pose.at(x + 1.5 * (index % 2), 10 + 1.5 * (index // 2)) for index in range(size)
        ),
    )


@pytest.mark.parametrize("accept", [True, False], ids=("use", "decline"))
def test_soulstain_selects_one_enemy_at_the_bearer_and_modifies_its_test(accept: bool) -> None:
    lifecycle = _court_battle_lifecycle()
    state = lifecycle.state
    assert state is not None
    source = "army-alpha:soulstain-1"
    target = "army-beta:enemy-character-1"
    _court_place_models_for_rule_range(state, source, 10.0)
    _court_place_models_for_rule_range(state, target, 7.0)
    _prepare_battle_phase(state, phase=BattlePhase.FIGHT, active_player_id="player-a")
    state.fight_phase_state = None

    session = LocalGameSession(lifecycle)
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    assert request.decision_type == "select_faction_rule_fight_phase_start_option"
    assert request.actor_id == "player-a"
    assert isinstance(request.payload, dict)
    assert request.payload["source_model_instance_id"] == f"{source}:core-boyz-like:001"
    assert request.payload["available_target_unit_instance_ids"] == [target]
    (use,) = [
        option for option in request.options if option.option_id.endswith(f":target:{target}")
    ]
    (decline,) = [option for option in request.options if option.option_id.endswith(":decline")]
    with pytest.raises(DecisionError):
        session.submit_option(
            request_id=request.request_id,
            result_id="soulstain-invalid",
            option_id=use.option_id.replace(target, "army-alpha:lord-exultant-1"),
        )

    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for run in (session, restored):
        outcome = run.submit_option(
            request_id=request.request_id,
            result_id="soulstain-choice",
            option_id=use.option_id if accept else decline.option_id,
        )
        assert outcome.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }
        resolved = [
            event
            for event in run.lifecycle.decision_controller.event_log.records
            if event.event_type == "catalog_selected_target_battle_shock_resolved"
        ]
        if accept:
            (event,) = resolved
            assert isinstance(event.payload, dict)
            assert event.payload["target_unit_instance_id"] == target
            result = event.payload["battle_shock_result"]
            assert isinstance(result, dict)
            modified_roll = result["modified_roll"]
            assert isinstance(modified_roll, dict)
            raw_roll = modified_roll["unmodified"]
            assert isinstance(raw_roll, dict)
            raw_total = raw_roll["value"]
            assert isinstance(raw_total, int)
            assert result["total"] == raw_total - 1
        else:
            assert resolved == []
    assert session.to_persistence_payload() == restored.to_persistence_payload()
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="soulstain")).run()
    assert replay.reproduced_exactly, replay.diagnostics


@pytest.mark.parametrize(
    ("bearing_unit", "melee", "expected"),
    [
        pytest.param(True, True, True, id="bearer-melee"),
        pytest.param(True, False, False, id="bearer-ranged"),
        pytest.param(False, True, False, id="unrelated-melee"),
    ],
)
def test_tears_of_the_phoenix_applies_only_three_melee_modifier_permissions(
    bearing_unit: bool, melee: bool, expected: bool
) -> None:
    lifecycle = _court_battle_lifecycle()
    state = lifecycle.state
    assert state is not None
    unit_id = "army-alpha:tears-1" if bearing_unit else "army-alpha:lord-exultant-1"
    model_id = f"{unit_id}:core-boyz-like:001"
    profile = _court_blade_profile() if melee else _court_shoota_profile()
    context = ModifierPermissionAttackContext(
        attacking_unit_instance_id=unit_id,
        attacker_model_instance_id=model_id,
        target_unit_instance_id="army-beta:enemy-character-1",
        subject_role="attacker",
        source_phase=BattlePhase.FIGHT if melee else BattlePhase.SHOOTING,
        weapon_profile=profile,
        attack_strength=None,
        target_toughness=None,
    )
    selected = {
        ModifierIgnoreKind.WEAPON_SKILL_CHARACTERISTIC,
        ModifierIgnoreKind.HIT_ROLL,
        ModifierIgnoreKind.WOUND_ROLL,
    }
    save = lifecycle.to_payload()
    restored = GameLifecycle.from_payload(save)
    assert restored.to_payload() == save
    for run in (lifecycle, restored):
        run_state = run.state
        assert run_state is not None
        index = _runtime_content_bundle(run).ability_indexes_by_player_id["player-a"]
        actual = {
            kind
            for kind in ModifierIgnoreKind
            if modifier_ignore_permissions_for_subject(
                state=run_state,
                ability_index=index,
                unit_instance_id=unit_id,
                kind=kind,
                model_instance_id=model_id,
                weapon_profile_id=profile.profile_id,
                attack_context=context,
            )
        }
        assert actual == (selected if expected else set())


@pytest.mark.parametrize("ignore", [True, False], ids=("ignore", "keep"))
def test_tears_of_the_phoenix_native_fight_modifier_choice_replays(ignore: bool) -> None:
    lifecycle = _court_battle_lifecycle(with_melee=True)
    state = lifecycle.state
    assert state is not None
    unit_id = "army-alpha:tears-1"
    _court_place_models_for_rule_range(state, unit_id, 10.0)
    target = "army-beta:enemy-character-1"
    _court_place_models_for_rule_range(state, target, 7.0)
    _prepare_battle_phase(state, phase=BattlePhase.FIGHT, active_player_id="player-a")
    state.record_persisting_effect(
        PersistingEffect(
            effect_id="fixture:tears-fights-first",
            source_rule_id="core-rules:charge-move",
            owner_player_id="player-a",
            target_unit_instance_ids=(unit_id,),
            started_battle_round=state.battle_round,
            started_phase=BattlePhase.CHARGE,
            expiration=EffectExpiration.end_turn(
                battle_round=state.battle_round, player_id="player-a"
            ),
            effect_payload={"effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND},
        )
    )
    effect = generic_effect(
        effect_id="fixture:tears-skill-penalty",
        owner_player_id="player-a",
        target_unit_instance_ids=(unit_id,),
        target_kind="this_unit",
        effect_kind="modify_characteristic",
        parameters={"characteristic": "weapon_skill", "delta": 1},
    )
    payload = effect.effect_payload
    assert isinstance(payload, dict)
    context = payload["context"]
    assert isinstance(context, dict)
    state.record_persisting_effect(
        replace(
            effect,
            started_phase=BattlePhase.FIGHT,
            effect_payload={**payload, "context": {**context, "phase": BattlePhase.FIGHT.value}},
            expiration=EffectExpiration.end_phase(
                battle_round=state.battle_round, phase=BattlePhase.FIGHT, player_id="player-a"
            ),
        )
    )

    checkpoint(state, FightPhaseStepKind.FIGHT, engaged_ids=(unit_id, target))
    session = LocalGameSession(lifecycle)
    select_fight(session, unit_id)
    request = reach_modifier_request(session)
    assert request.actor_id == "player-a"
    assert isinstance(request.payload, dict)
    subject = request.payload["subject"]
    assert isinstance(subject, dict)
    assert subject["kind"] == "weapon_skill_characteristic"
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    option_id = "ignore-remaining" if ignore else "keep-remaining"
    (option,) = [item for item in request.options if item.option_id == option_id]
    assert isinstance(option.payload, dict)
    assert bool(option.payload["ignored_modifier_ids"]) is ignore
    for run in (session, restored):
        outcome = run.submit_option(
            request_id=request.request_id, result_id="tears-modifier-choice", option_id=option_id
        )
        assert outcome.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }
    assert session.to_persistence_payload() == restored.to_persistence_payload()
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="tears-fight")).run()
    assert replay.reproduced_exactly, replay.diagnostics


def _court_timing_shooting_session(
    *, defend: bool
) -> tuple[LocalGameSession, GameState, str, str, str]:
    definitions = Section02Definitions(court_of_slaughter_anvanth_2026_08.catalog_package(), 0.0)
    first = definitions.unit("000004088", identity="first-shooter")
    enemy = definitions.unit("000004086", identity="target", army_id="enemy")
    later = definitions.unit("000004078", identity="unselected-shooter")
    state = combat_state(definitions, first, target=enemy)
    add_native(state, later, (Pose.at(13, 26),))
    actor = "opponent" if defend else "owner"
    session = _court_spectacle_phase_session(
        definitions, state, court_player_id=actor, initial_cp=0
    )
    session.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    _grant_cp(state, player_id=actor, amount=1)
    anchor(Scene(session, state, {}))
    return (
        session,
        state,
        first.unit_instance_id,
        enemy.unit_instance_id,
        (enemy.unit_instance_id if defend else later.unit_instance_id),
    )


@pytest.mark.parametrize(
    ("phase", "active", "stratagem", "first", "target"),
    [
        (BattlePhase.MOVEMENT, "player-a", "SINUOUS BREACH", "fulgrim-1", "daemon-prince-1"),
        (BattlePhase.CHARGE, "player-a", "SINUOUS BREACH", "fulgrim-1", "daemon-prince-1"),
        (
            BattlePhase.SHOOTING,
            "player-a",
            "CLOSE-QUARTERS EXCRUCIATION",
            "lord-exultant-1",
            "daemon-prince-1",
        ),
        (
            BattlePhase.SHOOTING,
            "player-b",
            "CONTEMPTUOUS DISREGARD",
            "enemy-character-1",
            "daemon-prince-1",
        ),
        (BattlePhase.FIGHT, "player-a", "CONTEMPTUOUS DISREGARD", "fulgrim-1", "fulgrim-1"),
    ],
    ids=(
        "sinuous-movement",
        "sinuous-charge",
        "close-quarters",
        "contempt-shooting",
        "contempt-fight",
    ),
)
def test_court_phase_stratagems_return_after_an_ordinary_activation(
    phase: BattlePhase, active: str, stratagem: str, first: str, target: str
) -> None:
    if phase is BattlePhase.SHOOTING:
        defend = active == "player-b"
        session, state, first_id, shot_target, target_id = _court_timing_shooting_session(
            defend=defend
        )
        owner = "opponent" if defend else "owner"
        active = "owner"
    else:
        owner = "player-a"
        lifecycle = _court_battle_lifecycle()
        battle_state = lifecycle.state
        assert battle_state is not None
        state = battle_state
        first_id = f"army-alpha:{first}" if active == "player-a" else f"army-beta:{first}"
        target_id = f"army-alpha:{target}"
        _court_place_models_for_rule_range(state, "army-alpha:fulgrim-1", 10.0)
        _court_place_models_for_rule_range(state, "army-alpha:daemon-prince-1", 13.5)
        _court_place_models_for_rule_range(state, "army-alpha:lord-exultant-1", 24.0)
        _court_place_models_for_rule_range(
            state, "army-beta:enemy-character-1", 7.0 if phase is BattlePhase.FIGHT else 18.0
        )
        _prepare_battle_phase(state, phase=phase, active_player_id=active)
        if phase is BattlePhase.FIGHT:
            state.record_persisting_effect(
                PersistingEffect(
                    effect_id="fixture:court-late-fights-first",
                    source_rule_id="core-rules:charge-move",
                    owner_player_id="player-a",
                    target_unit_instance_ids=(first_id,),
                    started_battle_round=state.battle_round,
                    started_phase=BattlePhase.CHARGE,
                    expiration=EffectExpiration.end_turn(
                        battle_round=state.battle_round, player_id="player-a"
                    ),
                    effect_payload={"effect_kind": CHARGE_FIGHTS_FIRST_EFFECT_KIND},
                )
            )
            checkpoint(
                state,
                FightPhaseStepKind.FIGHT,
                engaged_ids=(first_id, "army-beta:enemy-character-1"),
            )
        _grant_cp(state, player_id="player-a", amount=1)
        session = LocalGameSession(lifecycle)
        shot_target = None

    activation_selected = False
    opening_offered = False
    for _ in range(40):
        request = begin(session)
        assert state.current_battle_phase is phase, request
        if request.decision_type == "use_stratagem":
            matching = [option for option in request.options if option.label.startswith(stratagem)]
            context = stratagem_window_context_from_request(request)
            if (
                matching
                and activation_selected
                and context.trigger_kind is TimingTriggerKind.DURING_PHASE
            ):
                break
            if matching and not activation_selected:
                opening_offered = True
            choose(session, "decline_stratagem_window", result_id=f"{request.request_id}:pass")
        elif request.decision_type == "select_movement_unit":
            choose(session, first_id, result_id="court-first-movement")
            activation_selected = True
        elif request.decision_type == "select_movement_action":
            choose(session, "remain_stationary", result_id="court-first-remain")
        elif request.decision_type == "select_charging_unit":
            option = next(
                option
                for option in request.options
                if isinstance(option.payload, dict)
                and option.payload.get("unit_instance_id") == first_id
                and option.payload.get("take_to_the_skies") is False
            )
            choose(session, option.option_id, result_id="court-first-charge")
            activation_selected = True
        elif request.decision_type == "select_charge_targets":
            choose(session, "decline_charge_targets", result_id="court-first-charge-targets")
        elif request.decision_type == "select_shooting_unit":
            declaration = shooting_request(session, first_id)
            rows = weapon_rows(declaration)
            assert shot_target is not None
            declare_shooting(session, declaration, rows, (shot_target, *([None] * (len(rows) - 1))))
            finish_attacks(session)
            assert state.shooting_phase_state is not None
            assert first_id in state.shooting_phase_state.shot_unit_ids
            activation_selected = True
        elif request.decision_type == "select_fight_activation":
            select_fight(session, first_id)
            activation_selected = True
        elif request.decision_type == "submit_melee_declaration":
            assert (
                declare_melee(session, attack=False).status_kind is not LifecycleStatusKind.INVALID
            )
        elif request.decision_type == "start_mission_action":
            choose(session, "continue_to_shooting", result_id=f"{request.request_id}:pass-mission")
        elif request.decision_type == "select_fight_activation_ability":
            option = next(item for item in request.options if "decline" in item.option_id)
            choose(session, option.option_id, result_id=f"{request.request_id}:pass-ability")
        else:
            submit_fixture_request(session, request)
    else:
        raise AssertionError("Court Stratagem did not reopen after the first ordinary activation.")

    assert opening_offered
    assert request.actor_id == owner
    assert context.active_player_id == active
    (use,) = [option for option in matching if target_id in option.option_id]
    if stratagem != "CONTEMPTUOUS DISREGARD":
        assert all(first_id not in option.option_id for option in matching)
        with pytest.raises(DecisionError):
            session.submit_option(
                request_id=request.request_id,
                result_id="court-illegal-prior-selection",
                option_id=use.option_id.replace(target_id, first_id),
            )

    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    declined = LocalGameSession.from_persistence_payload(saved)
    choose(declined, "decline_stratagem_window", result_id="court-late-decline")
    declined_state = declined.lifecycle.state
    assert declined_state is not None
    assert declined_state.stratagem_use_records == []
    assert declined_state.command_point_total(owner) == 1
    for run in (session, restored):
        result = run.submit_option(
            request_id=request.request_id, result_id="court-late-use", option_id=use.option_id
        )
        assert result.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }
        live = run.lifecycle.state
        assert live is not None
        (record,) = live.stratagem_use_records
        assert record.targeted_unit_instance_ids == (target_id,)
        assert record.effects_resolved
        assert live.command_point_total(owner) == 0
    assert session.to_persistence_payload() == restored.to_persistence_payload()
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="court-late-window")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics


@pytest.mark.parametrize(
    ("defend", "target_sheet", "distance", "expected"),
    [
        (True, "000004078", 8.0, -1),
        (True, "000004086", 8.0, 0),
        (False, "000004078", 12.0, 1),
        (False, "000004078", 12.25, 0),
    ],
    ids=("contempt-stronger", "contempt-not-stronger", "close-at-12", "close-beyond-12"),
)
def test_court_shooting_stratagem_reaches_native_attack_resolution(
    defend: bool, target_sheet: str, distance: float, expected: int
) -> None:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    definitions = Section02Definitions(
        replace(package, army_catalog=october_catalog(package.army_catalog)), 0.0
    )
    shooter = definitions.unit("000004078" if defend else "000004086", identity="shooter")
    target = definitions.unit(target_sheet, identity="target", army_id="enemy")
    start = Pose.at(10, 3)
    (attacker_model,) = geometry(shooter, (start,))
    (defender_model,) = geometry(target, (start,), enemy=True)
    assert isinstance(attacker_model.base, CircularBase)
    assert isinstance(defender_model.base, CircularBase)
    target_x = 10 + distance + attacker_model.base.radius + defender_model.base.radius
    target_pose = Pose.at(target_x, 3)
    (defender_model,) = geometry(target, (target_pose,), enemy=True)
    assert isclose(attacker_model.range_to(defender_model), distance, rel_tol=0.0, abs_tol=1e-9)
    state = combat_state(definitions, shooter, target=target, distance=target_x - 10)
    player = "opponent" if defend else "owner"
    session = _court_spectacle_phase_session(
        definitions, state, court_player_id=player, initial_cp=0
    )
    session.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    set_pose(state, shooter, (start,))
    set_pose(state, target, (target_pose,), enemy=True)
    title = "CONTEMPTUOUS DISREGARD" if defend else "CLOSE-QUARTERS EXCRUCIATION"
    recipient = target if defend else shooter
    _grant_cp(state, player_id=player, amount=1)
    anchor(Scene(session, state, {}))
    # Advance through the public phase until the issued Stratagem and shooting decisions.
    used = False
    for _ in range(12):
        request = begin(session)
        if request.decision_type == "select_shooting_unit":
            break
        if request.decision_type == "use_stratagem":
            matching = [
                option
                for option in request.options
                if option.label.startswith(title) and recipient.unit_instance_id in option.option_id
            ]
            if matching:
                assert request.actor_id == player
                (use,) = matching
                choose(session, use.option_id, result_id=f"{request.request_id}:court-use")
                used = True
            else:
                choose(
                    session,
                    "decline_stratagem_window",
                    result_id=f"{request.request_id}:court-decline",
                )
        elif request.decision_type == "start_mission_action":
            choose(session, "continue_to_shooting", result_id=f"{request.request_id}:skip-action")
        else:
            submit_fixture_request(session, request)
    else:
        raise AssertionError("Native Shooting selection did not open.")
    assert used
    (use_record,) = state.stratagem_use_records
    assert use_record.targeted_unit_instance_ids == (recipient.unit_instance_id,)
    assert use_record.effects_resolved

    declaration = shooting_request(session, shooter.unit_instance_id)
    rows = weapon_rows(declaration)
    profile_id = (
        "000004078:plasma-pistol:standard" if defend else "000004086:infernal-cannon:standard"
    )
    (matching_row,) = [row for row in rows if row["weapon_profile_id"] == profile_id]
    declare_shooting(session, declaration, [matching_row], (target.unit_instance_id,))
    (accepted,) = events(session, "shooting_declaration_accepted")
    pools = accepted["attack_pools"]
    assert isinstance(pools, list)
    (pool,) = pools
    assert isinstance(pool, dict)
    assert pool["weapon_profile_id"] == profile_id
    assert pool["target_unit_instance_id"] == target.unit_instance_id
    profile = pool["weapon_profile"]
    assert isinstance(profile, dict)
    strength, ap = profile["strength"], profile["armor_penetration"]
    assert isinstance(strength, dict)
    assert isinstance(ap, dict)
    profile_bonus = 0 if defend else expected
    assert strength["final"] == (7 if defend else 5) + profile_bonus
    assert ap["final"] == (-2 if defend else -1) - profile_bonus

    finish_attacks(session)
    if defend:
        wounds = [
            step["payload"]
            for step in events(session, "attack_sequence_step")
            if step["step"] == "wound"
        ]
        assert wounds
        for wound in wounds:
            assert isinstance(wound, dict)
            assert wound["weapon_profile_id"] == profile_id
            assert wound["strength"] == 7
            assert wound["toughness"] == (5 if target_sheet == "000004078" else 10)
            assert wound["modifier"] == wound["capped_modifier"] == expected
