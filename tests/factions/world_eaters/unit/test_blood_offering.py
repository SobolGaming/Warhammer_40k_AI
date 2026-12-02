"""Native Blood Offering decisions from deterministic, source-backed battle checkpoints."""

from dataclasses import replace

import pytest
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.faction_batch01 import anchor, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import declare_shooting, shooting_request, weapon_rows
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.detachment import StratagemDefinition
from warhammer40k_core.core.ruleset_descriptor import TerrainFeatureKind
from warhammer40k_core.core.terrain_areas import TerrainAreaClassification
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.objective_geometry_sources import mission_objective_geometries
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import load_player_army_list
from warhammer40k_core.engine.replay import ReplayRunner, ReplayRunStatus
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    stratagem_decline_payload,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import TerrainFeatureDefinition
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)


@pytest.fixture(scope="module")
def native_package() -> CanonicalCatalogPackage:
    roster = load_player_army_list(ROSTER_PATH)
    return build_catalog_package(roster, retained_source_rows(roster))


def _checkpoint(
    package: CanonicalCatalogPackage,
    *,
    hazard: bool,
    available_cp: int,
    in_range: bool,
    enabled: bool,
    escape: bool = False,
    terrain: bool = False,
    duplicate: bool = False,
) -> tuple[LocalGameSession, str]:
    catalog = package.army_catalog
    target_sheet_id = "000002622" if hazard else "000002640"
    target_sheet = catalog.datasheet_by_id(target_sheet_id)
    # A declared one-wound matchup allows a native lethal event without injected casualties.
    fragile_sheet = replace(
        target_sheet,
        model_profiles=tuple(
            replace(
                profile,
                characteristics=tuple(
                    CharacteristicValue.from_raw(Characteristic.WOUNDS, 1)
                    if item.characteristic is Characteristic.WOUNDS
                    else item
                    for item in profile.characteristics
                ),
            )
            for profile in target_sheet.model_profiles
        ),
    )
    detachment = next(
        det for det in catalog.detachments if det.detachment_id == source.BERZERKER_WARBAND_ID
    )
    fixture_detachment = replace(
        detachment,
        force_disposition_ids=("purge-the-foe", "take-and-hold"),
        stratagem_ids=(
            (*detachment.stratagem_ids, source.BLOOD_OFFERING_STRATAGEM_ID)
            if enabled
            else detachment.stratagem_ids
        ),
    )
    # The split-pool and out-of-range controls also use a declared favorable attack matchup.
    fixture_catalog = replace(
        catalog,
        detachments=tuple(
            fixture_detachment if row == detachment else row for row in catalog.detachments
        ),
        datasheets=tuple(
            fragile_sheet if row.datasheet_id == target_sheet_id else row
            for row in catalog.datasheets
        ),
        wargear=tuple(
            replace(
                item,
                weapon_profiles=tuple(
                    replace(
                        profile,
                        skill=CharacteristicValue.from_raw(Characteristic.BALLISTIC_SKILL, 2),
                        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 24),
                        armor_penetration=CharacteristicValue.from_raw(
                            Characteristic.ARMOR_PENETRATION, -6
                        ),
                    )
                    for profile in item.weapon_profiles
                ),
            )
            if item.wargear_id == "000002638:hades-autocannon" and (duplicate or not in_range)
            else item
            for item in catalog.wargear
        ),
        stratagems=(
            *catalog.stratagems,
            StratagemDefinition(
                stratagem_id=source.BLOOD_OFFERING_STRATAGEM_ID,
                name="Blood Offering",
                source_id=source.BLOOD_OFFERING_SOURCE_ID,
                command_point_cost=1,
                timing_tags=("any_phase",),
            ),
        ),
    )
    definitions = Section02Definitions(replace(package, army_catalog=fixture_catalog), 0.0)
    own = (selection(definitions, target_sheet_id, "victim"),)
    if duplicate:
        own += (selection(definitions, target_sheet_id, "second-victim"),)
    battle = scene(
        definitions,
        own,
        (
            selection(
                definitions,
                "000002622" if escape else "000002640" if hazard else "000002638",
                "shooter",
            ),
        ),
        phase=BattlePhase.COMMAND if escape else BattlePhase.MOVEMENT,
        active="owner" if hazard or escape else "opponent",
        seed=(
            "blood-offering-escape-1"
            if escape
            else "blood-offering-hazard-1"
            if hazard
            else "blood-offering-native-2"
        ),
        detachment_id_by_faction={"world-eaters": source.BERZERKER_WARBAND_ID},
        terrain_features=(_terrain_objective(),) if terrain else (),
    )
    assert battle.state.mission_setup is not None
    marker = battle.state.mission_setup.objective_markers[0]
    x = marker.x_inches + (7 if terrain or not in_range else 0)
    y = marker.y_inches
    locate(battle, "own:victim", (Pose.at(x, y - 3 if duplicate else y),))
    if duplicate:
        locate(battle, "own:second-victim", (Pose.at(x, y + 3),))
    if terrain:
        geometry = next(
            row
            for row in mission_objective_geometries(battle.state)
            if row.objective_id == marker.objective_marker_id
        )
        assert geometry.marker is None
    locate(
        battle,
        "foe:shooter",
        (Pose.at(x + (3.7 if escape else 8 if hazard else 11), marker.y_inches),),
    )
    anchor(battle)
    if available_cp:
        battle.state.gain_command_points(
            player_id="owner",
            amount=available_cp,
            source_id="blood-offering:fixture",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )
    lifecycle = GameLifecycle.from_payload(battle.session.lifecycle.to_payload())
    return session_from_casualty_checkpoint(lifecycle), marker.objective_marker_id


def _terrain_objective() -> TerrainFeatureDefinition:
    display = TerrainDisplayGeometry.axis_aligned_rectangle(
        center_x_inches=30,
        center_y_inches=22,
        width_inches=16,
        depth_inches=4,
        display_template_id="blood-offering:open-terrain",
    )
    return TerrainFeatureDefinition(
        feature_id="blood-offering:open-terrain",
        feature_kind=TerrainFeatureKind.BATTLEFIELD_DEBRIS_AND_STATUARY,
        footprint_center_x_inches=30,
        footprint_center_y_inches=22,
        footprint_width_inches=16,
        footprint_depth_inches=4,
        rules_footprint_polygon=display.footprint_polygon,
        display_geometry=display,
        classification=TerrainAreaClassification.LIGHT,
    )


def _advance_to_death(
    session: LocalGameSession,
    *,
    hazard: bool,
    duplicate: bool = False,
    fired: bool = False,
) -> DecisionRequest | None:
    shooter, target = ("own:victim", "foe:shooter") if hazard else ("foe:shooter", "own:victim")
    for _ in range(70):
        status = session.advance_until_decision_or_terminal()
        request = status.decision_request
        assert request is not None, status
        state = session.lifecycle.state
        assert state is not None
        if fired and any(
            row.timing is ObjectiveControlTiming.PHASE_END
            and row.phase == "shooting"
            and row.active_player_id == ("owner" if hazard else "opponent")
            and row.battle_round == 1
            for row in state.objective_control_records
        ):
            return None
        if any(option.label.startswith("Blood Offering") for option in request.options):
            return request
        if (
            not fired
            and request.decision_type == "select_shooting_unit"
            and any(option.option_id == shooter for option in request.options)
        ):
            declaration = shooting_request(session, shooter)
            rows = weapon_rows(declaration)
            if hazard:
                rows = [
                    row
                    for row in rows
                    if row["weapon_profile_id"] == "000002622:plasma-pistol:supercharge"
                ]
            assert len(rows) == (1 if hazard else 2)
            targets = [target, "own:second-victim"] if duplicate else [target] * len(rows)
            declare_shooting(session, declaration, rows, targets)
            fired = True
            continue
        _answer_unrelated_choice(session, request)
    raise AssertionError("Native destruction window failed to terminate.")


def _answer_unrelated_choice(session: LocalGameSession, request: DecisionRequest) -> None:
    result_id = f"{request.request_id}:next"
    if request.decision_type == "submit_stratagem_target_proposal":
        status = session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=f"{request.request_id}:decline",
            payload=stratagem_decline_payload(),
        )
    else:
        option_id = next(
            (
                option.option_id
                for option in request.options
                if option.option_id == "remain_stationary"
                or option.option_id.startswith(("complete", "decline", "skip"))
            ),
            request.options[0].option_id,
        )
        status = session.submit_option(
            request_id=request.request_id, option_id=option_id, result_id=result_id
        )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status


@pytest.mark.parametrize("hazard", [False, True])
def test_blood_offering_native_death_accept_decline_restore_and_replay(
    native_package: CanonicalCatalogPackage, hazard: bool
) -> None:
    session, marker_id = _checkpoint(
        native_package, hazard=hazard, available_cp=1, in_range=True, enabled=True
    )
    offered = _advance_to_death(session, hazard=hazard)
    assert offered is not None
    assert offered.actor_id == "owner"
    (use_option,) = [row for row in offered.options if row.label.startswith("Blood Offering")]
    state = session.lifecycle.state
    assert state is not None
    (destruction,) = state.primary_unit_destruction_states
    assert destruction.destroyed_unit_instance_id == "own:victim"
    assert destruction.destroying_player_id == ("owner" if hazard else "opponent")
    assert destruction.active_player_id == destruction.destroying_player_id
    prior = state.objective_control_records[-1]
    assert prior.timing is ObjectiveControlTiming.PHASE_END
    assert prior.phase == "movement"
    assert prior.result_by_objective_id(marker_id).controlled_by_player_id == "owner"
    payload = session.to_persistence_payload()
    for accept in (True, False):
        restored = LocalGameSession.from_persistence_payload(payload)
        assert restored.to_persistence_payload() == payload
        status = restored.submit_option(
            request_id=offered.request_id,
            result_id=f"{offered.request_id}:choice",
            option_id=use_option.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
        follow_up = restored.lifecycle.state
        assert follow_up is not None
        assert follow_up.command_point_total("owner") == int(not accept)
        assert [row.objective_id for row in follow_up.sticky_objective_control_states] == (
            [marker_id] if accept else []
        )
        assert _advance_to_death(restored, hazard=hazard, fired=True) is None
        phase_end = next(
            row
            for row in follow_up.objective_control_records
            if row.timing is ObjectiveControlTiming.PHASE_END
            and row.phase == "shooting"
            and row.active_player_id == ("owner" if hazard else "opponent")
        )
        control = phase_end.result_by_objective_id(marker_id)
        assert control.controlled_by_player_id == ("owner" if accept else None)
        assert bool(control.retained_control_source_id) is accept
        checkpoint = restored.to_persistence_payload()
        assert (
            LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload()
            == checkpoint
        )
        replay = ReplayRunner.from_payload(
            restored.replay_artifact(artifact_id="blood-offering")
        ).run()
        assert replay.status is ReplayRunStatus.REPRODUCED, replay

    forged = session.lifecycle.to_payload()
    forged_prior = forged["state"]["objective_control_records"][-1]
    result = next(row for row in forged_prior["results"] if row["objective_id"] == marker_id)
    result["controlled_by_player_id"] = "opponent"
    with pytest.raises(GameLifecycleError):
        GameLifecycle.from_payload(forged)


@pytest.mark.parametrize(
    ("cp", "in_range", "enabled"), [(0, True, True), (1, False, True), (1, True, False)]
)
def test_blood_offering_does_not_offer_without_both_authorities_and_cp(
    native_package: CanonicalCatalogPackage, cp: int, in_range: bool, enabled: bool
) -> None:
    session, _ = _checkpoint(
        native_package, hazard=False, available_cp=cp, in_range=in_range, enabled=enabled
    )
    assert _advance_to_death(session, hazard=False) is None
    state = session.lifecycle.state
    assert state is not None
    assert any(
        row.destroyed_unit_instance_id == "own:victim"
        for row in state.primary_unit_destruction_states
    )
    assert not any(
        use.stratagem_id == source.BLOOD_OFFERING_STRATAGEM_ID
        for use in state.stratagem_use_records
    )
    assert not state.sticky_objective_control_states


def _submit_lethal_escape(session: LocalGameSession) -> GameState:
    from tests.support.section09_fixtures import propose

    for _ in range(8):
        request = session.advance_until_decision_or_terminal().decision_request
        assert request is not None
        if request.decision_type == "select_movement_action":
            break
        _answer_unrelated_choice(session, request)
    else:
        raise AssertionError("Voluntary Desperate Escape was not offered.")
    status = session.submit_option(
        request_id=request.request_id,
        result_id=f"{request.request_id}:fallback",
        option_id="fall_back:desperate_escape",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    movement = status.decision_request
    assert movement is not None
    state = session.lifecycle.state
    assert state is not None
    assert state.mission_setup is not None
    marker = state.mission_setup.objective_markers[0]
    unit = next(
        unit
        for army in state.army_definitions
        for unit in army.units
        if unit.unit_instance_id == "own:victim"
    )
    result = propose(session, movement, unit, (Pose.at(marker.x_inches - 6, marker.y_inches),))
    assert result.status_kind is not LifecycleStatusKind.INVALID, result
    return state


def test_blood_offering_native_desperate_escape_uses_pre_removal_range(
    native_package: CanonicalCatalogPackage,
) -> None:
    session, marker_id = _checkpoint(
        native_package,
        hazard=False,
        escape=True,
        available_cp=1,
        in_range=True,
        enabled=True,
    )
    state = _submit_lethal_escape(session)
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    assert request.decision_type == "use_stratagem"
    (option,) = [row for row in request.options if row.label.startswith("Blood Offering")]
    (death,) = state.primary_unit_destruction_states
    assert death.destroying_player_id == death.destroyed_player_id == "owner"
    assert death.phase == "movement"
    assert state.objective_control_records[-1].phase == "command"
    result = session.submit_option(
        request_id=request.request_id,
        result_id=f"{request.request_id}:accept",
        option_id=option.option_id,
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result
    (use,) = [
        row
        for row in state.stratagem_use_records
        if row.stratagem_id == source.BLOOD_OFFERING_STRATAGEM_ID
    ]
    assert use.command_point_cost == 1
    (spend,) = [
        entry
        for entry in state.command_point_ledger_for_player("owner").transactions
        if entry.transaction_id == use.command_point_transaction_id
    ]
    assert spend.amount == -1
    (registration,) = [
        event
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == "generic_stratagem_sticky_objective_control_registered"
    ]
    assert isinstance(registration.payload, dict)
    sticky = registration.payload["sticky_objective_control_state"]
    assert isinstance(sticky, dict)
    assert sticky["objective_id"] == marker_id
    # The enemy's higher OC takes it at Movement phase end after the legal use.
    assert not state.sticky_objective_control_states
    movement_end = next(
        row
        for row in state.objective_control_records
        if row.timing is ObjectiveControlTiming.PHASE_END and row.phase == "movement"
    )
    assert movement_end.result_by_objective_id(marker_id).controlled_by_player_id == "opponent"
    checkpoint = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="blood-offering-escape")
    ).run()
    assert replay.status is ReplayRunStatus.REPRODUCED, replay


def test_fully_destroyed_fall_back_completes_without_persisting_movement_state(
    native_package: CanonicalCatalogPackage,
) -> None:
    session, _ = _checkpoint(
        native_package,
        hazard=False,
        escape=True,
        available_cp=1,
        in_range=True,
        enabled=False,
    )
    state = _submit_lethal_escape(session)
    (death,) = state.primary_unit_destruction_states
    assert death.destroyed_unit_instance_id == "own:victim"
    assert death.phase == "movement"
    (activation,) = (
        event.payload
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == "movement_activation_completed"
        and isinstance(event.payload, dict)
        and event.payload.get("unit_instance_id") == death.destroyed_unit_instance_id
    )
    assert isinstance(activation, dict)
    assert activation["movement_phase_action"] == "fall_back"
    assert activation["witness"] is None
    assert activation["destroyed_model_ids"]

    (boundary,) = (
        row
        for row in state.objective_control_records
        if row.timing is ObjectiveControlTiming.PHASE_END
        and row.phase == "movement"
        and row.active_player_id == "owner"
    )
    (authority,) = (
        row
        for row in state.objective_control_record_authorities
        if row.objective_control_record_id == boundary.record_id
    )
    assert authority.boundary_checkpoint.fell_back_unit_state_jsons == ()
    assert not state.stratagem_use_records
    saved = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="fully-destroyed-fall-back")
    ).run()
    assert replay.status is ReplayRunStatus.REPRODUCED, replay


def test_blood_offering_terrain_and_duplicate(native_package: CanonicalCatalogPackage) -> None:
    session, marker_id = _checkpoint(
        native_package,
        hazard=False,
        available_cp=2,
        in_range=True,
        enabled=True,
        terrain=True,
        duplicate=True,
    )
    request = _advance_to_death(session, hazard=False, duplicate=True)
    assert request is not None
    (option,) = [row for row in request.options if row.label.startswith("Blood Offering")]
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == 2
    status = session.submit_option(
        request_id=request.request_id,
        result_id=f"{request.request_id}:secure-terrain",
        option_id=option.option_id,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert state.sticky_objective_control_states[0].objective_id == marker_id
    assert _advance_to_death(session, hazard=False, fired=True) is None
    assert {
        record.destroyed_unit_instance_id for record in state.primary_unit_destruction_states
    } == {"own:victim", "own:second-victim"}
    (use,) = [
        row
        for row in state.stratagem_use_records
        if row.stratagem_id == source.BLOOD_OFFERING_STRATAGEM_ID
    ]
    assert use.command_point_cost == 1
