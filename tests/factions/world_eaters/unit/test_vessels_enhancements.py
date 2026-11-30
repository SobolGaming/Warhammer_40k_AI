"""Source-scoped Vessels Enhancement tests using legal development rosters."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import cast

import pytest
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle
from tests.fight_distance_helpers import set_fight_distance_step
from tests.order83_revival_helpers import revival_proposal
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tools.generate_berzerkers_development_catalog import (
    INTAKE_ID,
    INTAKE_VERSION,
    ROSTER_PATH,
    SNAPSHOT,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.dice import DiceRollResult, DiceRollState
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.core.ruleset_descriptor import (
    FightPhaseStepKind,
    MovementMode,
    RulesetDescriptor,
    TerrainFeatureKind,
)
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponKeyword
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import catalog_with_mfm_points
from warhammer40k_core.engine.battlefield_state import (
    ModelDisplacementKind,
    ModelPlacement,
    geometry_model_at_pose,
)
from warhammer40k_core.engine.catalog_any_phase_once_per_battle import (
    SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE,
)
from warhammer40k_core.engine.charge_budget_value import ChargeMovementBudget
from warhammer40k_core.engine.charge_declaration import ChargeRollRequest
from warhammer40k_core.engine.charge_movement_budget import current_charge_movement_budget
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionProvenance
from warhammer40k_core.engine.destruction_reaction_conditions import (
    optional_destruction_reaction_trigger_conditions_for_target,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
    rage_eternal,
)
from warhammer40k_core.engine.fight_resolution import fight_movement_maximum_distance_inches
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.movement_legality import MovementLegalityContext
from warhammer40k_core.engine.movement_proposals import ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.rule_frequency import RULE_FREQUENCY_LIMIT_CONSUMED_EVENT
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    ChargeRollModifierContext,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import (
    TerrainFeatureDefinition,
    TerrainFloorDefinition,
    TerrainWallDefinition,
)
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_vessels_enhancements_2026_09 as pack,
)
from warhammer40k_core.rules.wahapedia_bridge import build_wahapedia_canonical_bridge_artifacts
from warhammer40k_core.rules.wahapedia_bridge_defaults import ModelHeightOverride

FOOT = "000002624"
WINGS = "000002757"
SLAUGHTERBOUND = "slaughterbound"
FORMATION = "attached-unit:vessels-a:exalted-eightbound-1"
CONTROL = "vessels-a:eightbound-1"
LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-1"
FIXTURE_GEOMETRY_REFERENCE = "tests/factions/world_eaters/unit/test_vessels_enhancements.py"


@pytest.fixture(scope="module")
def v995_roster() -> PlayerArmyList:
    return load_player_army_list(ROSTER_PATH)


@pytest.fixture(scope="module")
def prince_rows(v995_roster: PlayerArmyList) -> tuple[PlayerArmyListUnit, ...]:
    raw = json.loads((SNAPSHOT / "Datasheets_keywords.json").read_bytes())["rows"]
    by_id = {
        row["fields"]["datasheet_id"]
        for row in raw
        if row["fields"]["keyword"].upper() == pack.DAEMON_PRINCE_KEYWORD
        and row["fields"]["is_faction_keyword"] == "false"
    }
    world_eaters = {
        row["fields"]["datasheet_id"]
        for row in raw
        if row["fields"]["keyword"].upper() == pack.WORLD_EATERS_FACTION_KEYWORD
        and row["fields"]["is_faction_keyword"] == "true"
    }
    assert by_id & world_eaters == {FOOT, WINGS}
    points = mfm_2026_10.faction_record(pack.WORLD_EATERS_FACTION_ID)
    models = json.loads((SNAPSHOT / "Datasheets_models.json").read_bytes())["rows"]
    result: list[PlayerArmyListUnit] = []
    for datasheet_id in sorted(by_id & world_eaters):
        (model,) = (
            item["fields"] for item in models if item["fields"]["datasheet_id"] == datasheet_id
        )
        slug = model["name"].lower().replace(" ", "-")
        (record,) = (record for record in points.units if record.unit_id == slug)
        result.append(
            PlayerArmyListUnit(
                selection=UnitMusterSelection(
                    unit_selection_id=slug,
                    datasheet_id=datasheet_id,
                    model_profile_selections=(
                        ModelProfileSelection(
                            model_profile_id=f"{datasheet_id}:{slug}", model_count=1
                        ),
                    ),
                ),
                declared_points=record.cost_brackets[0].rows[0].points,
            )
        )
    assert v995_roster.declared_total_points == 1985
    return tuple(result)


@pytest.fixture(scope="module")
def vessels_package(
    v995_roster: PlayerArmyList, prince_rows: tuple[PlayerArmyListUnit, ...]
) -> CanonicalCatalogPackage:
    base = build_catalog_package(v995_roster, retained_source_rows(v995_roster))
    prince_roster = replace(
        v995_roster,
        units=prince_rows,
        declared_total_points=sum(unit.declared_points for unit in prince_rows),
        attachment_declarations=(),
        dedicated_transport_manifests=(),
        warlord_selection=None,
    )
    rows = retained_source_rows(prince_roster)
    prince_package = build_canonical_catalog_report(
        package_id=INTAKE_ID,
        catalog_version=INTAKE_VERSION,
        source_artifacts=build_wahapedia_canonical_bridge_artifacts(
            source_artifacts=rows,
            bridge_package_id=INTAKE_ID,
            datasheet_ids=rows.datasheet_ids,
            height_overrides=tuple(
                ModelHeightOverride(
                    datasheet_id=prince.selection.datasheet_id,
                    model_name=prince.selection.unit_selection_id.replace("-", " "),
                    height=100,
                    height_units=GeometrySourceUnits.MILLIMETERS,
                    height_source_id="vessels-tests:provisional-prince-height",
                    height_document_reference=FIXTURE_GEOMETRY_REFERENCE,
                    reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
                    evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
                )
                for prince in prince_rows
            ),
        ),
    ).require_success()
    catalog = base.army_catalog
    catalog = catalog_with_mfm_points(
        catalog=replace(
            catalog,
            datasheets=(*catalog.datasheets, *prince_package.army_catalog.datasheets),
            wargear=(*catalog.wargear, *prince_package.army_catalog.wargear),
            detachments=tuple(
                replace(row, unit_datasheet_ids=(*row.unit_datasheet_ids, FOOT, WINGS))
                if row.detachment_id == pack.VESSELS_OF_WRATH_ID
                else row
                for row in catalog.detachments
            ),
        ),
        faction_id=pack.WORLD_EATERS_FACTION_ID,
        source_package=mfm_2026_10.source_package(),
    )
    return replace(
        base,
        army_catalog=catalog,
        model_geometries=(*base.model_geometries, *prince_package.model_geometries),
    )


def _scoped_roster(
    base: PlayerArmyList,
    units: tuple[PlayerArmyListUnit, ...],
    *,
    warlord: PlayerArmyListUnit,
    enhancement: tuple[str, PlayerArmyListUnit] | None = None,
    attach: bool = False,
) -> PlayerArmyList:
    assignments: tuple[EnhancementAssignment, ...] = ()
    if enhancement is not None:
        enhancement_id, bearer = enhancement
        slug = (
            "archslaughterer" if enhancement_id == pack.ARCHSLAUGHTERER_ID else "gateways-to-glory"
        )
        (mfm,) = (
            row
            for detachment in mfm_2026_10.faction_record(base.faction_id).detachments
            if detachment.detachment_id == pack.VESSELS_OF_WRATH_ID
            for row in detachment.enhancements
            if row.enhancement_id == slug
        )
        assignments = (
            EnhancementAssignment(
                enhancement_id=enhancement_id,
                model_index=1,
                model_profile_id=bearer.selection.model_profile_selections[0].model_profile_id,
                target_unit_selection_id=bearer.selection.unit_selection_id,
                source_id=mfm.source_id,
            ),
        )
        units = tuple(
            replace(unit, declared_points=unit.declared_points + mfm.points)
            if unit == bearer
            else unit
            for unit in units
        )
    return replace(
        base,
        army_list_id="vessels-enhancements-test",
        name="Vessels Enhancement test",
        detachment_selection=replace(
            base.detachment_selection,
            enhancement_ids=tuple(assignment.enhancement_id for assignment in assignments),
        ),
        declared_total_points=sum(unit.declared_points for unit in units),
        units=units,
        warlord_selection=WarlordSelection(
            unit_selection_id=warlord.selection.unit_selection_id,
            model_profile_id=warlord.selection.model_profile_selections[0].model_profile_id,
            model_index=1,
            source_id="vessels-tests:warlord",
        ),
        enhancement_assignments=assignments,
        attachment_declarations=base.attachment_declarations[:1] if attach else (),
        dedicated_transport_manifests=(),
    )


def _muster_request(catalog: ArmyCatalog, roster: PlayerArmyList, suffix: str) -> ArmyMusterRequest:
    return army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        points_source_package=mfm_2026_10.source_package(),
        army_id=f"vessels-{suffix}",
        player_id=f"player-{suffix}",
    )


def _session(
    package: CanonicalCatalogPackage, rosters: tuple[PlayerArmyList, PlayerArmyList]
) -> LocalGameSession:
    catalog = package.army_catalog
    config = GameConfig(
        game_id="vessels-enhancements-test",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="vessels-enhancements-test"
        ),
        army_catalog=catalog,
        army_muster_requests=tuple(
            _muster_request(catalog, roster, suffix)
            for roster, suffix in zip(rosters, ("a", "b"), strict=True)
        ),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=package.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=warhammer_event_companion_2026_07_mission_pack(),
            mission_pool_entry_id=f"mission-{LAYOUT}",
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id=rosters[0].force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=rosters[1].force_disposition_id,
        ),
    )
    session = LocalGameSession()
    session.start(config)
    return session


def _state(session: LocalGameSession) -> GameState:
    assert session.lifecycle.state is not None
    return session.lifecycle.state


def _pick(session: LocalGameSession, request: DecisionRequest, option_id: str) -> None:
    result = session.submit_option(
        request_id=request.request_id,
        result_id=f"{request.request_id}:test-selection",
        option_id=option_id,
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, json.dumps(result.to_payload())


def _deploy(index: int, player_id: str, model_id: str) -> Pose:
    if ":slaughterbound:" in model_id or ":exalted-eightbound-1:" in model_id:
        x, y = 2.5, 48 + 2.1 * index
    elif ":eightbound-1:" in model_id or ":daemon-prince-of-khorne-with-wings:" in model_id:
        x, y = 14 + 2.1 * index, 57
    else:
        x, y = 6, 57
    return Pose.at(x, y) if player_id == "player-a" else Pose.at(44 - x, 60 - y)


def _skip(session: LocalGameSession, request: DecisionRequest) -> None:
    if request.decision_type == "submit_deployment_placement":
        payload = deployment_placement_payload_for_request(
            session.lifecycle, request=request, pose_factory=_deploy
        )
        result = session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=f"{request.request_id}:test-placement",
            payload=payload,
        )
        assert result.status_kind is not LifecycleStatusKind.INVALID, json.dumps(
            result.to_payload()
        )
        return
    for preferred in (
        "world_eaters:blessings:martial_excellence",
        "complete_reserve_declarations",
        "complete_movement_phase",
        "complete_shooting_phase",
        "complete_charge_phase",
        "decline_stratagem",
    ):
        if any(option.option_id == preferred for option in request.options):
            _pick(session, request, preferred)
            return
    submit_fixture_request(session, request)


def _reach_archslaughterer(session: LocalGameSession, *, owner: str) -> DecisionRequest:
    for _ in range(160):
        request = pending_request(session)
        if request.decision_type == SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE:
            assert request.actor_id == owner
            assert _state(session).current_battle_phase is BattlePhase.COMMAND
            assert _state(session).active_player_id == owner
            return request
        _skip(session, request)
    raise AssertionError("Archslaughterer request not reached")


def _strict_round_trip(session: LocalGameSession) -> LocalGameSession:
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    return restored


def test_archslaughterer_activates_only_for_attached_unit_and_spends_army_use(
    v995_roster: PlayerArmyList,
) -> None:
    units = tuple(
        row
        for row in v995_roster.units
        if row.selection.unit_selection_id
        in {SLAUGHTERBOUND, "exalted-eightbound-1", "eightbound-1"}
    )
    bearer = next(row for row in units if row.selection.unit_selection_id == SLAUGHTERBOUND)
    roster = _scoped_roster(
        v995_roster,
        units,
        warlord=bearer,
        enhancement=(pack.ARCHSLAUGHTERER_ID, bearer),
        attach=True,
    )
    assert roster.declared_total_points < 2000
    package = build_catalog_package(roster, retained_source_rows(roster))
    detachment = next(
        row
        for row in package.army_catalog.detachments
        if row.detachment_id == pack.VESSELS_OF_WRATH_ID
    )
    assert set(detachment.enhancement_ids) == {
        pack.ARCHSLAUGHTERER_ID,
        pack.GATEWAYS_TO_GLORY_ID,
    }
    session = _session(package, (roster, roster))
    request = _reach_archslaughterer(session, owner="player-a")
    session = _strict_round_trip(session)
    state = _state(session)
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
    baseline = army_rule.active_blessings_for_player(state, player_id="player-a")
    assert baseline
    assert baseline != tuple(army_rule.BlessingOfKhorne)
    assert army_rule.active_blessings_for_unit(state, unit_instance_id=FORMATION) == baseline

    _pick(
        session,
        request,
        next(row.option_id for row in request.options if row.option_id.endswith(":use")),
    )
    state = _state(session)
    assert army_rule.active_blessings_for_unit(state, unit_instance_id=FORMATION) == tuple(
        army_rule.BlessingOfKhorne
    )
    assert army_rule.active_blessings_for_unit(state, unit_instance_id=CONTROL) == baseline
    assert army_rule.active_blessings_for_player(state, player_id="player-a") == baseline
    session = _strict_round_trip(session)
    _check_blessings_consumers(session.fork(), active=True)

    opponent = _reach_archslaughterer(session, owner="player-b")
    assert army_rule.active_blessings_for_unit(
        _state(session), unit_instance_id=FORMATION
    ) == tuple(army_rule.BlessingOfKhorne)
    _pick(
        session,
        opponent,
        next(row.option_id for row in opponent.options if row.option_id.endswith(":decline")),
    )
    for _ in range(150):
        pending = pending_request(session)
        state = _state(session)
        assert pending.decision_type != SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE
        if (
            state.battle_round == 2
            and state.active_player_id == "player-a"
            and state.current_battle_phase is BattlePhase.MOVEMENT
        ):
            break
        _skip(session, pending)
    else:
        raise AssertionError("Bearer owner's next Movement phase not reached")
    baseline = army_rule.active_blessings_for_player(state, player_id="player-a")
    assert baseline
    assert baseline != tuple(army_rule.BlessingOfKhorne)
    assert army_rule.active_blessings_for_unit(state, unit_instance_id=FORMATION) == baseline
    assert army_rule.active_blessings_for_unit(state, unit_instance_id=CONTROL) == baseline
    uses = [
        cast(dict[str, JsonValue], event.payload)
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == RULE_FREQUENCY_LIMIT_CONSUMED_EVENT
    ]
    assert len(uses) == 1
    assert uses[0]["usage_subject"] == "army"
    assert uses[0]["player_id"] == "player-a"
    _strict_round_trip(session)
    _check_blessings_consumers(session.fork(), active=False)


def test_archslaughterer_total_carnage_survives_bearer_death_and_round_refresh(
    v995_roster: PlayerArmyList,
) -> None:
    units = tuple(
        row
        for row in v995_roster.units
        if row.selection.unit_selection_id
        in {SLAUGHTERBOUND, "exalted-eightbound-1", "eightbound-1"}
    )
    bearer = next(row for row in units if row.selection.unit_selection_id == SLAUGHTERBOUND)
    roster = _scoped_roster(
        v995_roster,
        units,
        warlord=bearer,
        enhancement=(pack.ARCHSLAUGHTERER_ID, bearer),
        attach=True,
    )
    control = _scoped_roster(v995_roster, units, warlord=bearer, attach=True)
    package = build_catalog_package(roster, retained_source_rows(roster))
    session = _session(package, (control, roster))
    activation = _reach_archslaughterer(session, owner="player-b")
    assert _state(session).battle_round == 1
    _pick(
        session,
        activation,
        next(row.option_id for row in activation.options if row.option_id.endswith(":use")),
    )

    target_id = FORMATION.replace("-a:", "-b:")
    state = _state(session)
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    (leader,) = (
        model
        for component in target.components
        if component.role == "leader"
        for model in component.unit.own_models
    )
    _remove_player_b_model(session, model_id=leader.model_instance_id)

    for player in ("player-a", "player-b"):
        for _ in range(150):
            request = pending_request(session)
            state = _state(session)
            if (
                state.battle_round == 2
                and state.active_player_id == player
                and state.current_battle_phase is BattlePhase.MOVEMENT
            ):
                break
            _skip(session, request)
        else:
            raise AssertionError(f"Round two Movement not reached for {player}")
        target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
        assert all(
            model.model_instance_id != leader.model_instance_id for model in target.alive_models()
        )
        model = target.alive_models()[0]
        profile = next(
            profile
            for item in package.army_catalog.wargear
            if item.wargear_id in model.wargear_ids
            for profile in item.weapon_profiles
            if profile.range_profile.kind is RangeProfileKind.MELEE
        )
        (reaction,) = (
            reaction
            for reaction in state.destruction_reaction_sources_for_model(
                model_instance_id=model.model_instance_id
            )
            if reaction.source_id.startswith(army_rule.TOTAL_CARNAGE_HOOK_ID)
        )
        assert isinstance(reaction.payload, dict)
        assert reaction.payload["battle_round"] == 2
        assert (
            army_rule.BlessingOfKhorne.TOTAL_CARNAGE
            not in army_rule.active_blessings_for_player(state, player_id="player-b")
        )
        assert optional_destruction_reaction_trigger_conditions_for_target(
            state=state,
            target_unit_instance_id=target_id,
            destruction_provenance=DestructionProvenance.for_attack(
                weapon_profile=profile, attack_context_id="vessels-tests:next-round-melee"
            ),
            descriptor=reaction.payload,
        ) is (player == "player-a")


def _remove_player_b_model(session: LocalGameSession, *, model_id: str) -> ModelPlacement:
    # Keep the already-issued movement request valid by choosing the unaffected unit.
    control_id = CONTROL.replace("-a:", "-b:")
    for _ in range(25):
        selection = pending_request(session)
        if selection.decision_type == "select_movement_unit":
            (control_option,) = (
                option
                for option in selection.options
                if isinstance(option.payload, dict)
                and option.payload.get("unit_instance_id") == control_id
            )
            break
        _skip(session, selection)
    else:
        raise AssertionError("Player B movement selection not reached")

    state = _state(session)
    assert state.battlefield_state is not None
    placement = state.battlefield_state.model_placement_by_id(model_id)
    casualty = destroy_rule_model_for_fixture(
        state=state,
        decisions=session.lifecycle.decision_controller,
        model_id=model_id,
        destroying_player_id="player-a",
        source_unit_id=None,
        source_model_id=None,
    )
    assert casualty.event_type == "model_destroyed"
    _pick(session, selection, control_option.option_id)
    return placement


def test_archslaughterer_grants_total_carnage_to_a_bodyguard_returned_by_rage_eternal(
    v995_roster: PlayerArmyList,
) -> None:
    units = tuple(
        row
        for row in v995_roster.units
        if row.selection.unit_selection_id
        in {SLAUGHTERBOUND, "exalted-eightbound-1", "eightbound-1"}
    )
    bearer = next(row for row in units if row.selection.unit_selection_id == SLAUGHTERBOUND)
    roster = _scoped_roster(
        v995_roster,
        units,
        warlord=bearer,
        enhancement=(pack.ARCHSLAUGHTERER_ID, bearer),
        attach=True,
    )
    control = _scoped_roster(v995_roster, units, warlord=bearer, attach=True)
    package = build_catalog_package(roster, retained_source_rows(roster))
    session = _session(package, (control, roster))
    activation = _reach_archslaughterer(session, owner="player-b")
    assert _state(session).battle_round == 1
    _pick(
        session,
        activation,
        next(
            option.option_id
            for option in activation.options
            if option.option_id.endswith(":decline")
        ),
    )

    target_id = FORMATION.replace("-a:", "-b:")
    target = rules_unit_view_by_id(state=_state(session), unit_instance_id=target_id)
    bodyguard = next(
        model
        for component in target.components
        if component.role == "bodyguard"
        for model in component.unit.own_models
    )
    removed = _remove_player_b_model(session, model_id=bodyguard.model_instance_id)

    for _ in range(160):
        request = pending_request(session)
        assert request.decision_type != SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE
        if (
            isinstance(request.payload, dict)
            and request.payload.get("hook_id") == rage_eternal.HOOK_ID
        ):
            break
        _skip(session, request)
    else:
        raise AssertionError("Rage Eternal was not offered before Archslaughterer")
    assert request.actor_id == "player-b"
    assert _state(session).battle_round == 2
    assert _state(session).current_battle_phase is BattlePhase.COMMAND
    _pick(session, request, "use")
    placement = pending_request(session)
    assert placement.decision_type == "submit_healing_revival_placement"
    result = session.submit_parameterized_payload(
        request_id=placement.request_id,
        result_id=f"{placement.request_id}:returned-bodyguard",
        payload=revival_proposal(placement, removed, removed.pose),
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, json.dumps(result.to_payload())
    assert bodyguard.model_instance_id in {
        model.model_instance_id
        for model in rules_unit_view_by_id(
            state=_state(session), unit_instance_id=target_id
        ).alive_models()
    }
    activation = _reach_archslaughterer(session, owner="player-b")
    _pick(
        session,
        activation,
        next(
            option.option_id for option in activation.options if option.option_id.endswith(":use")
        ),
    )

    _assert_returned_bodyguard_total_carnage(
        session,
        package.army_catalog,
        target_id=target_id,
        returned_id=bodyguard.model_instance_id,
        expected=True,
    )
    for player, expected in (("player-a", True), ("player-b", False)):
        for _ in range(150):
            pending = pending_request(session)
            state = _state(session)
            assert pending.decision_type != SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE
            if (
                state.battle_round == 3
                and state.active_player_id == player
                and state.current_battle_phase is BattlePhase.MOVEMENT
            ):
                break
            _skip(session, pending)
        else:
            raise AssertionError(f"Round three Movement not reached for {player}")
        _assert_returned_bodyguard_total_carnage(
            session,
            package.army_catalog,
            target_id=target_id,
            returned_id=bodyguard.model_instance_id,
            expected=expected,
        )


def _assert_returned_bodyguard_total_carnage(
    session: LocalGameSession,
    catalog: ArmyCatalog,
    *,
    target_id: str,
    returned_id: str,
    expected: bool,
) -> None:
    state = _state(session)
    ordinary = army_rule.active_blessings_for_player(state, player_id="player-b")
    assert army_rule.BlessingOfKhorne.TOTAL_CARNAGE not in ordinary
    assert army_rule.active_blessings_for_unit(state, unit_instance_id=target_id) == (
        tuple(army_rule.BlessingOfKhorne) if expected else ordinary
    )
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    returned = target.model_by_id(returned_id)
    assert returned.is_alive
    teammate = next(
        model for model in target.alive_models() if model.model_instance_id != returned_id
    )
    for model in (returned, teammate):
        profile = next(
            profile
            for item in catalog.wargear
            if item.wargear_id in model.wargear_ids
            for profile in item.weapon_profiles
            if profile.range_profile.kind is RangeProfileKind.MELEE
        )
        (source,) = (
            item
            for item in state.destruction_reaction_sources_for_model(
                model_instance_id=model.model_instance_id
            )
            if item.source_id.startswith(army_rule.TOTAL_CARNAGE_HOOK_ID)
        )
        assert isinstance(source.payload, dict)
        assert source.payload["battle_round"] == state.battle_round
        assert source.payload["trigger_roll_threshold"] == 4
        assert (
            optional_destruction_reaction_trigger_conditions_for_target(
                state=state,
                target_unit_instance_id=target_id,
                destruction_provenance=DestructionProvenance.for_attack(
                    weapon_profile=profile,
                    attack_context_id="vessels-tests:revived-bodyguard-melee",
                ),
                descriptor=source.payload,
            )
            is expected
        )


def _check_blessings_consumers(session: LocalGameSession, *, active: bool) -> None:
    state = _state(session)
    registry = _runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    charge = registry.charge_roll_modifiers(ChargeRollModifierContext(state, FORMATION, ()))
    assert bool(charge) is active
    if active:
        assert len(charge) == 1
        assert charge[0].source_id == army_rule.SOURCE_RULE_ID
        assert charge[0].operand == 1
    assert registry.charge_roll_modifiers(ChargeRollModifierContext(state, CONTROL, ())) == ()

    catalog = session.lifecycle.config.army_catalog
    assert catalog is not None
    enemy_id = CONTROL.replace("-a:", "-b:")
    blessings = {
        WeaponKeyword.LETHAL_HITS,
        WeaponKeyword.DEVASTATING_WOUNDS,
        WeaponKeyword.SUSTAINED_HITS,
    }
    for unit_id in (FORMATION, CONTROL):
        view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        for component in view.living_components:
            model = component.unit.own_models[0]
            profile = next(
                profile
                for item in catalog.wargear
                if item.wargear_id in model.wargear_ids
                for profile in item.weapon_profiles
                if profile.range_profile.kind is RangeProfileKind.MELEE
                and not blessings.intersection(profile.keywords)
            )
            consumer = registry.modified_weapon_profile(
                WeaponProfileModifierContext(
                    state, BattlePhase.FIGHT, unit_id, model.model_instance_id, enemy_id, profile
                )
            )
            enhanced_formation = active and unit_id == FORMATION
            assert blessings.intersection(consumer.keywords) == (
                blessings if enhanced_formation else {WeaponKeyword.SUSTAINED_HITS}
            )
            reactions = [
                reaction
                for reaction in state.destruction_reaction_sources_for_model(
                    model_instance_id=model.model_instance_id
                )
                if reaction.source_id.startswith(army_rule.TOTAL_CARNAGE_HOOK_ID)
            ]
            if unit_id == CONTROL:
                assert reactions == []
                continue
            (reaction,) = reactions
            assert isinstance(reaction.payload, dict)
            assert reaction.payload["trigger_roll_threshold"] == 4
            assert (
                optional_destruction_reaction_trigger_conditions_for_target(
                    state=state,
                    target_unit_instance_id=unit_id,
                    destruction_provenance=DestructionProvenance.for_attack(
                        weapon_profile=profile, attack_context_id="vessels-tests:melee"
                    ),
                    descriptor=reaction.payload,
                )
                is enhanced_formation
            )

    # The persisted effect was created by the legal Command submission.
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    for step, proposal in (
        (FightPhaseStepKind.PILE_IN, ProposalKind.PILE_IN),
        (FightPhaseStepKind.CONSOLIDATE, ProposalKind.CONSOLIDATE),
    ):
        set_fight_distance_step(
            state, policy=state.runtime_ruleset_descriptor().fight_policy, step=step
        )
        assert fight_movement_maximum_distance_inches(
            state=state, unit_instance_id=FORMATION, proposal_kind=proposal
        ) == (6.0 if active else 3.0)
        assert (
            fight_movement_maximum_distance_inches(
                state=state, unit_instance_id=CONTROL, proposal_kind=proposal
            )
            == 3.0
        )


def _reach_battle_movement(session: LocalGameSession) -> None:
    for _ in range(80):
        request = pending_request(session)
        if _state(session).current_battle_phase is BattlePhase.MOVEMENT:
            return
        _skip(session, request)
    raise AssertionError("Opening Movement phase not reached")


@pytest.mark.parametrize("bearer_id", [FOOT, WINGS])
def test_gateways_is_legal_on_source_princes_and_grants_native_mobile_and_charge(
    v995_roster: PlayerArmyList,
    prince_rows: tuple[PlayerArmyListUnit, ...],
    vessels_package: CanonicalCatalogPackage,
    bearer_id: str,
) -> None:
    bearer = next(row for row in prince_rows if row.selection.datasheet_id == bearer_id)
    catalog = vessels_package.army_catalog
    for prince in prince_rows:
        row = catalog.datasheet_by_id(prince.selection.datasheet_id)
        assert pack.DAEMON_PRINCE_KEYWORD in row.keywords.keywords
        assert pack.WORLD_EATERS_FACTION_KEYWORD in row.keywords.faction_keywords
    enhanced = _scoped_roster(
        v995_roster, prince_rows, warlord=bearer, enhancement=(pack.GATEWAYS_TO_GLORY_ID, bearer)
    )
    control = _scoped_roster(v995_roster, prince_rows, warlord=bearer)
    assert enhanced.declared_total_points == control.declared_total_points + 10

    enhanced_session = _session(vessels_package, (enhanced, control))
    control_session = _session(vessels_package, (control, control))
    for session in (enhanced_session, control_session):
        _reach_battle_movement(session)
    budgets: list[ChargeMovementBudget] = []
    for session in (enhanced_session, control_session):
        session = _strict_round_trip(session)
        state = _state(session)
        army = state.army_definition_for_player("player-a")
        assert army is not None
        assert army.roster_legality_report.is_legal
        unit_id = f"{army.army_id}:{bearer.selection.unit_selection_id}"
        unit = army.unit_by_id(unit_id)
        (model,) = unit.own_models
        can_cross = bool(army.enhancement_assignments)
        assert (pack.GATEWAYS_MOVEMENT_KEYWORD in model.keywords) is can_cross
        if can_cross:
            _assert_keyword_grant_authentication(session, control=control_session)
        _check_native_wall(session, unit_id=unit_id, can_cross=can_cross)

        bundle = _runtime_content_bundle(session.lifecycle)
        request = ChargeRollRequest(
            request_id="vessels-tests:charge",
            game_id=state.game_id,
            battle_round=state.battle_round,
            player_id="player-a",
            unit_instance_id=unit_id,
            source_decision_request_id="vessels-tests:charge-selection",
            source_decision_result_id="vessels-tests:selected-charge",
        )
        roll = DiceRollState.from_result(
            DiceRollResult.from_values(
                roll_id="vessels-tests:charge-dice",
                spec=request.spec,
                values=(3, 4),
                source="fixed",
            )
        )
        budgets.append(
            current_charge_movement_budget(
                state=state,
                request=request,
                roll_state=roll,
                ability_index=bundle.ability_indexes_by_player_id["player-a"],
                runtime_modifier_registry=bundle.runtime_modifier_registry,
            )
        )

    enhanced_budget, control_budget = budgets
    assert control_budget.maximum_distance_inches == 7
    assert enhanced_budget.maximum_distance_inches == 8
    (modifier,) = enhanced_budget.modified_roll.modifiers
    assert modifier.source_id == pack.GATEWAYS_TO_GLORY_SOURCE_ID
    assert modifier.operand == 1


def _assert_keyword_grant_authentication(
    session: LocalGameSession, *, control: LocalGameSession
) -> None:
    lifecycle = session.lifecycle.to_payload()
    (record,) = (
        row
        for row in lifecycle["decisions"]["event_log"]
        if row["event_type"] == "enhancement_effects_applied"
    )
    payload = record["payload"]
    assert isinstance(payload, dict)
    effects = payload["effects"]
    assert isinstance(effects, list)
    (effect,) = effects
    assert isinstance(effect, dict)
    assert effect["keyword"] == pack.GATEWAYS_MOVEMENT_KEYWORD
    effect["keyword"] = "FLY"
    with pytest.raises(GameLifecycleError, match="Enhancement keyword grant differs"):
        GameLifecycle.from_payload(lifecycle)

    payload["effects"] = []
    enhanced_state = lifecycle["state"]
    control_state = control.lifecycle.to_payload()["state"]
    assert enhanced_state is not None
    assert control_state is not None
    enhanced_army = enhanced_state["army_definitions"][0]
    assert enhanced_army["enhancement_assignments"]
    enhanced_army["units"] = control_state["army_definitions"][0]["units"]
    with pytest.raises(GameLifecycleError, match="Enhancement keyword grant differs"):
        GameLifecycle.from_payload(lifecycle)


def _check_native_wall(session: LocalGameSession, *, unit_id: str, can_cross: bool) -> None:
    state = _state(session)
    army = state.army_definition_for_player("player-a")
    assert army is not None
    unit = army.unit_by_id(unit_id)
    (model,) = unit.own_models
    start = Pose.at(3.5, 6)
    stop = Pose.at(8.5, 6)
    display = TerrainDisplayGeometry.axis_aligned_rectangle(
        display_template_id="vessels-tests:ruins-footprint",
        center_x_inches=6,
        center_y_inches=6,
        width_inches=10,
        depth_inches=10,
    )
    ruins = TerrainFeatureDefinition(
        feature_id="vessels-test-ruins",
        feature_kind=TerrainFeatureKind.RUINS,
        footprint_center_x_inches=6,
        footprint_center_y_inches=6,
        footprint_width_inches=10,
        footprint_depth_inches=10,
        rules_footprint_polygon=display.footprint_polygon,
        display_geometry=display,
        floors=(
            TerrainFloorDefinition(
                floor_id="ground",
                center_x_inches=6,
                center_y_inches=6,
                bottom_z_inches=0,
                width_inches=10,
                depth_inches=10,
                thickness_inches=0.12,
            ),
        ),
        walls=(
            TerrainWallDefinition(
                wall_id="solid-wall",
                center_x_inches=6,
                center_y_inches=6,
                bottom_z_inches=0,
                width_inches=0.25,
                depth_inches=6,
                height_inches=4,
            ),
        ),
    )
    legality = (
        MovementLegalityContext.from_keywords(
            keywords=(*model.keywords, *model.faction_keywords),
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            movement_mode=MovementMode.NORMAL,
            movement_phase_action="normal_move",
            displacement_kind=ModelDisplacementKind.NORMAL_MOVE,
            unit=unit,
            model_instance_id=model.model_instance_id,
            current_model_instance_ids=(model.model_instance_id,),
            owner_player_id=army.player_id,
        )
        .to_terrain_path_legality_context(
            moving_model=geometry_model_at_pose(model=model, pose=start),
            witness=PathWitness.for_paths(((model.model_instance_id, (start, stop)),)),
            terrain_features=(ruins,),
        )
        .validate()
    )
    assert legality.is_valid is can_cross
    if can_cross:
        assert any(
            segment.traversal_mode.value == "through_feature" for segment in legality.segments
        )
    else:
        assert legality.violations[0].violation_code == "terrain_feature_transit_forbidden"


def test_gateways_rejects_a_non_prince_and_archslaughterer_cannot_use_full_export(
    v995_roster: PlayerArmyList, vessels_package: CanonicalCatalogPackage
) -> None:
    catalog = vessels_package.army_catalog
    bearer = next(
        row for row in v995_roster.units if row.selection.unit_selection_id == SLAUGHTERBOUND
    )
    wrong_bearer = _scoped_roster(
        v995_roster, (bearer,), warlord=bearer, enhancement=(pack.GATEWAYS_TO_GLORY_ID, bearer)
    )
    wrong_bearer_report = validate_roster_legality(
        catalog=catalog,
        request=_muster_request(catalog, wrong_bearer, "a"),
        model_geometries=vessels_package.model_geometries,
    )
    assert {row.violation_code for row in wrong_bearer_report.violations} == {
        "enhancement_target_keyword_required"
    }
    # The original source roster is used as an immutable value throughout.
    illegal = _scoped_roster(
        v995_roster,
        v995_roster.units,
        warlord=bearer,
        enhancement=(pack.ARCHSLAUGHTERER_ID, bearer),
    )
    illegal = replace(
        illegal,
        attachment_declarations=v995_roster.attachment_declarations,
        dedicated_transport_manifests=v995_roster.dedicated_transport_manifests,
        warlord_selection=v995_roster.warlord_selection,
    )
    assert illegal.declared_total_points == 2015
    assert v995_roster.declared_total_points == 1985
    assert not v995_roster.enhancement_assignments
    report = validate_roster_legality(
        catalog=catalog,
        request=_muster_request(catalog, illegal, "a"),
        model_geometries=vessels_package.model_geometries,
    )
    assert {row.violation_code for row in report.violations} == {"points_limit_exceeded"}
