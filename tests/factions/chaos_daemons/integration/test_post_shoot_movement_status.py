"""Source datasheets through the native shooting and modifier consumers."""

import os
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from tools.ability_support_sources import (
    ability_support_index_inputs,
    load_ability_support_sources,
)
from tools.generate_ability_support_matrix import DEFAULT_SOURCE_JSON_DIR
from tools.run_monster_mash_exalted_deployment import run_scenario, verify_missing_geometry_rejected

from tests.factions.chaos_daemons.movement import move_formation
from tests.support.faction_batch01 import Scene, anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import (
    choose,
    declare_shooting,
    pending,
    shooting_payload,
    shooting_request,
    weapon_rows,
)
from tests.support.section11_fixtures import begin
from tests.support.section11_fixtures import choose as select_option
from tests.support.wahapedia_source_fixtures import (
    bridge_package_id,
    catalog_package_id,
    catalog_version,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import BaseSizeDefinition
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
    ModelGeometryDiagnosticReason,
)
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
    validate_roster_legality,
)
from warhammer40k_core.engine.catalog_selected_target_effects import (
    CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_SELECTED_EVENT,
    SELECT_CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_DECISION_TYPE,
)
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration, EffectExpirationBoundary
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.movement_budget_modifiers import (
    MovementBudgetModifierContext,
    model_movement_characteristic,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.phases.shooting_requests import (
    request_out_of_phase_shooting_declaration,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AdvanceRollModifierContext,
    ChargeRollModifierContext,
    RuntimeModifierRegistry,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_generation import (
    CatalogGenerationError,
    build_canonical_catalog_package,
    build_canonical_catalog_report,
)
from warhammer40k_core.rules.rule_ir import (
    RuleEffectKind,
    RuleEffectSpec,
    RuleEffectSpecPayload,
    parameter_payload,
)
from warhammer40k_core.rules.selected_source_index import load_selected_source_rows
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11,
    chaos_daemons_roster_2026_07,
    faction_detachments_2026_27,
)
from warhammer40k_core.rules.wahapedia_bridge import (
    ModelHeightOverride,
    build_wahapedia_canonical_bridge_artifacts,
)
from warhammer40k_core.rules.wahapedia_bridge_defaults import (
    AELDARI_NIGHT_SPINNER_HEIGHT_OVERRIDES,
    DEFAULT_HEIGHT_OVERRIDES,
    PdfDatasheetCorrection,
)
from warhammer40k_core.rules.wahapedia_bridge_rows import BridgeSourceArtifact, SelectedSourceRows

EXALTED = "000001126"
FLAMERS = "000001125"
RUKKATRUKK = "000001542"
CORPUSCARII = "000000844"
BARBGAUNTS = "000002686"
TARGET = "000004080"
BELAKOR = "000001148"
NIGHT_SPINNER = "000000611"
TARGET_UNIT = "foe:target"
ATTACHED_UNIT = "own:bodyguard"
_STATUS_DATASHEET_IDS = (
    EXALTED,
    FLAMERS,
    RUKKATRUKK,
    CORPUSCARII,
    BARBGAUNTS,
    TARGET,
    BELAKOR,
    NIGHT_SPINNER,
)

_SOURCE_GEOMETRY = (
    (EXALTED, "Exalted Flamer", 50.0),
    (RUKKATRUKK, "Rukkatrukk Squigbuggy", 50.0),
    (CORPUSCARII, "Corpuscarii Electro-priests", 40.0),
    (BARBGAUNTS, "Barbgaunts", 45.0),
)
_RULE_CASES = [
    (EXALTED, ":pink-fire", "aflame", "c", 3),
    (EXALTED, ":pink-fire", "aflame", "j", 4),
    (RUKKATRUKK, ":squig-launchas:standard", "hindered", "s", 3),
    (RUKKATRUKK, ":squig-launchas:standard", "hindered", "4", 4),
    (CORPUSCARII, ":electrostatic-gauntlets:ranged", "shocked", "a", None),
    (BARBGAUNTS, ":barblauncher:standard", "disrupted", "a", None),
]
_DETACHMENT_IDS = {
    "CD": "cavalcade-of-chaos",
    "ORK": "war-horde",
    "AdM": "rad-zone-corps",
    "TYR": "invasion-fleet",
    "EC": "court-of-the-phoenician",
    "AE": "path-of-the-outcast",
}


def _monster_mash_flamer_heights() -> tuple[ModelHeightOverride, ...]:
    catalog = chaos_daemons_monster_mash_2026_11.catalog_package()
    names = {f"{FLAMERS}:flamers": "Flamers", f"{FLAMERS}:pyrocaster": "Pyrocaster"}
    heights: list[ModelHeightOverride] = []
    for record in catalog.model_geometries:
        if record.model_profile_id not in names:
            continue
        (evidence,) = (
            row for row in record.evidence if row.measurement_kind is GeometryMeasurementKind.HEIGHT
        )
        assert evidence.document_reference is not None
        heights.append(
            ModelHeightOverride(
                datasheet_id=FLAMERS,
                model_name=names[record.model_profile_id],
                height=dict(evidence.source_dimensions)["height"],
                height_units=evidence.source_units,
                height_source_id=evidence.source_id,
                height_document_reference=evidence.document_reference,
                reviewer_status=evidence.reviewer_status,
                evidence_kind=evidence.evidence_kind,
            )
        )
    assert {height.model_name for height in heights} == set(names.values())
    return tuple(heights)


@pytest.fixture(scope="module")
def status_sources() -> tuple[BridgeSourceArtifact, ...]:
    return load_ability_support_sources(DEFAULT_SOURCE_JSON_DIR)


def _status_catalog_sources(
    request: pytest.FixtureRequest,
) -> tuple[BridgeSourceArtifact, ...] | SelectedSourceRows:
    # Covered CI already has the exact index. A supplied invalid index is an error;
    # standalone runs with no index retain the full source builder.
    index = os.environ.get("SELECTED_ARMY_SOURCE_INDEX")
    if index is None:
        return cast(tuple[BridgeSourceArtifact, ...], request.getfixturevalue("status_sources"))
    if not index.strip():
        raise ValueError("SELECTED_ARMY_SOURCE_INDEX must not be empty.")
    return load_selected_source_rows(
        Path(index),
        input_files=ability_support_index_inputs(DEFAULT_SOURCE_JSON_DIR),
        datasheet_ids=_STATUS_DATASHEET_IDS,
    )


@pytest.fixture(scope="module")
def status_definitions(request: pytest.FixtureRequest) -> Section02Definitions:
    # Explicit test-only heights let the engine place the unmodified source units.
    # They provide no geometry admission or measured height for any physical model.
    heights = tuple(
        ModelHeightOverride(
            datasheet_id=sheet,
            model_name=name,
            height=height,
            height_units=GeometrySourceUnits.MILLIMETERS,
            height_source_id=f"test:post-shoot-status:{sheet}:{index}:height",
            height_document_reference="Test-only bounded shooting geometry",
            reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
            evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
        )
        for index, (sheet, name, height) in enumerate(_SOURCE_GEOMETRY)
    )
    tables = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=_status_catalog_sources(request),
        bridge_package_id=bridge_package_id(),
        datasheet_ids=_STATUS_DATASHEET_IDS,
        height_overrides=(
            *DEFAULT_HEIGHT_OVERRIDES,
            *AELDARI_NIGHT_SPINNER_HEIGHT_OVERRIDES,
            *_monster_mash_flamer_heights(),
            *heights,
        ),
    )
    package = build_canonical_catalog_package(
        package_id=catalog_package_id(), catalog_version=catalog_version(), source_artifacts=tables
    )
    catalog = package.army_catalog
    source_detachments = {
        row.detachment_id: row for row in faction_detachments_2026_27.detachment_rows()
    }
    detachments = tuple(
        DetachmentDefinition(
            canonical_detachment_id=detachment_id,
            detachment_id=detachment_id,
            name=source_detachments[detachment_id].name,
            faction_id=faction.faction_id,
            detachment_point_cost=source_detachments[detachment_id].detachment_point_cost,
            unit_datasheet_ids=tuple(
                sheet.datasheet_id
                for sheet in catalog.datasheets
                if set(sheet.keywords.faction_keywords) & set(faction.faction_keywords)
            ),
            force_disposition_ids=("purge-the-foe", "take-and-hold"),
            source_ids=source_detachments[detachment_id].source_ids,
        )
        for faction in catalog.factions
        if (detachment_id := _DETACHMENT_IDS.get(faction.faction_id)) is not None
    )
    return Section02Definitions(
        replace(package, army_catalog=replace(catalog, detachments=detachments)), 0.0
    )


def _shoot_scene(
    definitions: Section02Definitions,
    sheet: str,
    *,
    seed: str = "a",
    target_sheet: str = TARGET,
    source_goes_second: bool = False,
    phase: BattlePhase = BattlePhase.SHOOTING,
) -> Scene:
    attached = sheet == EXALTED
    own: tuple[UnitMusterSelection, ...] = (selection(definitions, sheet, "source"),)
    if attached:
        own += (selection(definitions, FLAMERS, "bodyguard"),)
    battle = scene(
        definitions,
        own,
        (selection(definitions, target_sheet, "target", full=True),),
        attachments=(AttachmentDeclaration("source", "bodyguard"),) if attached else (),
        phase=phase,
        seed=f"post-shoot-status:{sheet}:{seed}",
        detachment_id_by_faction=_DETACHMENT_IDS,
    )
    locate(
        battle,
        "own:source",
        tuple(
            Pose.at(12.0, 12.0 + 2.0 * index)
            for index in range(len(battle.units["own:source"].own_models))
        ),
    )
    if attached:
        locate(battle, ATTACHED_UNIT, tuple(Pose.at(10.0, 12.0 + i * 1.8) for i in range(3)))
    locate(
        battle,
        TARGET_UNIT,
        tuple(
            Pose.at(19.0 + 1.45 * (i // 5), 11.0 + 1.45 * (i % 5))
            for i in range(len(battle.units[TARGET_UNIT].own_models))
        ),
    )
    if source_goes_second:
        battle.state.turn_order = ("opponent", "owner")
    anchor(battle)
    return battle


def _target_request(battle: Scene, sheet: str, weapon_suffix: str) -> DecisionRequest | None:
    begin(battle.session)
    shooting_component = ATTACHED_UNIT if sheet == EXALTED else "own:source"
    shooting_unit = rules_unit_view_by_id(state=battle.state, unit_instance_id=shooting_component)
    request = shooting_request(battle.session, shooting_unit.unit_instance_id)
    return _resolve_shots(battle, request, (weapon_suffix,))


def _resolve_shots(
    battle: Scene,
    request: DecisionRequest,
    weapon_suffixes: tuple[str, ...],
    *,
    out_of_phase: bool = False,
) -> DecisionRequest | None:
    rows = weapon_rows(request)
    for suffix in weapon_suffixes:
        assert any(cast(str, row["weapon_profile_id"]).endswith(suffix) for row in rows)
    selected = [
        row for row in rows if cast(str, row["weapon_profile_id"]).endswith(weapon_suffixes)
    ]
    declare_shooting(battle.session, request, selected, [TARGET_UNIT] * len(selected))
    return _post_shoot_choice(battle, out_of_phase=out_of_phase)


def _post_shoot_choice(battle: Scene, *, out_of_phase: bool = False) -> DecisionRequest | None:
    for _ in range(120):
        request = pending(battle.session)
        if request.decision_type == SELECT_CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_DECISION_TYPE:
            return request
        if out_of_phase and battle.state.out_of_phase_shooting_state is None:
            return None
        if request.decision_type in {"select_shooting_unit", "select_charging_unit"}:
            return None
        option = next(
            (
                opt
                for opt in request.options
                if opt.option_id in {"decline", "keep", "keep_all_modifiers"}
            ),
            request.options[0],
        )
        choose(battle.session, request, option.option_id)
    raise AssertionError("The native shooting sequence did not reach its selected-target boundary.")


def _recorded_successful_hit(battle: Scene) -> bool:
    return any(
        row["step"] == "hit" and cast(dict[str, JsonValue], row["payload"])["successful"] is True
        for row in events(battle.session, "attack_sequence_step")
    )


def _gate_rolls(battle: Scene) -> list[dict[str, JsonValue]]:
    return [
        row
        for row in events(battle.session, "dice_rolled")
        if cast(dict[str, JsonValue], row["spec"])["roll_type"]
        == "catalog.post_shoot_hit_target.gate"
    ]


def _modifiers(battle: Scene) -> tuple[float, tuple[int, ...], tuple[int, ...]]:
    target = battle.units[TARGET_UNIT]
    model = target.own_models[0]
    state = battle.state
    registry = RuntimeModifierRegistry()
    movement = registry.modified_movement_inches(
        MovementBudgetModifierContext(
            state, TARGET_UNIT, model.model_instance_id, model_movement_characteristic(model)
        )
    )
    advance = registry.advance_roll_modifiers(AdvanceRollModifierContext(state, TARGET_UNIT, ()))
    charge = registry.charge_roll_modifiers(ChargeRollModifierContext(state, TARGET_UNIT, ()))
    return movement, tuple(m.operand for m in advance), tuple(m.operand for m in charge)


@pytest.mark.parametrize("phase", [BattlePhase.SHOOTING, BattlePhase.MOVEMENT])
@pytest.mark.parametrize(
    ("sheet", "weapon_suffix", "seed"),
    [
        (EXALTED, ":pink-fire", "2"),
        (RUKKATRUKK, ":squig-launchas:standard", "4"),
        (CORPUSCARII, ":electrostatic-gauntlets:ranged", "a"),
        (BARBGAUNTS, ":barblauncher:standard", "a"),
    ],
)
def test_native_phase_locked_post_shoot_status_skips_granted_out_of_phase_attacks(
    status_definitions: Section02Definitions,
    sheet: str,
    weapon_suffix: str,
    seed: str,
    phase: BattlePhase,
) -> None:
    battle = _shoot_scene(status_definitions, sheet, seed=seed, phase=phase)
    original_modifiers = _modifiers(battle)
    lifecycle = battle.session.lifecycle
    state = battle.state
    assert state.active_player_id == "owner"
    assert state.current_battle_phase is phase

    shooting = lifecycle._shooting_phase_handler  # pyright: ignore[reportPrivateUsage]
    # The timing rule that grants shooting has already resolved at this checkpoint.
    # Declaration, model and unit completion, dice, and continuation use the native path.
    status = request_out_of_phase_shooting_declaration(
        state=state,
        decisions=lifecycle.decision_controller,
        army_catalog=lifecycle.config.army_catalog,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        player_id="owner",
        unit_instance_id=ATTACHED_UNIT if sheet == EXALTED else "own:source",
        parent_phase=phase,
        source_rule_id="test:granted-shooting",
        source_decision_request_id="test:granted-shooting:choice",
        source_decision_result_id="test:granted-shooting:result",
        source_context={},
        target_unit_ids=(TARGET_UNIT,),
        runtime_modifier_registry=shooting.runtime_modifier_registry,
        completion_hooks=shooting.attack_sequence_completed_hooks,
    )
    assert status.decision_request is not None
    weapon_suffixes = (
        (weapon_suffix, ":flickering-flames:standard") if sheet == EXALTED else (weapon_suffix,)
    )
    assert (
        _resolve_shots(battle, status.decision_request, weapon_suffixes, out_of_phase=True) is None
    )
    assert _recorded_successful_hit(battle)
    source_model_ids = set(battle.units["own:source"].own_model_ids())
    completed_models = {
        model_id
        for row in events(battle.session, "attack_sequence_models_attacked")
        for model_id in cast(list[str], row["model_instance_ids"])
    }
    assert source_model_ids <= completed_models
    assert events(battle.session, "out_of_phase_shooting_completed")
    assert state.current_battle_phase is phase
    assert state.out_of_phase_shooting_state is None
    assert not events(battle.session, "catalog_post_shoot_hit_target_effect_requested")
    assert not _gate_rolls(battle)
    assert not events(battle.session, CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_SELECTED_EVENT)
    assert not state.persisting_effects_for_unit(TARGET_UNIT)
    assert _modifiers(battle) == original_modifiers


@pytest.mark.parametrize(
    ("sheet", "weapon_suffix", "status_label", "seed", "expected_roll"), _RULE_CASES
)
def test_native_post_shoot_status_uses_the_source_boundary_and_all_three_modifiers(
    status_definitions: Section02Definitions,
    sheet: str,
    weapon_suffix: str,
    status_label: str,
    seed: str,
    expected_roll: int | None,
) -> None:
    battle = _shoot_scene(status_definitions, sheet, seed=seed)
    normal = _modifiers(battle)
    request = _target_request(battle, sheet, weapon_suffix)
    assert request is not None
    assert not _gate_rolls(battle)
    payload = cast(dict[str, JsonValue], request.payload)
    assert payload["available_target_unit_instance_ids"] == [TARGET_UNIT]
    if sheet in {EXALTED, RUKKATRUKK}:
        assert payload["source_model_instance_id"] == battle.units["own:source"].own_model_ids()[0]
        assert any(
            event.event_id == payload["attack_sequence_completed_event_id"]
            and event.event_type == "attack_sequence_models_attacked"
            for event in battle.session.lifecycle.decision_controller.event_log.records
        )
    else:
        assert payload["source_model_instance_id"] is None
    if sheet == EXALTED:
        with pytest.raises(DecisionError, match="finite action space"):
            choose(battle.session, request, "invalid-target")
        assert pending(battle.session) == request
        assert not _gate_rolls(battle)

    choose(battle.session, request, request.options[0].option_id)
    if sheet == EXALTED:
        checkpoint = battle.session.to_persistence_payload()
        assert (
            LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload()
            == checkpoint
        )
        replay = ReplayRunner.from_payload(
            battle.session.replay_artifact(artifact_id="flames-of-change")
        ).run()
        assert replay.reproduced_exactly, replay
    rolls = _gate_rolls(battle)
    assert [roll["total"] for roll in rolls] == ([] if expected_roll is None else [expected_roll])
    selected = events(battle.session, CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_SELECTED_EVENT)
    assert len(selected) == 1
    if expected_roll == 3:
        assert selected[0]["persisting_effects"] == []
        assert _modifiers(battle) == normal
        return

    effects = battle.state.persisting_effects_for_unit(TARGET_UNIT)
    assert len(effects) == 4
    assert {effect.expiration for effect in effects} == {
        EffectExpiration.end_turn(battle_round=1, player_id="opponent")
    }
    rule_effects = tuple(
        RuleEffectSpec.from_payload(
            cast(RuleEffectSpecPayload, cast(dict[str, JsonValue], effect.effect_payload)["effect"])
        )
        for effect in effects
    )
    assert [
        parameter_payload(effect.parameters)["status"]
        for effect in rule_effects
        if effect.kind is RuleEffectKind.SET_CONTEXTUAL_STATUS
    ] == [status_label]
    assert _modifiers(battle) == (normal[0] - 2, (-2,), (-2,))
    battle.state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.turn_end(battle_round=1, player_id="owner")
    )
    assert _modifiers(battle) == (normal[0] - 2, (-2,), (-2,))
    battle.state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.turn_end(battle_round=1, player_id="opponent")
    )
    assert _modifiers(battle) == normal


@pytest.mark.parametrize(
    ("source_sheet", "weapon_suffix", "target_sheet"),
    [
        (EXALTED, ":flickering-flames:standard", TARGET),
        (EXALTED, ":pink-fire", BELAKOR),
        (EXALTED, ":pink-fire", RUKKATRUKK),
        (RUKKATRUKK, ":sawn-off-shotgun:standard", TARGET),
        (BARBGAUNTS, ":barblauncher:standard", RUKKATRUKK),
    ],
)
def test_native_post_shoot_status_skips_wrong_source_weapon_or_target(
    status_definitions: Section02Definitions,
    source_sheet: str,
    weapon_suffix: str,
    target_sheet: str,
) -> None:
    battle = _shoot_scene(status_definitions, source_sheet, target_sheet=target_sheet)
    assert _target_request(battle, source_sheet, weapon_suffix) is None
    assert _recorded_successful_hit(battle)
    assert not _gate_rolls(battle)
    assert not events(battle.session, CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_SELECTED_EVENT)
    assert not battle.state.persisting_effects_for_unit(TARGET_UNIT)


def test_native_opponent_turn_boundary_rolls_into_the_next_battle_round(
    status_definitions: Section02Definitions,
) -> None:
    battle = _shoot_scene(status_definitions, BARBGAUNTS, source_goes_second=True)
    request = _target_request(battle, BARBGAUNTS, ":barblauncher:standard")
    assert request is not None
    choose(battle.session, request, request.options[0].option_id)
    effects = battle.state.persisting_effects_for_unit(TARGET_UNIT)
    assert len(effects) == 4
    assert {effect.expiration for effect in effects} == {
        EffectExpiration.end_turn(battle_round=2, player_id="opponent")
    }
    battle.state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.turn_end(battle_round=1, player_id="owner")
    )
    assert battle.state.persisting_effects_for_unit(TARGET_UNIT) == effects
    battle.state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.turn_end(battle_round=2, player_id="opponent")
    )
    assert not battle.state.persisting_effects_for_unit(TARGET_UNIT)


def test_source_mustering_applies_both_manifestation_of_destruction_restrictions(
    status_definitions: Section02Definitions,
) -> None:
    catalog = status_definitions.package.army_catalog
    original = next(row for row in catalog.detachments if row.detachment_id == "cavalcade-of-chaos")
    enhancement = EnhancementDefinition(
        enhancement_id="test:post-shoot-status:enhancement",
        name="Test enhancement",
        source_id="test:post-shoot-status:roster",
        points=10,
    )
    detachment = replace(original, enhancement_ids=(enhancement.enhancement_id,))
    catalog = replace(
        catalog,
        detachments=tuple(
            detachment if row.detachment_id == detachment.detachment_id else row
            for row in catalog.detachments
        ),
        enhancements=(*catalog.enhancements, enhancement),
    )
    flamer = selection(status_definitions, EXALTED, "restricted")
    bearer = flamer.model_profile_selections[0].model_profile_id
    request = ArmyMusterRequest(
        army_id="roster",
        player_id="owner",
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection(
            detachment.faction_id, (detachment.detachment_id,), (enhancement.enhancement_id,)
        ),
        force_disposition_id="take-and-hold",
        unit_selections=(flamer,),
        warlord_selection=WarlordSelection(
            unit_selection_id="restricted",
            source_id="test:warlord",
            model_profile_id=bearer,
            model_index=1,
        ),
        enhancement_assignments=(
            EnhancementAssignment(
                enhancement_id=enhancement.enhancement_id,
                target_unit_selection_id="restricted",
                model_profile_id=bearer,
                model_index=1,
                source_id="test:enhancement-assignment",
            ),
        ),
    )
    report = validate_roster_legality(
        catalog=catalog,
        request=request,
        model_geometries=status_definitions.package.model_geometries,
    )
    ability = next(
        row
        for row in catalog.datasheet_by_id(EXALTED).abilities
        if row.ability_id == f"{EXALTED}:manifestation-of-destruction"
    )
    assert {
        row.violation_code for row in report.violations if row.source_id == ability.source_id
    } == {"enhancement_datasheet_forbidden", "warlord_forbidden"}


def test_stock_exalted_flamer_requires_catalog_geometry_before_native_muster(
    status_sources: tuple[BridgeSourceArtifact, ...],
) -> None:
    source_rows = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=status_sources,
        bridge_package_id=bridge_package_id(),
        datasheet_ids=(FLAMERS, EXALTED),
        pdf_corrections=(
            PdfDatasheetCorrection(
                datasheet_id=EXALTED,
                source_id=(
                    chaos_daemons_roster_2026_07.EXPECTED_CURRENT_FACTION_SOURCE_PACKAGE_ID
                    + f":datasheet:{EXALTED}:pages-58-59"
                ),
                removed_keywords=("Shadow Legion",),
                source_package_version="2026-07",
            ),
        ),
        height_overrides=_monster_mash_flamer_heights(),
        report_missing_height=True,
    )
    report = build_canonical_catalog_report(
        package_id=catalog_package_id(),
        catalog_version=catalog_version(),
        source_artifacts=source_rows,
    )
    profile_id = f"{EXALTED}:exalted-flamer"
    (blocked,) = report.blocking_diagnostics()
    assert blocked.model_profile_id == profile_id
    assert blocked.reason is ModelGeometryDiagnosticReason.MISSING_HEIGHT
    with pytest.raises(CatalogGenerationError, match="missing_height"):
        report.require_success()

    assert report.package is not None
    draft = report.package.army_catalog
    exalted = draft.datasheet_by_id(EXALTED)
    (profile,) = exalted.model_profiles
    assert profile.base_size == BaseSizeDefinition.oval(length_mm=75, width_mm=42)
    assert (
        "gw-11e-warhammer-event-companion-v1-1-2026-07:base-size:page-65-chaos-daemons-exalted-flamer"
        in profile.source_ids
    )
    assert "shadow legion" not in {keyword.casefold() for keyword in exalted.effective_keywords}
    assert {
        target.bodyguard_datasheet_id
        for eligibility in exalted.attachment_eligibilities
        for target in eligibility.targets
    } == {FLAMERS}
    verify_missing_geometry_rejected()


def test_stock_exalted_flame_formation_deploys_and_replays() -> None:
    run_scenario()


def test_night_spinner_preserves_weapon_and_source_turn_boundary(
    status_definitions: Section02Definitions,
) -> None:
    unqualified = _shoot_scene(status_definitions, NIGHT_SPINNER)
    assert _target_request(unqualified, NIGHT_SPINNER, ":twin-shuriken-catapult:standard") is None
    assert _recorded_successful_hit(unqualified)
    assert not unqualified.state.persisting_effects_for_unit(TARGET_UNIT)

    battle = _shoot_scene(status_definitions, NIGHT_SPINNER)
    baseline = _modifiers(battle)
    request = _target_request(battle, NIGHT_SPINNER, ":doomweaver:standard")
    assert request is not None
    choose(battle.session, request, request.options[0].option_id)
    assert not _gate_rolls(battle)
    assert _modifiers(battle) == (baseline[0] - 2, (), (-2,))
    effects = battle.state.persisting_effects_for_unit(TARGET_UNIT)
    assert {effect.expiration for effect in effects} == {
        EffectExpiration.start_turn(battle_round=2, player_id="owner")
    }
    battle.state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.turn_end(battle_round=1, player_id="opponent")
    )
    assert _modifiers(battle) == (baseline[0] - 2, (), (-2,))
    battle.state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.turn_start(battle_round=2, player_id="owner")
    )
    assert _modifiers(battle) == baseline


@pytest.mark.parametrize("attached", [True, False])
def test_blazing_warpfire_after_advancing(
    status_definitions: Section02Definitions, attached: bool
) -> None:
    """Pack pp. 58-59 and v1008. Only a led unit gains Assault."""
    d = status_definitions
    battle = scene(
        d,
        (selection(d, EXALTED, "source"), selection(d, FLAMERS, "bodyguard")),
        (selection(d, TARGET, "target", full=True),),
        attachments=(AttachmentDeclaration("source", "bodyguard"),) if attached else (),
        phase=BattlePhase.MOVEMENT,
        detachment_id_by_faction=_DETACHMENT_IDS,
    )
    locate(battle, "own:source", (Pose.at(12.4, 12.9),))
    locate(battle, ATTACHED_UNIT, tuple(Pose.at(10, 12 + 1.8 * i) for i in range(3)))
    locate(
        battle,
        TARGET_UNIT,
        tuple(
            Pose.at(19 + 1.45 * (i // 5), 11 + 1.45 * (i % 5))
            for i in range(len(battle.units[TARGET_UNIT].own_models))
        ),
    )
    anchor(battle)
    session = battle.session
    unit_id = "attached-unit:own:bodyguard" if attached else "own:source"
    begin(session)
    select_option(session, unit_id, result_id="warp:unit")
    proposal = select_option(session, "advance", result_id="warp:advance")
    status = move_formation(session, proposal, 1.0)
    assert status.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION, status
    if not attached:
        select_option(session, ATTACHED_UNIT, result_id="warp:guard")
        select_option(session, "remain_stationary", result_id="warp:stationary")
    request = pending(session)
    assert request.decision_type == "select_shooting_unit", request.decision_type
    assert (unit_id in {o.option_id for o in request.options}) == attached
    if attached:
        kinds = select_option(session, unit_id, result_id="warp:shooter")
        assert {o.option_id for o in kinds.options} == {"assault"}
        shot = select_option(session, "assault", result_id="warp:type")
        weapons = weapon_rows(shot)
        assert {str(w["model_instance_id"]) for w in weapons} == {
            m.model_instance_id
            for uid in ("own:source", ATTACHED_UNIT)
            for m in battle.units[uid].own_models
        }
        assert {str(w["weapon_profile_id"]).split(":")[-1] for w in weapons} >= {
            "blue-fire",
            "pink-fire",
        }
        # Resolve the actual Assault declaration and its after-shooting choice.
        (pink,) = (w for w in weapons if str(w["weapon_profile_id"]).endswith(":pink-fire"))
        payload = shooting_payload(shot, [pink], [TARGET_UNIT])
        assert isinstance(payload, dict)
        declarations = payload["declarations"]
        assert isinstance(declarations, list)
        (declaration,) = declarations
        assert isinstance(declaration, dict)
        declaration["shooting_type"] = "assault"
        result = session.submit_parameterized_payload(
            request_id=shot.request_id, result_id="warp:declare", payload=payload
        )
        assert result.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION, result
        step = _post_shoot_choice(battle)
        assert step is not None
        assert step.actor_id == "owner"
        assert isinstance(step.payload, dict)
        assert step.payload["available_target_unit_instance_ids"] == [TARGET_UNIT]
        assert (
            step.payload["source_model_instance_id"]
            == battle.units["own:source"].own_model_ids()[0]
        )
        choose(session, step, step.options[0].option_id)
        assert len(_gate_rolls(battle)) == 1
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="blazing"))
        .run()
        .reproduced_exactly
    )
