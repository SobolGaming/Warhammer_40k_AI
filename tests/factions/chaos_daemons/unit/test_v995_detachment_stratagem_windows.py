"""September v1.2 Stratagem costs, triggers and turn ownership."""

from collections.abc import Callable
from copy import copy
from dataclasses import replace
from pathlib import Path

import pytest

from tests.setup_completion_helpers import (
    record_completed_command_occurrences_for_fixture,
    record_current_battlefield_placements_for_fixture,
)
from tests.support.faction_batch01 import anchor, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section11_fixtures import begin
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldRemovalKind,
    BattlefieldTransitionBatch,
    ModelPlacement,
    ModelRemovalRecord,
    UnitPlacement,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.effects import PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.cavalcade_of_chaos import (  # noqa: E501
    stratagems as cavalcade,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.daemonic_incursion import (  # noqa: E501
    stratagems as incursion,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.shadow_legion import (  # noqa: E501
    stratagems as shadow,
)
from warhammer40k_core.engine.faction_rule_execution import default_faction_rule_execution_registry
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.generic_rule_ability_effects import (
    generic_rule_ability_effects_for_unit,
)
from warhammer40k_core.engine.generic_rule_ability_registry import GenericRuleAbilitySource
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.reserve_arrival_requirements import reposition_destruction_policy
from warhammer40k_core.engine.reserves import ReserveKind, ReserveState, ReserveStatus
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.stratagems_generic_metadata import stratagem_turn_unavailable_reason
from warhammer40k_core.engine.timing_windows import TimingTriggerKind as Trigger
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_cavalcade_2026_11,
    chaos_daemons_monster_mash_2026_11,
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_v995_catalog_correction_2026_12 as catalog_correction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_daemonic_incursion_ir_support_2026_27 import (  # noqa: E501
    DENIZENS_OF_THE_WARP_DEEP_STRIKE_DISTANCE_ABILITY,
    DENIZENS_OF_THE_WARP_DESCRIPTOR_ID,
    DENIZENS_OF_THE_WARP_STRATAGEM_ID,
    DRAUGHT_OF_TERROR_STRATAGEM_ID,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_generic_ir_support_2026_27 import (  # noqa: E501
    generic_rule_ir_by_coverage_descriptor_id,
)


@pytest.mark.parametrize(
    ("contribute", "name", "phase", "trigger", "cp", "own_turn_reason", "opponent_turn_reason"),
    [
        pytest.param(
            cavalcade.runtime_contribution,
            "From Beyond the Veil",
            BattlePhase.MOVEMENT,
            Trigger.END_PHASE,
            2,
            None,
            None,
            id="veil",
        ),
        pytest.param(
            incursion.runtime_contribution,
            "Warp Surge",
            BattlePhase.CHARGE,
            Trigger.DURING_PHASE,
            1,
            None,
            "stratagem_requires_own_turn",
            id="warp-surge",
        ),
        pytest.param(
            incursion.runtime_contribution,
            "Draught of Terror",
            BattlePhase.SHOOTING,
            Trigger.DURING_PHASE,
            1,
            None,
            "stratagem_requires_own_turn",
            id="draught-shooting",
        ),
        pytest.param(
            incursion.runtime_contribution,
            "Draught of Terror",
            BattlePhase.FIGHT,
            Trigger.DURING_PHASE,
            1,
            None,
            None,
            id="draught-fight",
        ),
        pytest.param(
            shadow.runtime_contribution,
            "CHANNELLED WRATH",
            BattlePhase.FIGHT,
            Trigger.DURING_PHASE,
            1,
            None,
            None,
            id="channelled-wrath",
        ),
        pytest.param(
            shadow.runtime_contribution,
            "ENCROACHING DARKNESS",
            BattlePhase.SHOOTING,
            Trigger.DURING_PHASE,
            1,
            None,
            "stratagem_requires_own_turn",
            id="encroaching-darkness",
        ),
        pytest.param(
            shadow.runtime_contribution,
            "DEATH DENIED",
            BattlePhase.COMMAND,
            Trigger.START_PHASE,
            1,
            None,
            "stratagem_requires_own_turn",
            id="death-denied",
        ),
        pytest.param(
            shadow.runtime_contribution,
            "BINDING SHADOW",
            BattlePhase.FIGHT,
            Trigger.END_PHASE,
            1,
            "stratagem_requires_opponent_turn",
            None,
            id="binding-shadow",
        ),
    ],
)
def test_detachment_stratagem_cost_and_window(
    contribute: Callable[[], RuntimeContentContribution],
    name: str,
    phase: BattlePhase,
    trigger: Trigger,
    cp: int,
    own_turn_reason: str | None,
    opponent_turn_reason: str | None,
) -> None:
    (definition,) = (
        record.definition
        for record in contribute().stratagem_records
        if record.definition.name == name and record.definition.timing.phase is phase
    )
    assert definition.command_point_cost == cp
    assert definition.timing.trigger_kind is trigger
    for active_player_id, expected in (
        ("owner", own_turn_reason),
        ("opponent", opponent_turn_reason),
    ):
        context = StratagemEligibilityContext(
            game_id="v995-detachment-stratagem",
            player_id="owner",
            battle_round=2,
            phase=phase,
            active_player_id=active_player_id,
            trigger_kind=trigger,
        )
        assert stratagem_turn_unavailable_reason(definition=definition, context=context) == expected


def _incursion_component_definitions() -> Section02Definitions:
    package = chaos_daemons_monster_mash_2026_11.catalog_package()
    catalog = package.army_catalog
    # The small component fixture uses the opposing Purge the Foe deployment side.
    # Only the owner's Stratagem is evaluated in this checkpoint.
    detachments = tuple(
        replace(
            detachment, force_disposition_ids=(*detachment.force_disposition_ids, "purge-the-foe")
        )
        if detachment.detachment_id == "daemonic-incursion"
        else detachment
        for detachment in catalog.detachments
    )
    return Section02Definitions(
        replace(package, army_catalog=replace(catalog, detachments=detachments)), 0
    )


@pytest.mark.parametrize("choice", ["accept", "decline", "invalid"])
def test_draught_of_terror_viewer_submission_and_replay(choice: str) -> None:
    definitions = _incursion_component_definitions()
    battle = scene(
        definitions,
        (selection(definitions, "000001125", "flamers"),),
        (selection(definitions, "000001125", "enemy"),),
        phase=BattlePhase.SHOOTING,
        seed="v995-draught-of-terror",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="v995-draught-of-terror:fixture-cp",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    anchor(battle)
    initial_offer = begin(battle.session)
    assert initial_offer.decision_type == "use_stratagem"
    viewer = ViewerContext.for_player("owner")
    checkpoint = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(checkpoint)
    assert session.to_persistence_payload() == checkpoint
    offer = session.view_for_context(viewer=viewer)["pending_decision"]
    assert offer is not None
    assert offer == battle.session.view_for_context(viewer=viewer)["pending_decision"]
    (use_option,) = (
        option["option_id"]
        for option in offer["options"]
        if option["option_id"].startswith(f"use-stratagem:{DRAUGHT_OF_TERROR_STRATAGEM_ID}:")
    )
    assert "own:flamers" in use_option
    assert "foe:enemy" not in use_option
    state = session.lifecycle.state
    assert state is not None
    if choice == "invalid":
        with pytest.raises(DecisionError, match="option"):
            session.submit_viewer_option(
                viewer=viewer,
                request_id=offer["request_id"],
                option_id=use_option.replace("own:flamers", "foe:enemy"),
                result_id="v995:invalid-target",
            )
        assert session.to_persistence_payload() == checkpoint
        assert state.command_point_total("owner") == 1
    session.submit_viewer_option(
        viewer=viewer,
        request_id=offer["request_id"],
        option_id=use_option if choice == "accept" else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id=f"v995:{choice}:draught",
    )
    uses = tuple(
        use
        for use in state.stratagem_use_records
        if use.stratagem_id == DRAUGHT_OF_TERROR_STRATAGEM_ID
    )
    if choice == "accept":
        (use,) = uses
        assert use.targeted_unit_instance_ids == ("own:flamers",)
        assert state.command_point_total("owner") == 0
    else:
        assert not uses
        assert state.command_point_total("owner") == 1
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id=f"v995-{choice}-draught")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


def _denizens_reserve_session() -> LocalGameSession:
    definitions = _incursion_component_definitions()
    scene_case = scene(
        definitions,
        (selection(definitions, "000001125", "flamers"),),
        (selection(definitions, "000001125", "enemy"),),
        phase=BattlePhase.MOVEMENT,
        seed="v995-denizens-of-the-warp",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    session = scene_case.session
    state = scene_case.state
    decisions = session.lifecycle.decision_controller
    battlefield = state.battlefield_state
    assert battlefield is not None
    reserve = ReserveState.declared_before_battle(
        player_id="owner",
        unit_instance_id="own:flamers",
        reserve_kind=ReserveKind.STRATEGIC_RESERVES,
        destruction_deadline_policy=reposition_destruction_policy(
            mission_setup=state.mission_setup, destruction_deadline_policy=None
        ),
    )
    record_current_battlefield_placements_for_fixture(state, decisions=decisions)
    state.record_reserve_state(reserve)
    decisions.event_log.append(
        "reserve_unit_declared",
        {
            "game_id": state.game_id,
            "player_id": reserve.player_id,
            "unit_instance_id": reserve.unit_instance_id,
            "reserve_state": reserve.to_payload(),
        },
    )
    transition = BattlefieldTransitionBatch(
        removals=tuple(
            ModelRemovalRecord(
                model_instance_id=model.model_instance_id,
                removal_kind=BattlefieldRemovalKind.INTO_RESERVES,
                source_phase="setup",
                source_step="declare_battle_formations",
                source_rule_id=reserve.source_rule_ids[0],
            )
            for model in scene_case.units[reserve.unit_instance_id].own_models
        )
    )
    decisions.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "declare_battle_formations",
            "battlefield_id": battlefield.battlefield_id,
            "removal_kind": BattlefieldRemovalKind.INTO_RESERVES.value,
            "removed_model_count": len(transition.removals),
            "transition_batch": transition.to_payload(),
        },
    )
    state.replace_battlefield_state(battlefield.without_unit_placement(reserve.unit_instance_id))
    state.battle_round = 2
    record_completed_command_occurrences_for_fixture(
        state, decisions=decisions, config=session.lifecycle.config
    )
    anchor(scene_case, physical=False)
    return session


def _assert_denizens_source_identity(state: GameState, effect: PersistingEffect) -> None:
    descriptor_id = DENIZENS_OF_THE_WARP_DESCRIPTOR_ID
    (record,) = (
        record
        for record in default_faction_rule_execution_registry().all_records()
        if record.coverage_descriptor_id == descriptor_id
    )
    source = GenericRuleAbilitySource(
        record=record, rule_ir=generic_rule_ir_by_coverage_descriptor_id(descriptor_id)
    )
    (unit_id,) = effect.target_unit_instance_ids

    def matching(candidate: GameState, *, native: bool) -> tuple[PersistingEffect, ...]:
        return generic_rule_ability_effects_for_unit(
            state=candidate,
            source=source,
            unit_instance_id=unit_id,
            ability=DENIZENS_OF_THE_WARP_DEEP_STRIKE_DISTANCE_ABILITY,
            native_stratagem_execution=native,
        )

    assert matching(state, native=True) == (effect,)
    assert matching(state, native=False) == ()
    payload = effect.effect_payload
    assert isinstance(payload, dict)
    invalid_fields: dict[str, JsonValue] = {
        "coverage_descriptor_id": "unrelated:coverage",
        "source_id": "unrelated:source",
        "rule_ir_hash": "0" * 64,
        "clause_id": "unrelated:clause",
        "effect_index": -1,
        "target_unit_instance_ids": ["foe:enemy"],
    }
    altered_state = copy(state)
    for field, invalid in invalid_fields.items():
        altered_state.persisting_effects = [
            replace(effect, effect_payload={**payload, field: invalid})
        ]
        assert matching(altered_state, native=True) == (), field


@pytest.mark.parametrize(
    "choice", ["accept", "accept-too-close", "decline", "decline-near", "invalid", "strategic"]
)
def test_denizens_requires_committed_deep_strike(choice: str) -> None:
    paid = choice in {"accept", "accept-too-close"}
    distance_rejected = choice in {"accept-too-close", "decline-near"}
    session = _denizens_reserve_session()
    state = session.lifecycle.state
    assert state is not None
    (reserve,) = state.reserve_states
    reserve_army = state.army_definition_for_player(reserve.player_id)
    assert reserve_army is not None
    reserve_unit = reserve_army.unit_by_id(reserve.unit_instance_id)
    state.gain_command_points(
        player_id=reserve.player_id,
        amount=1,
        source_id="v995-denizens:fixture-cp",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    start_cp = state.command_point_total(reserve.player_id)
    unit_request = begin(session)
    assert unit_request.decision_type == "select_movement_unit"
    movement_status = session.submit_option(
        request_id=unit_request.request_id,
        option_id=reserve.unit_instance_id,
        result_id="v995-denizens:unit",
    )
    action_request = movement_status.decision_request
    assert action_request is not None
    assert action_request.decision_type == "select_movement_action"
    assert {"ingress:deep_strike", "ingress:strategic_reserves"}.issubset(
        {option.option_id for option in action_request.options}
    )

    kind = (
        BattlefieldPlacementKind.STRATEGIC_RESERVES
        if choice == "strategic"
        else BattlefieldPlacementKind.DEEP_STRIKE
    )
    status = session.submit_option(
        request_id=action_request.request_id,
        option_id=f"ingress:{kind.value}",
        result_id="v995-denizens:committed-ingress",
    )
    after_commitment = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(after_commitment)
    assert session.to_persistence_payload() == after_commitment
    request = status.decision_request
    assert request is not None
    if choice != "strategic":
        assert request.decision_type == "use_stratagem"
        viewer = ViewerContext.for_player(reserve.player_id)
        offer = session.view_for_context(viewer=viewer)["pending_decision"]
        assert offer is not None
        (use_option,) = (
            option["option_id"]
            for option in offer["options"]
            if option["option_id"].startswith(f"use-stratagem:{DENIZENS_OF_THE_WARP_STRATAGEM_ID}:")
        )
        assert reserve.unit_instance_id in use_option
        if choice == "invalid":
            with pytest.raises(DecisionError, match="option"):
                session.submit_viewer_option(
                    viewer=viewer,
                    request_id=offer["request_id"],
                    option_id=use_option.replace(reserve.unit_instance_id, "wrong-unit"),
                    result_id="v995-denizens:wrong-unit",
                )
            assert session.to_persistence_payload() == after_commitment
        status = session.submit_viewer_option(
            viewer=viewer,
            request_id=offer["request_id"],
            option_id=use_option if paid else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id="v995-denizens:window",
        )
        request = status.decision_request
        assert request is not None

    assert request.decision_type == "submit_placement_proposal"
    placement = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert placement.placement_kinds == (kind,)
    assert placement.source_decision_request_id == action_request.request_id
    assert placement.source_decision_result_id == "v995-denizens:committed-ingress"
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total(reserve.player_id) == start_cp - int(paid)
    rule_ir = generic_rule_ir_by_coverage_descriptor_id(DENIZENS_OF_THE_WARP_DESCRIPTOR_ID)
    effects = tuple(
        effect for effect in state.persisting_effects if effect.source_rule_id == rule_ir.source_id
    )
    if paid:
        (effect,) = effects
        assert effect.target_unit_instance_ids == (reserve.unit_instance_id,)
        if choice == "accept":
            _assert_denizens_source_identity(state, effect)
            active_grant_checkpoint = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(active_grant_checkpoint)
            assert session.to_persistence_payload() == active_grant_checkpoint
            state = session.lifecycle.state
            assert state is not None
            assert effect in state.persisting_effects
    else:
        assert not effects

    near_enemy = paid or choice == "decline-near"
    origin_x = 35.0 if near_enemy else 10.0
    origin_y = {
        "accept": 17.75,
        "accept-too-close": 16.0,
        "decline-near": 17.75,
        "strategic": 2.0,
    }.get(choice, 30.0)
    models = sorted(reserve_unit.own_models, key=lambda model: model.model_instance_id)
    army_id = reserve.unit_instance_id.split(":", 1)[0]
    placed = UnitPlacement(
        army_id,
        reserve.player_id,
        reserve.unit_instance_id,
        tuple(
            ModelPlacement(
                army_id,
                reserve.player_id,
                reserve.unit_instance_id,
                model.model_instance_id,
                Pose.at(origin_x + 2.0 * index, origin_y),
            )
            for index, model in enumerate(models)
        ),
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        payload=validate_json_value(
            PlacementProposalPayload(
                proposal_request_id=request.request_id,
                proposal_kind=placement.proposal_kind,
                unit_instance_id=reserve.unit_instance_id,
                placement_kind=kind,
                attempted_placement=placed,
            ).to_payload()
        ),
        result_id="v995-denizens:placed",
    )
    arrival_state = state.reserve_state_for_unit(reserve.unit_instance_id)
    assert arrival_state is not None
    if distance_rejected:
        assert status.status_kind is LifecycleStatusKind.INVALID, status.to_payload()
        assert isinstance(status.payload, dict)
        violations = status.payload.get("violations")
        assert isinstance(violations, list)
        assert any(
            isinstance(violation, dict)
            and violation.get("violation_code") == "reserve_enemy_distance"
            for violation in violations
        )
        assert arrival_state.status is ReserveStatus.IN_RESERVES
    else:
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
        assert arrival_state.status is ReserveStatus.ARRIVED
    arrivals = sum(
        event.event_type == "reinforcement_unit_arrived"
        for event in session.lifecycle.decision_controller.event_log.records
    )
    assert arrivals == int(not distance_rejected)
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id=f"v995-denizens-{choice}")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("retained_loader", "current_loader", "roster", "points", "disposition", "changed_rows"),
    [
        pytest.param(
            chaos_daemons_cavalcade_2026_11.catalog_package,
            catalog_correction.cavalcade_catalog_package,
            "cavalcade-shadow-bloodthirster",
            2000,
            "purge-the-foe",
            3,
            id="cavalcade-and-shadow-legion",
        ),
        pytest.param(
            chaos_daemons_monster_mash_2026_11.catalog_package,
            catalog_correction.monster_mash_catalog_package,
            "monster-mash",
            1995,
            "take-and-hold",
            6,
            id="daemonic-incursion",
        ),
    ],
)
def test_native_v995_roster_metadata_correction(
    retained_loader: Callable[[], CanonicalCatalogPackage],
    current_loader: Callable[[], CanonicalCatalogPackage],
    roster: str,
    points: int,
    disposition: str,
    changed_rows: int,
) -> None:
    historical = retained_loader()
    historical_bytes = historical.to_json_bytes()
    historical_catalog = historical.army_catalog
    current_package = current_loader()
    current = current_package.army_catalog
    assert current_package.package_id != historical.package_id
    assert current_package.package_hash() != historical.package_hash()
    assert current_package.model_geometries == historical.model_geometries
    assert current.source_package_id == current_package.package_id.stable_identity()
    assert current.datasheets == historical_catalog.datasheets
    assert current.enhancements == historical_catalog.enhancements

    expected = {
        cavalcade.FROM_BEYOND_THE_VEIL_STRATAGEM_ID: (2, ("end_phase:movement",)),
        "000008437003": (1, ("during_phase:charge",)),
        "000008437004": (1, ("during_phase:fight | during_phase:shooting",)),
        DENIZENS_OF_THE_WARP_STRATAGEM_ID: (1, ("during_phase:movement",)),
        "000009979003": (1, ("during_phase:fight",)),
        "000009979005": (1, ("during_phase:shooting",)),
    }
    observed: dict[str, tuple[int, tuple[str, ...]]] = {}
    for before, after in zip(historical_catalog.stratagems, current.stratagems, strict=True):
        if before != after:
            assert before.stratagem_id == after.stratagem_id
            assert before.source_id == after.source_id
            observed[after.stratagem_id] = (after.command_point_cost, after.timing_tags)
    assert len(observed) == changed_rows
    assert observed == {
        row.stratagem_id: expected[row.stratagem_id]
        for row in historical_catalog.stratagems
        if row.stratagem_id in expected
    }
    assert retained_loader().to_json_bytes() == historical_bytes

    path = Path(__file__).resolve().parents[4] / "data" / "army_lists" / f"{roster}.json"
    request = army_muster_request_from_player_army_list(
        catalog=current,
        army_list=load_player_army_list(path),
        points_source_package=mfm_2026_10.source_package(),
        army_id=roster,
        player_id="owner",
    )
    army = muster_army(
        catalog=current,
        request=request,
        model_geometries=current_package.model_geometries,
    )
    assert army.roster_legality_report.is_legal
    assert army.force_disposition_id == disposition
    assert (
        sum(line.points for line in army.unit_points)
        + sum(line.points for line in army.enhancement_point_values)
        == points
    )
