"""Exercise the pinned Disease of Mirth clause through native Fight entry."""

import math
from copy import copy, deepcopy
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import cast

import pytest
from tools.ability_support_sources import ability_support_index_inputs
from tools.generate_ability_support_matrix import DEFAULT_SOURCE_JSON_DIR

from tests.factions.chaos_daemons.movement import move_formation
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.support.cross_worker_fixture_cache import load_or_build_json_fixture
from tests.support.faction_batch01 import Scene, anchor, events, locate, scene, selection, translate
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section11_fixtures import begin, choose
from tests.support.selected_source_index_fixtures import catalog_and_ability_sources
from tests.support.wahapedia_source_fixtures import (
    bridge_package_id,
    catalog_package_id,
    catalog_version,
)
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.engine.battle_shock_resolution import BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT
from warhammer40k_core.engine.battlefield_state import ModelPlacement, UnitPlacement
from warhammer40k_core.engine.catalog_fight_start_battle_shock import TARGETS_EVENT
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, canonical_json, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import army_rule
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.daemonic_incursion.rule import (  # noqa: E501
    DAEMONIC_INCURSION_DETACHMENT_ID,
)
from warhammer40k_core.engine.fight_opening_objective_control import (
    fight_opening_control,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.healing import HealingStepKind
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    MusteringOptionSelection,
)
from warhammer40k_core.engine.movement_budget_modifiers import (
    MovementBudgetModifierContext,
    model_movement_characteristic,
    move_distance_modifiers,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalRequest,
    ProposalKind,
)
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlContext,
    ObjectiveControlResult,
    ObjectiveControlTiming,
    resolve_objective_control,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_component_unit,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SEQUENCING_DECISION_TYPE
from warhammer40k_core.engine.stratagems_generic_metadata import objective_marker_effect_selection
from warhammer40k_core.engine.stratagems_model import (
    STRATAGEM_DECISION_TYPE,
    StratagemEligibilityContext,
    StratagemTargetBinding,
)
from warhammer40k_core.engine.stratagems_requests import (
    create_stratagem_use_decision_request,
    stratagem_decline_option,
    stratagem_decline_payload,
    stratagem_window_context_from_request,
)
from warhammer40k_core.engine.stratagems_selection import _stratagem_decision_option
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
from warhammer40k_core.rules.catalog_package import (
    CanonicalCatalogPackage,
    CanonicalCatalogPackagePayload,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_cavalcade_2026_11,
    faction_detachments_2026_27,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_daemonic_incursion_ir_support_2026_27 import (  # noqa: E501
    CORRUPT_REALSPACE_STRATAGEM_ID,
    DRAUGHT_OF_TERROR_STRATAGEM_ID,
    WARP_SURGE_STRATAGEM_ID,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.july_faction_packs_2026_07 import (  # noqa: E501
    daemonettes_horrifying_beauty as beauty,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.july_faction_packs_2026_07 import (  # noqa: E501
    sloppity_bilepiper_disease_of_mirth as mirth,
)
from warhammer40k_core.rules.wahapedia_bridge import (
    ModelHeightOverride,
    build_wahapedia_canonical_bridge_artifacts,
)
from warhammer40k_core.rules.wahapedia_bridge_defaults import DEFAULT_HEIGHT_OVERRIDES
from warhammer40k_core.rules.wahapedia_datasheet_ability_bridge import bridge_datasheet_abilities

BILEPIPER = "000001468"
PLAGUEBEARERS = "000001132"
DAEMONETTES = "000001142"
BLOODLETTERS = "000001114"
BELAKOR = "000001148"
BEASTS_OF_NURGLE = "000001134"
MONSTER = "000001130"
VEHICLE = "000001151"


@pytest.fixture(scope="module")
def disease_definitions(
    tmp_path_factory: pytest.TempPathFactory,
    pytestconfig: pytest.Config,
    selected_army_source_index: Path | None,
) -> Section02Definitions:
    # Workers share only this run's catalog bytes. Each restores its own typed definitions.
    artifacts = Path(mirth.__file__).parent / "artifacts"
    index_files = (
        ()
        if selected_army_source_index is None
        else (
            selected_army_source_index / "manifest.json",
            selected_army_source_index / "rows.jsonl",
        )
    )
    return load_or_build_json_fixture(
        key="disease-of-mirth-catalog-v1",
        source_files=(
            Path(__file__),
            Path(__file__).resolve().parents[3] / "support" / "wahapedia_source_fixtures.py",
            Path(__file__).resolve().parents[3] / "support" / "selected_source_index_fixtures.py",
            *index_files,
            artifacts / "sloppity-bilepiper-disease-of-mirth.json",
            artifacts / "daemonettes-horrifying-beauty.json",
            *ability_support_index_inputs(DEFAULT_SOURCE_JSON_DIR),
        ),
        tmp_path_factory=tmp_path_factory,
        pytestconfig=pytestconfig,
        build_payload=lambda: _build_disease_catalog(selected_army_source_index),
        restore_value=_restore_disease_catalog,
    )


def _restore_disease_catalog(raw: JsonValue) -> Section02Definitions:
    package = CanonicalCatalogPackage.from_payload(cast(CanonicalCatalogPackagePayload, raw))
    # Pin the independent seven-sheet package and reject extra unconsumed fields.
    assert (
        package.package_hash() == "a04724c04306723fb5cd8bab25bd5d253c440239d61f0315edba7773968e6ef7"
    )
    assert canonical_json(validate_json_value(package.to_payload())) == canonical_json(raw)
    return Section02Definitions(package, 0.0)


def _build_disease_catalog(selected_army_source_index: Path | None) -> JsonValue:
    model_names = {
        BILEPIPER: ("Sloppity Bilepiper",),
        PLAGUEBEARERS: ("Plaguebearers", "Plagueridden"),
        DAEMONETTES: ("Daemonettes", "Alluress"),
        BLOODLETTERS: ("Bloodletters", "Bloodreaper"),
        BEASTS_OF_NURGLE: ("Beasts Of Nurgle",),
        MONSTER: ("Great Unclean One",),
        VEHICLE: ("Soul Grinder",),
    }
    overrides = {
        (row.datasheet_id, row.model_name): row
        for row in DEFAULT_HEIGHT_OVERRIDES
        if row.datasheet_id not in model_names
        or row.reviewer_status is GeometryReviewStatus.ACCEPTED
    }
    for sheet_id, names in model_names.items():
        for name in names:
            if (sheet_id, name) in overrides:
                continue
            overrides[sheet_id, name] = ModelHeightOverride(
                datasheet_id=sheet_id,
                model_name=name,
                height=30.0,
                height_units=GeometrySourceUnits.MILLIMETERS,
                height_source_id=f"test:disease-of-mirth:{name.lower()}:height",
                height_document_reference="Test-only height for native Fight-start range",
                reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
                evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
            )
    artifacts, ability_sources = catalog_and_ability_sources(
        selected_army_source_index,
        catalog_ids=tuple(model_names),
        ability_ids=(BILEPIPER, DAEMONETTES),
    )
    tables = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=artifacts,
        bridge_package_id=bridge_package_id(),
        datasheet_ids=tuple(model_names),
        height_overrides=tuple(overrides.values()),
    )
    built = build_canonical_catalog_report(
        package_id=catalog_package_id(), catalog_version=catalog_version(), source_artifacts=tables
    )
    assert not built.diagnostics, built.diagnostics
    package = built.require_success()
    catalog = package.army_catalog
    source_rows = bridge_datasheet_abilities(
        source_artifacts=ability_sources, datasheet_ids=(BILEPIPER, DAEMONETTES)
    )
    by_sheet = {
        BILEPIPER: mirth.reviewed_ability(
            next(row.descriptor for row in source_rows if row.source_row_id == "000001468:5")
        ),
        DAEMONETTES: beauty.reviewed_ability(
            next(row.descriptor for row in source_rows if row.source_row_id == "000001142:4")
        ),
    }
    datasheets = tuple(
        replace(
            sheet,
            abilities=tuple(
                replacement if row.ability_id == replacement.ability_id else row
                for row in sheet.abilities
            ),
        )
        if (replacement := by_sheet.get(sheet.datasheet_id)) is not None
        else sheet
        for sheet in catalog.datasheets
    )
    source = next(
        row
        for row in faction_detachments_2026_27.detachment_rows()
        if row.detachment_id == "cavalcade-of-chaos"
    )
    detachment = DetachmentDefinition(
        canonical_detachment_id=source.detachment_id,
        detachment_id=source.detachment_id,
        name=source.name,
        faction_id=catalog.factions[0].faction_id,
        detachment_point_cost=source.detachment_point_cost,
        unit_datasheet_ids=tuple(sorted(model_names)),
        force_disposition_ids=("purge-the-foe", "take-and-hold"),
        source_ids=source.source_ids,
    )
    catalog = replace(catalog, datasheets=datasheets, detachments=(detachment,))
    return validate_json_value(replace(package, army_catalog=catalog).to_payload())


def _models(battle: Scene, unit_id: str) -> tuple[Model, ...]:
    return placed_alive_geometry_models_for_component_unit(
        state=battle.state, component_unit_instance_id=unit_id
    )


def _formation(x: float, y: float, direction: int = 1) -> tuple[Pose, ...]:
    return tuple(Pose.at(x + 1.4 * (i % 2), y + direction * 1.4 * (i // 2)) for i in range(10))


def _setup(definitions: Section02Definitions, active: str) -> Scene:
    own_units = (
        (BILEPIPER, "piper"),
        (BILEPIPER, "second-piper"),
        (PLAGUEBEARERS, "bodyguard"),
        (DAEMONETTES, "beauty"),
    )
    enemy_units = (
        (BLOODLETTERS, "at-six"),
        (BLOODLETTERS, "past-six"),
        (BEASTS_OF_NURGLE, "beast"),
        (MONSTER, "monster"),
    )
    vehicle = replace(
        selection(definitions, VEHICLE, "vehicle"),
        mustering_option_selections=(
            MusteringOptionSelection(option_id=f"{VEHICLE}:daemonic-allegiance:khorne"),
        ),
    )
    enemies = tuple(selection(definitions, sheet, name) for sheet, name in enemy_units)
    battle = scene(
        definitions,
        tuple(selection(definitions, sheet, name) for sheet, name in own_units),
        (*enemies, vehicle),
        phase=BattlePhase.CHARGE,
        active=active,
        seed=f"disease-of-mirth:{active}",
        attachments=(AttachmentDeclaration("piper", "bodyguard"),),
        detachment_id_by_faction={
            definitions.package.army_catalog.factions[0].faction_id: "cavalcade-of-chaos"
        },
    )
    bearer = _models(battle, "own:piper")[0]
    boundary_model = _models(battle, "foe:at-six")[0]
    assert isinstance(bearer.base, CircularBase)
    assert isinstance(boundary_model.base, CircularBase)
    reach = Fraction(6) + Fraction(bearer.base.radius) + Fraction(boundary_model.base.radius)
    boundary_x = 8.0
    bearer_x = float(Fraction(boundary_x) - reach)
    # Construct exact base-to-base equality using the authoritative binary inputs.
    assert Fraction(boundary_x) - Fraction(bearer_x) == reach
    beyond_x = bearer_x + math.sqrt(float(reach) ** 2 - 2.05**2) + 0.0005

    locate(battle, "own:piper", (Pose.at(bearer_x, 18),))
    locate(battle, "own:second-piper", (Pose.at(2.3, 14.5),))
    locate(battle, "own:bodyguard", _formation(0.74, 19.4))
    locate(battle, "own:beauty", _formation(10.7, 18, -1))
    locate(battle, "foe:at-six", _formation(boundary_x, 18, -1))
    locate(battle, "foe:past-six", _formation(beyond_x, 20.05))
    locate(battle, "foe:beast", (Pose.at(4.3, 18),))
    locate(battle, "foe:monster", (Pose.at(5.6, 23.8),))
    locate(battle, "foe:vehicle", (Pose.at(4.0, 10.5),))
    anchor(battle)
    return battle


@pytest.mark.parametrize(
    ("active", "first_source"),
    [("owner", mirth.SOURCE_ID), ("opponent", beauty.SOURCE_ID)],
    ids=["owner-turn", "opponent-turn"],
)
def test_disease_of_mirth_resolves_each_rule_before_first_fight_choice(
    disease_definitions: Section02Definitions, active: str, first_source: str
) -> None:
    battle = _setup(disease_definitions, active)
    attached = rules_unit_view_by_id(state=battle.state, unit_instance_id="own:bodyguard")
    assert {component.unit.unit_instance_id for component in attached.components} == {
        "own:bodyguard",
        "own:piper",
    }
    bearer = _models(battle, "own:piper")[0]
    spare = _models(battle, "own:second-piper")[0]
    at_six = _models(battle, "foe:at-six")
    past_six = _models(battle, "foe:past-six")
    assert min(bearer.range_to(target) for target in at_six) == 6
    assert 6 < min(bearer.range_to(target) for target in past_six) < 6.001
    assert any(spare.is_within_range(target, 6) for target in at_six)
    assert all(not spare.is_within_range(target, 6) for target in past_six)
    assert any(
        guard.is_within_range(target, 6)
        for guard in _models(battle, "own:bodyguard")
        for target in past_six
    )
    for unit_id, keyword in (("foe:monster", "MONSTER"), ("foe:vehicle", "VEHICLE")):
        assert keyword in battle.units[unit_id].own_models[0].keywords
        assert bearer.is_within_range(_models(battle, unit_id)[0], 6)
    assert "INFANTRY" not in battle.units["foe:beast"].own_models[0].keywords
    assert bearer.is_within_range(_models(battle, "foe:beast")[0], 6)

    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    assert battle.state.current_battle_phase is BattlePhase.CHARGE
    assert not events(session, "battle_shock_test_resolved")
    request = begin(session)
    assert request.decision_type == SEQUENCING_DECISION_TYPE
    assert request.actor_id == "owner"
    assert not events(session, "battle_shock_test_resolved")
    assert isinstance(request.payload, dict)
    participants = request.payload["participants"]
    assert isinstance(participants, list)
    assert len(participants) == 2
    by_source = {
        row["source_rule_id"]: row["participant_id"]
        for row in participants
        if isinstance(row, dict)
    }
    assert set(by_source) == {mirth.SOURCE_ID, beauty.SOURCE_ID}
    first = next(
        option
        for option in request.options
        if isinstance(option.payload, dict)
        and option.payload["selected_participant_id"] == by_source[first_source]
    )

    before = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(before)
    for current in (session, restored):
        fight = choose(current, first.option_id, result_id="disease-of-mirth:order")
        assert fight.decision_type == "submit_movement_proposal"
        pile_in = MovementProposalRequest.from_decision_request_payload(fight.payload)
        assert pile_in.proposal_kind is ProposalKind.PILE_IN
        expected = {
            mirth.SOURCE_ID: ["foe:at-six", "foe:beast"],
            beauty.SOURCE_ID: ["foe:at-six", "foe:past-six"],
        }
        batches = events(current, TARGETS_EVENT)
        assert len(batches) == 2
        assert batches[0]["source_rule_id"] == first_source
        assert {str(row["source_rule_id"]): row["targets"] for row in batches} == expected

        resolutions = events(current, "battle_shock_test_resolved")
        assert [row["target_unit_instance_id"] for row in resolutions] == [
            target for row in batches for target in expected[str(row["source_rule_id"])]
        ]
        assert [row["active_player_id"] for row in resolutions] == [active] * 4
        modifiers = events(current, BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT)
        assert [row["phase_start_battle_shocked_unit_ids"] for row in modifiers] == [[], [], [], []]
        event_types = [
            event.event_type for event in current.lifecycle.decision_controller.event_log.records
        ]
        assert (
            event_types[: event_types.index("fight_phase_started")].count(
                "battle_shock_test_resolved"
            )
            == 4
        )
        assert (
            ReplayRunner.from_payload(current.replay_artifact(artifact_id="disease-of-mirth"))
            .run()
            .reproduced_exactly
        )

    for player in ("owner", "opponent"):
        assert session.view(viewer_player_id=player) == restored.view(viewer_player_id=player)
        delta = session.events_since(EventStreamCursor(), viewer_player_id=player)
        assert delta == restored.events_since(EventStreamCursor(), viewer_player_id=player)
        assert (
            sum(event["event_type"] == "battle_shock_test_resolved" for event in delta["events"])
            == 4
        )
    after = session.to_persistence_payload()
    assert restored.to_persistence_payload() == after
    assert LocalGameSession.from_persistence_payload(after).to_persistence_payload() == after


def _with_july_shadow(definitions: Section02Definitions) -> Section02Definitions:
    catalog = definitions.package.army_catalog
    faction_id = army_rule.CHAOS_DAEMONS_FACTION_ID
    return replace(
        definitions,
        package=replace(
            definitions.package,
            army_catalog=replace(
                catalog,
                factions=tuple(replace(row, faction_id=faction_id) for row in catalog.factions),
                detachments=tuple(
                    replace(row, faction_id=faction_id) for row in catalog.detachments
                ),
            ),
        ),
    )


def _two_units_contesting_deployment(definitions: Section02Definitions) -> Scene:
    battle = scene(
        definitions,
        (selection(definitions, BILEPIPER, "piper"),),
        (selection(definitions, BLOODLETTERS, "target"),),
        phase=BattlePhase.CHARGE,
        active="owner",
        seed="review:mirth:two-units",
    )
    assert battle.state.mission_setup is not None
    home = min(battle.state.mission_setup.objective_markers, key=lambda marker: marker.x_inches)
    x, y = home.x_inches, home.y_inches
    locate(battle, "foe:target", _formation(x + 1.7, y))
    locate(battle, "own:piper", (Pose.at(x + 3.3, y - 1.85),))
    anchor(battle)
    return battle


def _assert_corrupted_opening_inventory_rejected(session: LocalGameSession, target_id: str) -> None:
    payload = deepcopy(session.lifecycle.to_payload())
    assert payload["decisions"] is not None
    modifier = next(
        event["payload"]
        for event in payload["decisions"]["event_log"]
        if event["event_type"] == BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT
    )
    assert isinstance(modifier, dict)
    modifier["phase_start_battle_shocked_unit_ids"] = [target_id]
    with pytest.raises(
        GameLifecycleError,
        match="Fight-start Battle-shock phase-start inventory drifted",
    ):
        GameLifecycle.from_payload(payload)


@pytest.mark.parametrize("combined", [False, True], ids=["two-units", "combined-rules"])
def test_disease_of_mirth_shadow_territory_survives_casualty_continuation(
    disease_definitions: Section02Definitions, combined: bool
) -> None:
    definitions = _with_july_shadow(disease_definitions)
    battle = (
        _setup(definitions, "owner") if combined else _two_units_contesting_deployment(definitions)
    )
    target_id = "foe:at-six" if combined else "foe:target"
    assert army_rule.shadow_regions_for_player(state=battle.state, player_id="opponent") == (
        army_rule.ShadowRegion.OWN_DEPLOYMENT_ZONE,
        army_rule.ShadowRegion.OPPONENT_DEPLOYMENT_ZONE,
    )
    for player in ("owner", "opponent"):
        assert army_rule.unit_within_shadow_of_chaos(
            state=battle.state, player_id=player, unit_instance_id=target_id
        )

    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    request = begin(session)
    if request.decision_type == "select_charging_unit":
        request = choose(session, "complete_charge_phase", result_id="territory:finish-charge")
    if combined:
        request = _choose_mirth_first(session, request, result_id="review:phase-order")
    assert request.decision_type == "select_mortal_wound_model", (
        request.decision_type,
        [row["battle_shock_result"] for row in events(session, "battle_shock_test_resolved")],
    )
    assert request.actor_id == "opponent"
    assert [batch["source_rule_id"] for batch in events(session, TARGETS_EVENT)] == (
        [mirth.SOURCE_ID, beauty.SOURCE_ID] if combined else [mirth.SOURCE_ID]
    )
    first_modifier = events(session, BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT)[0]
    assert first_modifier["phase_start_battle_shocked_unit_ids"] == []
    applications = first_modifier["battle_shock_modifier_applications"]
    assert isinstance(applications, list)
    assert len(applications) == 1
    shadow = applications[0]
    assert isinstance(shadow, dict)
    assert shadow["hook_id"] == army_rule.JULY_HOOK_ID
    modifiers = shadow["modifiers"]
    assert isinstance(modifiers, list)
    assert [row["operand"] for row in modifiers if isinstance(row, dict)] == [1, -1]
    state = session.lifecycle.state
    assert state is not None
    assert target_id in state.battle_shocked_unit_ids
    if not combined:
        assert state.mission_setup is not None
        home = min(state.mission_setup.objective_markers, key=lambda marker: marker.x_inches)
        assert _physical_control(state, home.objective_marker_id).controlled_by_player_id == "owner"
        assert army_rule.ShadowRegion.OPPONENT_DEPLOYMENT_ZONE in (
            army_rule.shadow_regions_for_player(state=state, player_id="opponent")
        )
        _assert_corrupted_opening_inventory_rejected(session, target_id)

    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="territory:pending"))
        .run()
        .reproduced_exactly
    )
    next_decision = "select_healing_model" if combined else "submit_movement_proposal"
    for current in (session, restored):
        pending = request
        for index in range(12):
            if pending.decision_type != "select_mortal_wound_model":
                break
            pending = choose(
                current, pending.options[0].option_id, result_id=f"territory:wound:{index}"
            )
        assert pending.decision_type == next_decision
        assert events(current, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
        assert (
            ReplayRunner.from_payload(current.replay_artifact(artifact_id="territory:resumed"))
            .run()
            .reproduced_exactly
        )
    completed = session.to_persistence_payload()
    assert restored.to_persistence_payload() == completed
    resumed = LocalGameSession.from_persistence_payload(completed)
    assert resumed.to_persistence_payload() == completed
    if combined:
        finish = next(
            option
            for option in pending.options
            if isinstance(option.payload, dict)
            and option.payload["selection_kind"] == HealingStepKind.FINISH.value
        )
        for current in (session, resumed):
            fight = choose(current, finish.option_id, result_id="territory:finish-revival")
            assert fight.decision_type == "submit_movement_proposal"
            pile_in = MovementProposalRequest.from_decision_request_payload(fight.payload)
            assert pile_in.proposal_kind is ProposalKind.PILE_IN
        assert resumed.to_persistence_payload() == session.to_persistence_payload()


def _physical_control(state: GameState, objective_id: str) -> ObjectiveControlResult:
    phase = state.current_battle_phase
    assert phase is not None
    return resolve_objective_control(
        ObjectiveControlContext.from_game_state(
            state,
            timing=ObjectiveControlTiming.PHASE_END,
            phase=phase,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
        )
    ).result_by_objective_id(objective_id)


def _choose_mirth_first(
    session: LocalGameSession, request: DecisionRequest, *, result_id: str
) -> DecisionRequest:
    assert request.decision_type == SEQUENCING_DECISION_TYPE
    assert isinstance(request.payload, dict)
    participants = request.payload["participants"]
    assert isinstance(participants, list)
    mirth_participant = next(
        row["participant_id"]
        for row in participants
        if isinstance(row, dict) and row["source_rule_id"] == mirth.SOURCE_ID
    )
    option = next(
        option
        for option in request.options
        if isinstance(option.payload, dict)
        and option.payload["selected_participant_id"] == mirth_participant
    )
    return choose(session, option.option_id, result_id=result_id)


def test_fight_opening_shadow_survives_either_legal_casualty(
    disease_definitions: Section02Definitions,
) -> None:
    definitions = _with_july_shadow(disease_definitions)
    battle = scene(
        definitions,
        (selection(definitions, BILEPIPER, "piper"), selection(definitions, DAEMONETTES, "beauty")),
        (selection(definitions, BLOODLETTERS, "at-six"),),
        phase=BattlePhase.CHARGE,
        active="owner",
        seed="disease-of-mirth:owner",
    )
    assert battle.state.mission_setup is not None
    marker = min(battle.state.mission_setup.objective_markers, key=lambda item: item.x_inches)
    x, y = marker.x_inches, marker.y_inches + 4.25
    locate(battle, "own:beauty", _formation(x - 4.6, y))
    locate(battle, "own:piper", (Pose.at(x - 1.3, y + 8.9),))
    for shift in (4.25, 4.3, 4.35, 4.4):
        locate(
            battle,
            "foe:at-six",
            tuple(
                Pose.at(x - 1.4 * (index % 2), marker.y_inches + shift + 1.4 * (index // 2))
                for index in range(10)
            ),
        )
        control = _physical_control(battle.state, marker.objective_marker_id)
        contributors = [
            row.model_instance_id for row in control.contributors if row.player_id == "opponent"
        ]
        if len(contributors) == 1:
            break
    (sole_controller,) = contributors
    assert control.controlled_by_player_id == "opponent"
    anchor(battle)

    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    request = begin(session)
    if request.decision_type == "select_charging_unit":
        request = choose(session, "complete_charge_phase", result_id="review:charge")
    pending = _choose_mirth_first(session, request, result_id="review:rules")
    assert pending.decision_type == "select_mortal_wound_model"
    rolls = events(session, "battle_shock_test_resolved")
    assert [
        row["battle_shock_result"]["passed"]
        for row in rolls
        if isinstance(row["battle_shock_result"], dict)
    ] == [False, True]
    checkpoint = session.to_persistence_payload()
    allocation_ids = {option.option_id for option in pending.options}
    assert sole_controller in allocation_ids
    other_model = min(allocation_ids - {sole_controller})
    for casualty in (other_model, sole_controller):
        current = LocalGameSession.from_persistence_payload(checkpoint)
        healing = choose(current, casualty, result_id="review:wound:0")
        assert healing.decision_type == "select_healing_model"
        assert isinstance(healing.payload, dict)
        assert healing.payload["legal_model_ids"] == [casualty]
        state = current.lifecycle.state
        assert state is not None
        assert (
            army_rule.ShadowRegion.OPPONENT_DEPLOYMENT_ZONE
            in army_rule.shadow_regions_for_player(state=state, player_id="opponent")
        )
        opening = fight_opening_control(
            tuple(state.objective_control_records), battle_round=1, active_player_id="owner"
        )
        assert opening is not None
        assert (
            opening.result_by_objective_id(marker.objective_marker_id).controlled_by_player_id
            == "opponent"
        )
        physical_state = copy(state)
        physical_state.battle_shocked_unit_ids = []
        controller = _physical_control(
            physical_state, marker.objective_marker_id
        ).controlled_by_player_id
        assert controller == (None if casualty == sole_controller else "opponent")
        payload = current.to_persistence_payload()
        assert (
            LocalGameSession.from_persistence_payload(payload).to_persistence_payload() == payload
        )
        assert (
            ReplayRunner.from_payload(current.replay_artifact(artifact_id=casualty))
            .run()
            .reproduced_exactly
        )


def test_fight_opening_shadow_authenticates_retained_sticky_control(
    disease_definitions: Section02Definitions,
) -> None:
    definitions = _with_july_shadow(disease_definitions)
    battle = scene(
        definitions,
        (selection(definitions, BILEPIPER, "piper"),),
        (selection(definitions, PLAGUEBEARERS, "pb"),),
        phase=BattlePhase.COMMAND,
        active="opponent",
        seed="review:sticky-territory",
    )
    assert battle.state.mission_setup is not None
    home = min(battle.state.mission_setup.objective_markers, key=lambda marker: marker.x_inches)
    x, y = home.x_inches, home.y_inches
    locate(battle, "foe:pb", _formation(x - 2.5, y))
    locate(battle, "own:piper", (Pose.at(x - 6.9, y + 10.5),))
    anchor(battle)
    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    battle.session = session
    assert begin(session).decision_type == "select_movement_unit"
    (sticky,) = battle.state.sticky_objective_control_states
    assert sticky.source_rule_id == "000001132:infected-outbreak"
    assert sticky.objective_id == home.objective_marker_id

    reaction = translate(battle, "foe:pb", -4.0).decision_request
    assert reaction is not None
    assert reaction.decision_type == "submit_stratagem_target_proposal"
    shooting = session.submit_parameterized_payload(
        request_id=reaction.request_id,
        payload=stratagem_decline_payload(),
        result_id="review:sticky:decline:1",
    ).decision_request
    assert shooting is not None
    assert shooting.decision_type == "select_shooting_unit"
    assert (
        choose(session, "complete_shooting_phase", result_id="review:sticky:2").decision_type
        == "select_charging_unit"
    )
    control = _physical_control(battle.state, home.objective_marker_id)
    assert control.controlled_by_player_id is None
    assert not control.contributors
    pre = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(pre).to_persistence_payload() == pre

    choose(session, "complete_charge_phase", result_id="review:sticky:3")
    (target,) = events(session, TARGETS_EVENT)
    assert target["source_rule_id"] == mirth.SOURCE_ID
    assert target["targets"] == ["foe:pb"]
    (modifier,) = events(session, BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT)
    applications = modifier["battle_shock_modifier_applications"]
    assert isinstance(applications, list)
    (shadow,) = applications
    assert isinstance(shadow, dict)
    assert shadow["hook_id"] == army_rule.JULY_HOOK_ID
    modifiers = shadow["modifiers"]
    assert isinstance(modifiers, list)
    assert [row["operand"] for row in modifiers if isinstance(row, dict)] == [1, -1]
    opening = fight_opening_control(
        tuple(battle.state.objective_control_records), battle_round=1, active_player_id="opponent"
    )
    assert opening is not None
    retained = opening.result_by_objective_id(home.objective_marker_id)
    assert retained.controlled_by_player_id == "opponent"
    assert retained.retained_control_source_id == sticky.source_rule_id
    checkpoint = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="sticky:fight"))
        .run()
        .reproduced_exactly
    )

    _assert_missing_opening_control_rejected(session, opening.record_id)


def _assert_missing_opening_control_rejected(session: LocalGameSession, record_id: str) -> None:
    corrupted = deepcopy(session.lifecycle.to_payload())
    state_payload = corrupted["state"]
    state_payload["objective_control_records"] = [
        record
        for record in state_payload["objective_control_records"]
        if record["record_id"] != record_id
    ]
    state_payload["objective_control_record_authorities"] = [
        authority
        for authority in state_payload["objective_control_record_authorities"]
        if authority["objective_control_record_id"] != record_id
    ]
    with pytest.raises(
        GameLifecycleError, match="Fight-start Battle-shock lacks opening Objective Control"
    ):
        GameLifecycle.from_payload(corrupted)


def test_fight_shadow_outcome_uses_eligibility_before_target_footprint_changes(
    disease_definitions: Section02Definitions,
) -> None:
    definitions = _with_july_shadow(disease_definitions)
    battle = scene(
        definitions,
        (selection(definitions, BILEPIPER, "piper"), selection(definitions, DAEMONETTES, "beauty")),
        (
            selection(definitions, BLOODLETTERS, "at-six"),
            selection(definitions, PLAGUEBEARERS, "controller"),
        ),
        phase=BattlePhase.CHARGE,
        active="owner",
        seed="disease-of-mirth:owner",
        rng_seed_label="review:edge-seed:6",
    )
    target = "foe:at-six"
    locate(battle, "foe:controller", _formation(9.5, 10.5))
    locate(
        battle,
        target,
        (
            Pose.at(18.1, 24),
            *(Pose.at(19.6 + 1.4 * (i // 2), 24 + 1.4 * (i % 2)) for i in range(9)),
        ),
    )
    locate(battle, "own:beauty", _formation(20, 27.25))
    locate(battle, "own:piper", (Pose.at(25, 21),))
    anchor(battle)
    assert battle.state.mission_setup is not None
    zone = next(
        zone for zone in battle.state.mission_setup.deployment_zones if zone.player_id == "owner"
    )
    (sole_inside,) = (
        model.model_id
        for model in _models(battle, target)
        if shapely_backend.base_footprint_intersects_deployment_zone(model.base, model.pose, zone)
    )
    home = min(battle.state.mission_setup.objective_markers, key=lambda marker: marker.x_inches)
    initial_control = _physical_control(battle.state, home.objective_marker_id)
    assert initial_control.controlled_by_player_id == "opponent"
    assert {model.unit_instance_id for model in initial_control.contributors} == {"foe:controller"}

    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    request = begin(session)
    if request.decision_type == "select_charging_unit":
        request = choose(session, "complete_charge_phase", result_id="review:charge")
    assert request.decision_type == SEQUENCING_DECISION_TYPE
    state = session.lifecycle.state
    assert state is not None
    opening = fight_opening_control(
        tuple(state.objective_control_records), battle_round=1, active_player_id="owner"
    )
    assert opening is not None
    assert not events(session, "battle_shock_test_resolved")
    _assert_missing_opening_control_rejected(session, opening.record_id)
    before_roll = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(before_roll)
    assert session.to_persistence_payload() == before_roll

    pending = _choose_mirth_first(session, request, result_id="review:rules")
    assert pending.decision_type == "select_mortal_wound_model"
    rolls = events(session, "battle_shock_test_resolved")
    assert [
        row["battle_shock_result"]["passed"]
        for row in rolls
        if isinstance(row["battle_shock_result"], dict)
    ] == [False, True]
    checkpoint = session.to_persistence_payload()
    options = {option.option_id for option in pending.options}
    other_model = min(options - {sole_inside})
    common_pool = sorted(options - {sole_inside, other_model})
    for first in (other_model, sole_inside):
        branch = LocalGameSession.from_persistence_payload(checkpoint)
        healing = choose(branch, first, result_id="review:wound:0")
        casualties = [first]
        for index in (1, 2):
            assert healing.decision_type == "select_mortal_wound_model"
            offered = {option.option_id for option in healing.options}
            chosen = next(model for model in common_pool if model in offered)
            casualties.append(chosen)
            healing = choose(branch, chosen, result_id=f"review:wound:{index}")
        assert healing.decision_type == "select_healing_model"
        assert isinstance(healing.payload, dict)
        assert healing.payload["legal_model_ids"] == sorted(casualties)
        state = branch.lifecycle.state
        assert state is not None
        assert _physical_control(state, home.objective_marker_id) == initial_control
        assert (
            fight_opening_control(
                tuple(state.objective_control_records), battle_round=1, active_player_id="owner"
            )
            == opening
        )
        assert army_rule.unit_within_shadow_of_chaos(
            state=state, player_id="opponent", unit_instance_id=target
        ) == (first != sole_inside)
        saved = branch.to_persistence_payload()
        assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
        assert (
            ReplayRunner.from_payload(branch.replay_artifact(artifact_id=first))
            .run()
            .reproduced_exactly
        )


def _with_dark_master(definitions: Section02Definitions) -> Section02Definitions:
    definitions = _with_july_shadow(definitions)
    package = chaos_daemons_cavalcade_2026_11.catalog_package()
    catalog = definitions.package.army_catalog
    return replace(
        definitions,
        package=replace(
            definitions.package,
            army_catalog=replace(
                catalog,
                datasheets=(*catalog.datasheets, package.army_catalog.datasheet_by_id(BELAKOR)),
                wargear=(
                    *catalog.wargear,
                    *(
                        row
                        for row in package.army_catalog.wargear
                        if row.wargear_id.startswith(BELAKOR + ":")
                    ),
                ),
                detachments=tuple(
                    replace(
                        detachment, unit_datasheet_ids=(*detachment.unit_datasheet_ids, BELAKOR)
                    )
                    for detachment in catalog.detachments
                ),
            ),
            model_geometries=(
                *definitions.package.model_geometries,
                *(
                    row
                    for row in package.model_geometries
                    if row.model_profile_id.startswith(BELAKOR + ":")
                ),
            ),
        ),
    )


@pytest.mark.parametrize("in_range", [True, False], ids=["dark-master-only", "outside-aura"])
def test_fight_shadow_outcome_uses_dark_master_roll_geometry(
    disease_definitions: Section02Definitions, in_range: bool
) -> None:
    definitions = _with_dark_master(disease_definitions)
    battle = scene(
        definitions,
        (selection(definitions, BILEPIPER, "piper"),),
        (
            selection(definitions, BLOODLETTERS, "target"),
            selection(definitions, BELAKOR, "bel"),
        ),
        phase=BattlePhase.CHARGE,
        active="owner",
        seed="roll-review:dark-master",
        rng_seed_label="review:edge-seed:3",
    )
    target_id = "foe:target"
    locate(battle, target_id, _formation(27.5, 13))
    belakor_xy = (23.4, 15.1) if in_range else (12.5, 22)
    locate(battle, "foe:bel", (Pose.at(*belakor_xy),))
    locate(battle, "own:piper", (Pose.at(27.5, 20.5),))
    anchor(battle)
    target = battle.units[target_id]
    casualty = target.own_model_ids()[4]
    assert battle.state.battlefield_state is not None
    return_pose = battle.state.battlefield_state.model_placement_by_id(casualty)
    destroy_models_with_recorded_mortal_wounds(
        state=battle.state,
        decisions=battle.session.lifecycle.decision_controller,
        unit_instance_id=target_id,
        model_instance_ids=(casualty,),
        application_id="fixture:dark-master",
        destroying_player_id="owner",
    )
    assert army_rule.shadow_regions_for_player(state=battle.state, player_id="opponent") == (
        army_rule.ShadowRegion.OWN_DEPLOYMENT_ZONE,
    )
    assert (
        army_rule.unit_within_shadow_of_chaos(
            state=battle.state, player_id="opponent", unit_instance_id=target_id
        )
        is in_range
    )

    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    request = begin(session)
    if request.decision_type == "select_charging_unit":
        request = choose(session, "complete_charge_phase", result_id="review:charge")
    assert session.lifecycle.state is not None
    assert session.lifecycle.state.current_battle_phase is BattlePhase.FIGHT
    assert [row["targets"] for row in events(session, TARGETS_EVENT)] == [[target_id]]
    (row,) = events(session, "battle_shock_test_resolved")
    rolled = row["battle_shock_result"]
    assert isinstance(rolled, dict)
    assert rolled["passed"] is True
    assert rolled["total"] == (9 if in_range else 7)
    (record,) = events(session, BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT)
    applications = record["battle_shock_modifier_applications"]
    assert isinstance(applications, list)
    if in_range:
        (application,) = applications
        assert isinstance(application, dict)
        modifiers = application["modifiers"]
        assert isinstance(modifiers, list)
        (modifier,) = modifiers
        assert isinstance(modifier, dict)
        assert modifier["operand"] == 1
        assert request.decision_type == "select_healing_model"
        assert isinstance(request.payload, dict)
        assert request.payload["legal_model_ids"] == [casualty]
    else:
        assert applications == []
        assert request.decision_type == "submit_movement_proposal"

    checkpoint = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(checkpoint).to_payload() == checkpoint
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="dark-master"))
        .run()
        .reproduced_exactly
    )
    if not in_range:
        return

    revive = next(
        option.option_id
        for option in request.options
        if isinstance(option.payload, dict)
        and option.payload.get("selection_kind") == "revive_model"
    )
    assert return_pose is not None
    for branch in (session, restored):
        placement = choose(branch, revive, result_id="dark-master:revive")
        assert placement.decision_type == "submit_healing_revival_placement"
        _submit_revival_placement(branch, placement, return_pose, result_id="dark-master:placement")
    assert session.to_persistence_payload() == restored.to_persistence_payload()
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="dark-master-revived"))
        .run()
        .reproduced_exactly
    )


def _submit_revival_placement(
    session: LocalGameSession,
    placement: DecisionRequest,
    return_pose: ModelPlacement,
    *,
    result_id: str,
) -> None:
    session.submit_parameterized_payload(
        request_id=placement.request_id,
        payload={
            "proposal_request_id": placement.request_id,
            "proposal_kind": "healing_revival_placement",
            "unit_instance_id": return_pose.unit_instance_id,
            "placement_kind": "return_to_battlefield",
            "attempted_placement": validate_json_value(
                UnitPlacement(
                    army_id=return_pose.army_id,
                    player_id=return_pose.player_id,
                    unit_instance_id=return_pose.unit_instance_id,
                    model_placements=(return_pose,),
                ).to_payload()
            ),
        },
        result_id=result_id,
    )
    assert session.lifecycle.state is not None
    assert session.lifecycle.state.battlefield_state is not None
    assert (
        session.lifecycle.state.battlefield_state.model_placement_by_id(
            return_pose.model_instance_id
        )
        == return_pose
    )


def test_corrupt_realspace_only_revival_restores_before_placing(
    disease_definitions: Section02Definitions,
) -> None:
    definitions = _with_july_shadow(disease_definitions)
    catalog = definitions.package.army_catalog
    detachment_id = DAEMONIC_INCURSION_DETACHMENT_ID
    detachment_row = next(
        row
        for row in faction_detachments_2026_27.detachment_rows()
        if row.detachment_id == detachment_id
    )
    detachment = replace(
        catalog.detachments[0],
        canonical_detachment_id=detachment_id,
        detachment_id=detachment_id,
        name=detachment_row.name,
        detachment_point_cost=detachment_row.detachment_point_cost,
        source_ids=detachment_row.source_ids,
    )
    definitions = replace(
        definitions,
        package=replace(
            definitions.package,
            army_catalog=replace(catalog, detachments=(*catalog.detachments, detachment)),
        ),
    )
    target = "own:target"
    battle = scene(
        definitions,
        (selection(definitions, BLOODLETTERS, "target"),),
        (selection(definitions, BILEPIPER, "piper"),),
        phase=BattlePhase.COMMAND,
        active="owner",
        seed="review:corrupt:source-parity",
        rng_seed_label="review:edge-seed:3",
        detachment_id_by_faction={"chaos-daemons": detachment_id},
    )
    state = battle.state
    assert state.mission_setup is not None
    marker = next(
        row
        for row in state.mission_setup.objective_markers
        if row.objective_marker_id.endswith("-upper-central")
    )
    x, y = marker.x_inches, marker.y_inches
    locate(battle, target, _formation(x - 1, y + 0.3))
    locate(battle, "foe:piper", (Pose.at(x + 2.3, y + 6.2),))
    anchor(battle)
    model_id = battle.units[target].own_model_ids()[4]
    assert state.battlefield_state is not None
    return_pose = state.battlefield_state.model_placement_by_id(model_id)
    lifecycle = battle.session.lifecycle
    destroy_models_with_recorded_mortal_wounds(
        state=state,
        decisions=lifecycle.decision_controller,
        unit_instance_id=target,
        model_instance_ids=(model_id,),
        application_id="fixture:corrupt-source",
        destroying_player_id="opponent",
    )
    assert _physical_control(state, marker.objective_marker_id).controlled_by_player_id == "owner"
    assert not army_rule.unit_within_shadow_of_chaos(
        state=state, player_id="owner", unit_instance_id=target
    )
    state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="test:corrupt-cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    ctx = StratagemEligibilityContext.from_state(
        state=state,
        player_id="owner",
        trigger_kind=TimingTriggerKind.START_PHASE,
        timing_window_id="corrupt:command:window",
    )
    bundle = lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    (record,) = (
        row
        for row in bundle.stratagem_indexes_by_player_id["owner"].all_records()
        if not row.disabled and row.definition.stratagem_id == CORRUPT_REALSPACE_STRATAGEM_ID
    )
    binding = StratagemTargetBinding(
        target_kind=record.definition.target_spec.target_kind,
        target_player_id="owner",
        target_unit_instance_id=target,
    )
    effect = objective_marker_effect_selection(marker.objective_marker_id)
    option = _stratagem_decision_option(
        record=record,
        context=ctx,
        target_binding=binding,
        effect_selection=effect,
    )
    offer = create_stratagem_use_decision_request(state=state, context=ctx, options=(option,))
    lifecycle.decision_controller.request_decision(offer)
    session = session_from_casualty_checkpoint(lifecycle)
    movement = choose(session, option.option_id, result_id="corrupt:use")
    assert movement.decision_type == "select_movement_unit"
    assert army_rule.unit_within_shadow_of_chaos(
        state=state, player_id="owner", unit_instance_id=target
    )
    assert (
        choose(session, target, result_id="corrupt:movement-unit").decision_type
        == "select_movement_action"
    )
    shooting_offer = choose(session, "remain_stationary", result_id="corrupt:hold-position")
    shooting_state = session.lifecycle.state
    assert shooting_state is not None
    assert shooting_state.current_battle_phase is BattlePhase.SHOOTING
    assert shooting_offer.decision_type == STRATAGEM_DECISION_TYPE
    assert shooting_offer.actor_id == "owner"
    context = stratagem_window_context_from_request(shooting_offer)
    assert context.trigger_kind is TimingTriggerKind.DURING_PHASE
    assert context.phase is BattlePhase.SHOOTING
    decline = stratagem_decline_option()
    assert decline in shooting_offer.options
    (draught,) = (option for option in shooting_offer.options if option != decline)
    assert isinstance(draught.payload, dict)
    record_payload = draught.payload["catalog_record"]
    assert isinstance(record_payload, dict)
    definition = record_payload["definition"]
    assert isinstance(definition, dict)
    assert definition["stratagem_id"] == DRAUGHT_OF_TERROR_STRATAGEM_ID
    assert definition["command_point_cost"] == 1
    assert draught.payload["target_binding"] == binding.to_payload()

    charge_offer = choose(session, decline.option_id, result_id="corrupt:decline-draught")
    charge_state = session.lifecycle.state
    assert charge_state is not None
    assert charge_state.current_battle_phase is BattlePhase.CHARGE
    assert charge_offer.decision_type == STRATAGEM_DECISION_TYPE
    assert charge_offer.actor_id == "owner"
    context = stratagem_window_context_from_request(charge_offer)
    assert context.trigger_kind is TimingTriggerKind.DURING_PHASE
    assert context.phase is BattlePhase.CHARGE
    assert {option.option_id for option in charge_offer.options} == {
        decline.option_id,
        f"use-stratagem:{WARP_SURGE_STRATAGEM_ID}:target:{target}",
    }

    healing = choose(session, decline.option_id, result_id="corrupt:decline-warp-surge")
    fight_state = session.lifecycle.state
    assert fight_state is not None
    assert fight_state.current_battle_phase is BattlePhase.FIGHT

    (occurrence,) = events(session, TARGETS_EVENT)
    assert occurrence["source_rule_id"] == mirth.SOURCE_ID
    assert occurrence["targets"] == [target]
    (roll,) = events(session, "battle_shock_test_resolved")
    result = roll["battle_shock_result"]
    assert isinstance(result, dict)
    assert result["passed"] is True
    (application_event,) = events(session, BATTLE_SHOCK_MODIFIER_APPLICATION_EVENT)
    applications = application_event["battle_shock_modifier_applications"]
    assert isinstance(applications, list)
    (shadow,) = applications
    assert isinstance(shadow, dict)
    assert shadow["hook_id"] == army_rule.JULY_HOOK_ID
    modifiers = shadow["modifiers"]
    assert isinstance(modifiers, list)
    assert [row["operand"] for row in modifiers if isinstance(row, dict)] == [1]
    assert healing.decision_type == "select_healing_model"
    assert isinstance(healing.payload, dict)
    assert healing.payload["legal_model_ids"] == [model_id]

    checkpoint = lifecycle.to_payload()
    assert GameLifecycle.from_payload(checkpoint).to_payload() == checkpoint
    snapshot = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(snapshot)
    assert restored.to_persistence_payload() == snapshot

    forged = deepcopy(checkpoint)
    (sticky,) = forged["state"]["sticky_objective_control_states"]
    replay = sticky["replay_payload"]
    assert isinstance(replay, dict)
    replay["shadow_of_chaos_aura_inches"] = 7
    with pytest.raises(
        GameLifecycleError,
        match="ObjectiveControlRecord retained-control source lacks state or expiry authority",
    ):
        GameLifecycle.from_payload(forged)

    choice = next(
        row.option_id
        for row in healing.options
        if isinstance(row.payload, dict) and row.payload.get("selection_kind") == "revive_model"
    )
    for branch in (session, restored):
        placement = choose(branch, choice, result_id="corrupt:revive")
        assert placement.decision_type == "submit_healing_revival_placement"
        placed_checkpoint = branch.to_persistence_payload()
        assert (
            LocalGameSession.from_persistence_payload(placed_checkpoint).to_persistence_payload()
            == placed_checkpoint
        )
        _submit_revival_placement(branch, placement, return_pose, result_id="corrupt:placement")

    assert session.to_persistence_payload() == restored.to_persistence_payload()
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="corrupt-realspace-revived"))
        .run()
        .reproduced_exactly
    )


def _gutpipes_scene(d: Section02Definitions, led: bool) -> Scene:
    battle = scene(
        d,
        (selection(d, BILEPIPER, "piper"), selection(d, PLAGUEBEARERS, "guard")),
        (selection(d, MONSTER, "target"),),
        attachments=(AttachmentDeclaration("piper", "guard"),) if led else (),
        detachment_id_by_faction={
            d.package.army_catalog.factions[0].faction_id: "cavalcade-of-chaos"
        },
    )
    locate(battle, "own:guard", _formation(10, 10))
    locate(battle, "own:piper", (Pose.at(10, 8.5),))
    locate(battle, "foe:target", (Pose.at(38, 29),))
    anchor(battle)
    return battle


@pytest.mark.parametrize(("led", "reroll"), [(False, False), (True, False), (True, True)])
def test_jolly_gutpipes_requires_a_led_unit(
    disease_definitions: Section02Definitions, led: bool, reroll: bool
) -> None:
    """Pack pp. 74-75. A nearby unattached Piper must confer neither benefit."""
    battle = _gutpipes_scene(disease_definitions, led)
    session = battle.session
    request = begin(session)
    assert request.decision_type == "select_movement_unit"
    unit_id = "attached-unit:own:guard" if led else "own:guard"
    assert {o.option_id for o in request.options} == ({unit_id} if led else {"own:piper", unit_id})
    bundle = session.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    for component in ("own:piper", "own:guard"):
        for model in battle.units[component].own_models:
            context = MovementBudgetModifierContext(
                battle.state,
                unit_id if led else component,
                model.model_instance_id,
                model_movement_characteristic(model),
            )
            assert bundle.runtime_modifier_registry.modified_movement_inches(context) == 5 + int(
                led
            )
    # A change to Move cannot also increase movement distance on a Charge.
    assert move_distance_modifiers(state=battle.state, unit_instance_id=unit_id) == ()
    choose(session, unit_id, result_id="gutpipes:select")
    next_request = choose(session, "advance", result_id="gutpipes:advance")
    snapshot = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(snapshot)
    assert restored.to_persistence_payload() == snapshot
    if led:
        assert next_request.actor_id == "owner"
        assert next_request.decision_type == "select_dice_reroll"
        assert {o.option_id for o in next_request.options} == {"decline", "reroll:0"}
        assert not events(restored, "advance_roll_resolved")
        next_request = choose(
            restored, "reroll:0" if reroll else "decline", result_id="gutpipes:choice"
        )
    assert next_request.decision_type == "submit_movement_proposal"
    (resolved,) = events(restored, "advance_roll_resolved")
    assert resolved["unit_instance_id"] == unit_id
    assert len(events(restored, "dice_rolled")) == 1 + int(reroll)
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="gutpipes"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize("led", [False, True])
def test_jolly_gutpipes_six_inch_normal_move(
    disease_definitions: Section02Definitions, led: bool
) -> None:
    battle = _gutpipes_scene(disease_definitions, led)
    unit_id = "attached-unit:own:guard" if led else "own:guard"
    session = battle.session
    begin(session)
    choose(session, unit_id, result_id="move:unit")
    request = choose(session, "normal_move", result_id="move:action")
    restored = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    status = move_formation(restored, request, 6)
    units = ("own:guard", "own:piper") if led else ("own:guard",)
    battlefield = battle.state.battlefield_state
    assert battlefield is not None
    if led:
        assert status.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION, status
        state = restored.lifecycle.state
        assert state is not None
        assert state.battlefield_state is not None
        assert {
            m.model_instance_id: m.pose
            for uid in units
            for m in state.battlefield_state.unit_placement_by_id(uid).model_placements
        } == {
            m.model_instance_id: Pose.at(m.pose.position.x + 6, m.pose.position.y)
            for uid in units
            for m in battlefield.unit_placement_by_id(uid).model_placements
        }
    else:
        assert status.status_kind == LifecycleStatusKind.INVALID, status
        assert "distance" in str(status.payload) or "budget" in str(status.payload), status
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="six-inches"))
        .run()
        .reproduced_exactly
    )
