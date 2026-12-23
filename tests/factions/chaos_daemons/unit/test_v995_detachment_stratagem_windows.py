"""Native Daemons detachment decisions and September v1.2 Stratagem metadata."""

from collections.abc import Callable
from copy import copy, deepcopy
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from tests.movement_submission_helpers import (
    straight_line_witness_for_unit,
    submit_action_and_movement_proposal,
)
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase10o_fall_back_helpers import (
    advance_to_movement_unit_selection,
    decision_request,
    fall_back_forward_pose,
    fall_back_state,
    fall_back_witness,
    move_first_enemy_model_into_side_engagement,
)
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.setup_completion_helpers import (
    place_attached_components_coherently_for_fixture,
    record_completed_command_occurrences_for_fixture,
    record_current_battlefield_placements_for_fixture,
)
from tests.support.cavalcade_detachment_fixtures import (
    BLOODCRUSHERS_UNIT_ID,
    CAVALCADE_RESERVE_UNIT_ID,
    CAVALCADE_UNIT_ID,
    ENEMY_UNIT_ID,
    ORDERED_FALL_BACK_OPTION_ID,
    advance_to_movement_unit_selection_with_reserve,
    bloodcrushers_cavalcade_config_with_traversal_ruins,
    bloodcrushers_deployment_pose,
    cavalcade_config,
    decline_stratagem_target_proposal_if_present,
    event_payload,
    grant_cp,
    place_warp_riders_ruins_traversal_positions,
    required_option_id_containing,
    runtime_content_bundle,
    soul_shattering_charge_fixture,
    strategic_reserve_placement,
    submit_placement_proposal,
    warp_riders_ruins_traversal_vector,
    warp_riders_traversal_ruin_from_state,
)
from tests.support.faction_batch01 import (
    Scene,
    anchor,
    events,
    locate,
    scene,
    selection,
    unit_placement,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section11_fixtures import begin
from tests.support.section12_fixtures import decline_moves
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.contracts import ParameterizedSubmission
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.ruleset_descriptor import FightTypeKind, MovementMode
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponKeyword
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldRemovalKind,
    BattlefieldScenario,
    BattlefieldTransitionBatch,
    ModelRemovalRecord,
    UnitPlacement,
)
from warhammer40k_core.engine.charge_effects import charge_after_advance_allowed_by_effects
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequestPayload
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.army_rule import (
    unit_within_shadow_of_chaos,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.cavalcade_of_chaos import (  # noqa: E501
    enhancements,
    rule,
    stratagems,
)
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
from warhammer40k_core.engine.fight_activation_abilities import (
    FIGHT_ACTIVATION_ABILITY_DECISION_TYPE,
)
from warhammer40k_core.engine.fight_order import (
    FIGHT_ACTIVATION_DECISION_TYPE,
    fight_activation_option_id,
)
from warhammer40k_core.engine.fight_resolution import (
    MELEE_DECLARATION_PROPOSAL_KIND,
    SUBMIT_MELEE_DECLARATION_DECISION_TYPE,
    MeleeDeclarationProposal,
    MeleeDeclarationProposalRequest,
    MeleeTargetAllocation,
    MeleeWeaponDeclaration,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.generic_rule_ability_effects import (
    generic_rule_ability_effects_for_unit,
)
from warhammer40k_core.engine.generic_rule_ability_registry import GenericRuleAbilitySource
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.movement_proposals import (
    MOVEMENT_PROPOSAL_DECISION_TYPE,
    PLACEMENT_PROPOSAL_DECISION_TYPE,
    MovementProposalPayload,
    MovementProposalRequest,
    PlacementProposalPayload,
    ProposalKind,
)
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlContext,
    ObjectiveControlTiming,
    resolve_objective_control,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.charge import (
    COMPLETE_CHARGE_PHASE_OPTION_ID,
    SELECT_CHARGING_UNIT_DECISION_TYPE,
    ChargePhaseHandler,
)
from warhammer40k_core.engine.phases.movement import (
    SELECT_DESPERATE_ESCAPE_MODEL_DECISION_TYPE,
    SELECT_MOVEMENT_ACTION_DECISION_TYPE,
    SELECT_MOVEMENT_UNIT_DECISION_TYPE,
    FallBackModeKind,
    MovementPhaseActionKind,
    resolve_normal_move,
)
from warhammer40k_core.engine.phases.shooting import (
    COMPLETE_SHOOTING_PHASE_OPTION_ID,
    SELECT_SHOOTING_UNIT_DECISION_TYPE,
    ShootingPhaseHandler,
)
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.reserve_arrival_requirements import reposition_destruction_policy
from warhammer40k_core.engine.reserves import ReserveKind, ReserveState, ReserveStatus
from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
from warhammer40k_core.engine.runtime_modifiers import (
    MovementBudgetModifierContext,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    STRATAGEM_DECISION_TYPE,
    STRATAGEM_TARGET_PROPOSAL_DECISION_TYPE,
    StratagemEligibilityContext,
    stratagem_decline_payload,
    stratagem_use_options_from_index,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    objective_marker_effect_selection,
    stratagem_turn_unavailable_reason,
)
from warhammer40k_core.engine.stratagems_model import StratagemTargetBinding, StratagemTargetKind
from warhammer40k_core.engine.stratagems_selection import _stratagem_unavailable_reason
from warhammer40k_core.engine.timing_windows import TimingTriggerKind as Trigger
from warhammer40k_core.engine.unit_objective_control import current_unit_objective_control
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_cavalcade_2026_11,
    chaos_daemons_monster_mash_2026_11,
    chaos_daemons_monster_mash_exalted_2026_11,
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_v995_catalog_correction_2026_12 as catalog_correction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_daemonic_incursion_ir_support_2026_27 import (  # noqa: E501
    CORRUPT_REALSPACE_STRATAGEM_ID,
    DENIZENS_OF_THE_WARP_DEEP_STRIKE_DISTANCE_ABILITY,
    DENIZENS_OF_THE_WARP_DESCRIPTOR_ID,
    DENIZENS_OF_THE_WARP_STRATAGEM_ID,
    DRAUGHT_OF_TERROR_STRATAGEM_ID,
    WARP_SURGE_STRATAGEM_ID,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_generic_ir_support_2026_27 import (  # noqa: E501
    generic_rule_ir_by_coverage_descriptor_id,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_shadow_legion_ir_support_2026_27 import (  # noqa: E501
    CHANNELLED_WRATH_STRATAGEM_ID,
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


def _component_definitions(
    package: CanonicalCatalogPackage, *, detachment_id: str
) -> Section02Definitions:
    catalog = package.army_catalog
    # Admit the small scene on both deployment sides while preserving the
    # source-backed targeting, timing, and effect clauses under test.
    detachments = tuple(
        replace(
            row,
            force_disposition_ids=tuple(
                dict.fromkeys((*row.force_disposition_ids, "take-and-hold", "purge-the-foe"))
            ),
        )
        if row.detachment_id == detachment_id
        else row
        for row in catalog.detachments
    )
    return Section02Definitions(
        replace(package, army_catalog=replace(catalog, detachments=detachments)), 0
    )


def _incursion_component_definitions(
    *, package: CanonicalCatalogPackage | None = None
) -> Section02Definitions:
    if package is None:
        package = chaos_daemons_monster_mash_2026_11.catalog_package()
    return _component_definitions(package, detachment_id="daemonic-incursion")


@pytest.mark.parametrize(
    ("stratagem_id", "phase"),
    [
        pytest.param(DRAUGHT_OF_TERROR_STRATAGEM_ID, BattlePhase.SHOOTING, id="draught-shooting"),
        pytest.param(DRAUGHT_OF_TERROR_STRATAGEM_ID, BattlePhase.FIGHT, id="draught-fight"),
        pytest.param(WARP_SURGE_STRATAGEM_ID, BattlePhase.CHARGE, id="warp-surge"),
        pytest.param(CHANNELLED_WRATH_STRATAGEM_ID, BattlePhase.FIGHT, id="channelled-wrath"),
    ],
)
@pytest.mark.parametrize("choice", ["accept", "decline", "invalid"])
def test_phase_stratagem_viewer_submission_and_replay(
    stratagem_id: str, phase: BattlePhase, choice: str
) -> None:
    if stratagem_id == CHANNELLED_WRATH_STRATAGEM_ID:
        detachment_id = "shadow-legion"
        definitions = _component_definitions(
            catalog_correction.cavalcade_catalog_package(), detachment_id=detachment_id
        )
        datasheet_id, target_key, enemy_y = "000001115", "bloodcrushers", 12.8
    else:
        detachment_id = "daemonic-incursion"
        definitions = _incursion_component_definitions()
        datasheet_id, target_key, enemy_y = "000001125", "flamers", 12.0
    seed = f"v995:{stratagem_id}:{phase.value}"
    target_unit_id = f"own:{target_key}"
    enemy_unit_id = "foe:enemy"
    battle = scene(
        definitions,
        (selection(definitions, datasheet_id, target_key),),
        (selection(definitions, datasheet_id, "enemy"),),
        phase=phase,
        seed=seed,
        detachment_id_by_faction={"chaos-daemons": detachment_id},
    )
    if stratagem_id == CHANNELLED_WRATH_STRATAGEM_ID:
        from tests.formation_setup_helpers import with_formations

        battle = with_formations(battle)
    if phase is BattlePhase.FIGHT:
        # The two three-model units start in Engagement Range without overlapping bases.
        locate(battle, enemy_unit_id, tuple(Pose.at(x, enemy_y) for x in (10.0, 12.5, 15.0)))
    elif phase is BattlePhase.CHARGE:
        # Leave an ordinary Charge decision pending so the timed grant is still active.
        locate(battle, enemy_unit_id, tuple(Pose.at(x, 10.0) for x in (22.0, 24.5, 27.0)))
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id=f"{seed}:fixture-cp",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    anchor(battle)
    if stratagem_id == CHANNELLED_WRATH_STRATAGEM_ID:
        from tests.order130_helpers import session_from_casualty_checkpoint

        battle.session = session_from_casualty_checkpoint(battle.session.lifecycle)
    initial_offer = (
        decline_moves(battle.session, limit=3)
        if phase is BattlePhase.FIGHT
        else begin(battle.session)
    )
    assert initial_offer.decision_type == "use_stratagem"
    assert initial_offer.actor_id == "owner"
    assert battle.state.current_battle_phase is phase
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
        if option["option_id"].startswith(f"use-stratagem:{stratagem_id}:")
    )
    assert target_unit_id in use_option
    assert enemy_unit_id not in use_option
    state = session.lifecycle.state
    assert state is not None
    if choice == "invalid":
        with pytest.raises(DecisionError, match="option"):
            session.submit_viewer_option(
                viewer=viewer,
                request_id=offer["request_id"],
                option_id=use_option.replace(target_unit_id, enemy_unit_id),
                result_id="v995:invalid-target",
            )
        assert session.to_persistence_payload() == checkpoint
        assert state.command_point_total("owner") == 1
    session.submit_viewer_option(
        viewer=viewer,
        request_id=offer["request_id"],
        option_id=use_option if choice == "accept" else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id=f"{seed}:{choice}",
    )
    uses = tuple(use for use in state.stratagem_use_records if use.stratagem_id == stratagem_id)
    if choice == "accept":
        (use,) = uses
        assert use.targeted_unit_instance_ids == (target_unit_id,)
        assert use.command_point_cost == 1
        assert use.command_point_transaction_id is not None
        assert state.command_point_total("owner") == 0
    else:
        assert not uses
        assert state.command_point_total("owner") == 1
    if stratagem_id == WARP_SURGE_STRATAGEM_ID:
        assert state.current_battle_phase is BattlePhase.CHARGE
        assert charge_after_advance_allowed_by_effects(
            state=state, unit_instance_id=target_unit_id
        ) is (choice == "accept")
    if stratagem_id == CHANNELLED_WRATH_STRATAGEM_ID:
        model = battle.units[target_unit_id].own_models[0]
        weapon = next(
            profile
            for gear in definitions.package.army_catalog.wargear
            if gear.wargear_id in model.wargear_ids
            for profile in gear.weapon_profiles
            if profile.range_profile.kind is RangeProfileKind.MELEE
        )
        assert WeaponKeyword.LANCE not in weapon.keywords
        modified = runtime_content_bundle(
            session.lifecycle
        ).runtime_modifier_registry.modified_weapon_profile(
            WeaponProfileModifierContext(
                state=state,
                source_phase=phase,
                attacking_unit_instance_id=target_unit_id,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id=enemy_unit_id,
                weapon_profile=weapon,
            )
        )
        assert (WeaponKeyword.LANCE in modified.keywords) is (choice == "accept")
        assert modified.armor_penetration.final == weapon.armor_penetration.final - int(
            choice == "accept"
        )
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id=f"{seed}:{choice}")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


def _denizens_scene(*, attached: bool) -> Scene:
    if attached:
        definitions = _incursion_component_definitions(
            package=chaos_daemons_monster_mash_exalted_2026_11.catalog_package()
        )
        roster_path = (
            Path(__file__).resolve().parents[4]
            / "data/source_audits/exalted_flamer_2026_11/monster-mash-exalted-flamer-roster-v1.json"
        )
        roster = load_player_army_list(roster_path)
        own = tuple(
            row.selection
            for row in roster.units
            if row.selection.unit_selection_id in {"exalted-flamer", "flamers"}
        )
        attachments = roster.attachment_declarations
        assert len(own) == 2
    else:
        definitions = _incursion_component_definitions()
        own = (selection(definitions, "000001125", "flamers"),)
        attachments = ()
    scene_case = scene(
        definitions,
        own,
        (selection(definitions, "000001125", "enemy"),),
        phase=BattlePhase.MOVEMENT,
        seed="v995-denizens-of-the-warp",
        attachments=attachments,
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    if attached:
        place_attached_components_coherently_for_fixture(scene_case.state)
    return scene_case


def _denizens_reserve_session(*, attached: bool) -> tuple[LocalGameSession, tuple[str, ...]]:
    scene_case = _denizens_scene(attached=attached)
    session = scene_case.session
    state = scene_case.state
    if attached:
        (formation,) = state.starting_attached_unit_records
        assert formation.bodyguard_unit_instance_id == "own:flamers"
        assert formation.leader_unit_instance_ids == ("own:exalted-flamer",)
        reserve_unit_id = formation.attached_unit_instance_id
        component_ids = formation.component_unit_instance_ids
    else:
        reserve_unit_id = "own:flamers"
        component_ids = (reserve_unit_id,)
    decisions = session.lifecycle.decision_controller
    battlefield = state.battlefield_state
    assert battlefield is not None
    reserve = ReserveState.declared_before_battle(
        player_id="owner",
        unit_instance_id=reserve_unit_id,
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
            for component_id in component_ids
            for model in scene_case.units[component_id].own_models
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
    for component_id in component_ids:
        battlefield = battlefield.without_unit_placement(component_id)
    state.replace_battlefield_state(battlefield)
    state.battle_round = 2
    record_completed_command_occurrences_for_fixture(
        state, decisions=decisions, config=session.lifecycle.config
    )
    anchor(scene_case, physical=False)
    return session, component_ids


def test_attached_flamers_normal_movement_selection_restores() -> None:
    scene_case = _denizens_scene(attached=True)
    anchor(scene_case)
    (formation,) = scene_case.state.starting_attached_unit_records
    unit_request = begin(scene_case.session)
    assert unit_request.decision_type == "select_movement_unit"
    status = scene_case.session.submit_option(
        request_id=unit_request.request_id,
        option_id=formation.attached_unit_instance_id,
        result_id="v995-attached-normal:unit",
    )
    action_request = status.decision_request
    assert action_request is not None
    assert action_request.decision_type == "select_movement_action"
    status = scene_case.session.submit_option(
        request_id=action_request.request_id,
        option_id="normal_move",
        result_id="v995-attached-normal:action",
    )
    proposal = status.decision_request
    assert proposal is not None
    assert proposal.decision_type == "submit_movement_proposal"
    context = MovementProposalRequest.from_decision_request_payload(proposal.payload)
    assert context.unit_instance_id == formation.attached_unit_instance_id
    checkpoint = scene_case.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint


def _assert_corrupt_attached_reserve_restore_rejected(
    session: LocalGameSession, component_ids: tuple[str, ...]
) -> None:
    for invalid_id in ("foe:enemy", *component_ids):
        payload = session.lifecycle.to_payload()
        movement = payload["state"]["movement_phase_state"]
        assert movement is not None
        selection_payload = movement["active_selection"]
        assert selection_payload is not None
        assert movement["pending_action"] is None
        assert movement["selected_unit_ids"] == [selection_payload["unit_instance_id"]]
        selection_payload["unit_instance_id"] = invalid_id
        movement["selected_unit_ids"] = [invalid_id]
        with pytest.raises(GameLifecycleError, match="selected unit is not active player's unit"):
            GameLifecycle.from_payload(payload)

    payload = session.lifecycle.to_payload()
    (reserve,) = payload["state"]["reserve_states"]
    reserve["unit_instance_id"] = component_ids[0]
    with pytest.raises(GameLifecycleError, match="canonical"):
        GameLifecycle.from_payload(payload)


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
    ("choice", "attached"),
    [
        pytest.param("accept", False, id="accept"),
        pytest.param("accept-too-close", False, id="accept-too-close"),
        pytest.param("decline", False, id="decline"),
        pytest.param("decline-near", False, id="decline-near"),
        pytest.param("invalid", False, id="invalid"),
        pytest.param("strategic", False, id="strategic"),
        pytest.param("accept", True, id="exalted-flamer-accept"),
        pytest.param("decline-near", True, id="exalted-flamer-decline-near"),
        pytest.param("strategic", True, id="exalted-flamer-strategic"),
    ],
)
def test_denizens_requires_committed_deep_strike(choice: str, *, attached: bool) -> None:
    paid = choice in {"accept", "accept-too-close"}
    distance_rejected = choice in {"accept-too-close", "decline-near"}
    session, component_ids = _denizens_reserve_session(attached=attached)
    state = session.lifecycle.state
    assert state is not None
    (reserve,) = state.reserve_states
    reserve_army = state.army_definition_for_player(reserve.player_id)
    assert reserve_army is not None
    state.gain_command_points(
        player_id=reserve.player_id,
        amount=1,
        source_id="v995-denizens:fixture-cp",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    start_ledger = state.command_point_ledger_for_player(reserve.player_id)
    start_cp = start_ledger.command_points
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
    request = status.decision_request
    assert request is not None
    if choice != "strategic":
        assert request.decision_type == "use_stratagem"
    else:
        assert request.decision_type == "submit_placement_proposal"
    after_commitment = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(after_commitment)
    assert session.to_persistence_payload() == after_commitment
    if attached and choice == "accept":
        _assert_corrupt_attached_reserve_restore_rejected(session, component_ids)
    if choice != "strategic":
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
    component_placements: list[UnitPlacement] = []
    for component_id in component_ids:
        unit = reserve_army.unit_by_id(component_id)
        poses = tuple(
            Pose.at(origin_x + 2.0 * index, origin_y) for index in range(len(unit.own_models))
        )
        component_placements.append(
            unit_placement(reserve_army.army_id, reserve.player_id, unit, poses)
        )
        # Leave room for the Exalted Flamer's 75 mm oval before the bodyguards.
        origin_x += 2.35 if component_id == "own:exalted-flamer" else 2.0 * len(poses)
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        payload=validate_json_value(
            PlacementProposalPayload(
                proposal_request_id=request.request_id,
                proposal_kind=placement.proposal_kind,
                unit_instance_id=reserve.unit_instance_id,
                placement_kind=kind,
                attempted_placement=component_placements[0] if not attached else None,
                attempted_rules_unit_placement=(
                    RulesUnitPlacement(reserve.unit_instance_id, tuple(component_placements))
                    if attached
                    else None
                ),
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
        battlefield = state.battlefield_state
        assert battlefield is not None
        for placed in component_placements:
            assert battlefield.unit_placement_by_id(placed.unit_instance_id) == placed

    uses = tuple(
        use
        for use in state.stratagem_use_records
        if use.stratagem_id == DENIZENS_OF_THE_WARP_STRATAGEM_ID
    )
    assert len(uses) == int(paid)
    ledger = state.command_point_ledger_for_player(reserve.player_id)
    assert ledger.command_points == start_cp - int(paid)
    spends = ledger.transactions[len(start_ledger.transactions) :]
    assert tuple(transaction.amount for transaction in spends) == ((-1,) if paid else ())
    if paid:
        (use,) = uses
        (spend,) = spends
        assert use.target_binding.target_unit_instance_id == reserve.unit_instance_id
        assert use.command_point_transaction_id == spend.transaction_id
    arrivals = sum(
        event.event_type == "reinforcement_unit_arrived"
        for event in session.lifecycle.decision_controller.event_log.records
    )
    assert arrivals == int(not distance_rejected)
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id=f"v995-denizens-{choice}-{attached}")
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
    shadow_selected = "shadow-legion" in request.detachment_selection.detachment_ids
    for unit in army.units:
        assert ("shadow legion" in {keyword.casefold() for keyword in unit.keywords}) is (
            shadow_selected
        )
    if shadow_selected:
        (belakor,) = (unit for unit in army.units if unit.datasheet_id == "000001148")
        assert "undivided" in {keyword.casefold() for keyword in belakor.keywords}


def _cavalcade_unholy_avalanche_grants_fall_back_shoot_and_charge_permissions() -> None:
    config = cavalcade_config()
    lifecycle, movement_status = advance_to_movement_unit_selection(config)
    move_first_enemy_model_into_side_engagement(lifecycle)
    state = fall_back_state(lifecycle)
    bundle = runtime_content_bundle(lifecycle)
    summary = bundle.to_summary_payload()

    assert rule.FALL_BACK_HOOK_ID in summary["fall_back_hook_ids"]
    assert rule.SOURCE_RULE_ID in summary["selected_execution_record_ids"]
    assert any(
        path.endswith(".chaos_daemons.detachments.cavalcade_of_chaos.manifest")
        for path in summary["selected_module_paths"]
    )

    selection_request = decision_request(movement_status)
    action_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-cavalcade-select-mounted",
            request=selection_request,
            selected_option_id=CAVALCADE_UNIT_ID,
        )
    )
    action_status = _decline_stratagem_window_if_present(
        lifecycle,
        action_status,
        result_id="phase17g-cavalcade-decline-warp-riders",
    )
    action_request = decision_request(action_status)
    assert action_request.decision_type == SELECT_MOVEMENT_ACTION_DECISION_TYPE
    assert ORDERED_FALL_BACK_OPTION_ID in {option.option_id for option in action_request.options}
    if state.battlefield_state is None:
        raise AssertionError("test state requires battlefield_state")
    unit_placement = state.battlefield_state.unit_placement_by_id(CAVALCADE_UNIT_ID)

    fall_back_status = submit_action_and_movement_proposal(
        lifecycle,
        request=action_request,
        option_id=ORDERED_FALL_BACK_OPTION_ID,
        action_result_id="phase17g-cavalcade-fall-back-action",
        proposal_result_id="phase17g-cavalcade-fall-back-proposal",
        unit_instance_id=CAVALCADE_UNIT_ID,
        movement_phase_action=MovementPhaseActionKind.FALL_BACK,
        movement_mode=MovementMode.FALL_BACK,
        fall_back_mode=FallBackModeKind.ORDERED_RETREAT,
        witness=fall_back_witness(
            unit_placement,
            first_model_end_pose=fall_back_forward_pose(unit_placement),
        ),
    )

    assert fall_back_status.status_kind in {
        LifecycleStatusKind.ADVANCED,
        LifecycleStatusKind.WAITING_FOR_DECISION,
    }
    fell_back_state = state.fell_back_unit_state_for_unit(
        player_id="player-a",
        battle_round=1,
        unit_instance_id=CAVALCADE_UNIT_ID,
    )
    assert fell_back_state is not None
    assert fell_back_state.can_shoot
    assert fell_back_state.can_declare_charge
    grant_event = event_payload(lifecycle, "fall_back_eligibility_hooks_resolved")
    grants = cast(list[JsonValue], grant_event["grants"])
    grant = cast(dict[str, JsonValue], grants[0])
    replay_payload = cast(dict[str, JsonValue], grant["replay_payload"])
    assert grant["hook_id"] == rule.FALL_BACK_HOOK_ID
    assert grant["source_id"] == rule.RULE_IR_SOURCE_ID
    assert grant["can_shoot"] is True
    assert grant["can_declare_charge"] is True
    assert replay_payload["effect_kind"] == "generic_rule_fall_back_eligibility"
    assert replay_payload["unit_instance_id"] == CAVALCADE_UNIT_ID

    shooting_state = _state_at_phase(state, BattlePhase.SHOOTING)
    shooting_status = ShootingPhaseHandler(
        ruleset_descriptor=config.ruleset_descriptor,
        army_catalog=config.army_catalog,
    ).begin_phase(state=shooting_state, decisions=DecisionController())
    shooting_request = decision_request(shooting_status)
    assert shooting_request.decision_type == SELECT_SHOOTING_UNIT_DECISION_TYPE
    assert {option.option_id for option in shooting_request.options} >= {
        CAVALCADE_UNIT_ID,
        COMPLETE_SHOOTING_PHASE_OPTION_ID,
    }

    charge_state = _state_at_phase(state, BattlePhase.CHARGE)
    charge_status = ChargePhaseHandler(
        ruleset_descriptor=config.ruleset_descriptor,
    ).begin_phase(state=charge_state, decisions=DecisionController())
    charge_request = decision_request(charge_status)
    assert charge_request.decision_type == SELECT_CHARGING_UNIT_DECISION_TYPE
    assert {option.option_id for option in charge_request.options} >= {
        CAVALCADE_UNIT_ID,
        COMPLETE_CHARGE_PHASE_OPTION_ID,
    }


def _cavalcade_warp_riders_moves_bloodcrushers_through_exact_event_ruin() -> None:
    config = bloodcrushers_cavalcade_config_with_traversal_ruins()
    lifecycle, movement_status = advance_to_movement_unit_selection_with_reserve(
        config,
        pose_factory=bloodcrushers_deployment_pose,
    )
    state = fall_back_state(lifecycle)
    place_warp_riders_ruins_traversal_positions(state)
    traversal_dx, traversal_dy = warp_riders_ruins_traversal_vector(state)
    traversal_ruin = warp_riders_traversal_ruin_from_state(state)
    army = state.army_definition_for_player("player-a")
    if army is None or state.battlefield_state is None:
        raise AssertionError("Bloodcrushers traversal test requires a placed player-a army")
    bloodcrushers = army.unit_by_id(BLOODCRUSHERS_UNIT_ID)
    assert bloodcrushers.datasheet_id == "000001115"
    assert bloodcrushers.name == "Bloodcrushers"
    assert rule.MOUNTED in bloodcrushers.keywords
    assert rule.LEGIONES_DAEMONICA in bloodcrushers.faction_keywords
    blocked_without_mobile = resolve_normal_move(
        scenario=BattlefieldScenario(
            armies=tuple(state.army_definitions),
            battlefield_state=state.battlefield_state,
        ),
        ruleset_descriptor=config.ruleset_descriptor,
        unit_placement=state.battlefield_state.unit_placement_by_id(BLOODCRUSHERS_UNIT_ID),
        path_witness=straight_line_witness_for_unit(
            lifecycle,
            unit_instance_id=BLOODCRUSHERS_UNIT_ID,
            dx=traversal_dx,
            dy=traversal_dy,
        ),
    )
    assert not blocked_without_mobile.is_valid
    assert blocked_without_mobile.coherency_result.is_coherent
    assert all(result.is_valid for result in blocked_without_mobile.path_validation_results)
    blocked_terrain_violations = tuple(
        violation
        for result in blocked_without_mobile.terrain_path_legality_results
        for violation in result.violations
    )
    assert any(
        violation.violation_code == "terrain_feature_transit_forbidden"
        and violation.terrain_id is not None
        and violation.terrain_id.startswith(f"{traversal_ruin.feature_id}:")
        for violation in blocked_terrain_violations
    ), tuple(
        (violation.violation_code, violation.terrain_id) for violation in blocked_terrain_violations
    )
    grant_cp(state, player_id="player-a", amount=1)
    bundle = runtime_content_bundle(lifecycle)
    summary = bundle.to_summary_payload()
    contribution = stratagems.runtime_contribution()
    warp_riders_record = next(
        record
        for record in contribution.stratagem_records
        if record.record_id == stratagems.WARP_RIDERS_RECORD_ID
    )

    assert contribution.stratagem_handler_bindings == ()
    assert warp_riders_record.definition.handler_id == GENERIC_RULE_IR_STRATAGEM_HANDLER_ID
    assert stratagems.WARP_RIDERS_SOURCE_RULE_ID in summary["selected_execution_record_ids"]
    assert (
        stratagems.WARP_RIDERS_RECORD_ID
        in summary["stratagem_index_record_ids_by_player_id"]["player-a"]
    )
    assert (
        stratagems.WARP_RIDERS_RECORD_ID
        not in summary["stratagem_index_record_ids_by_player_id"]["player-b"]
    )

    selection_request = decision_request(movement_status)
    stratagem_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-warp-riders-select-mounted",
            request=selection_request,
            selected_option_id=BLOODCRUSHERS_UNIT_ID,
        )
    )
    stratagem_request = decision_request(stratagem_status)
    assert stratagem_request.decision_type == STRATAGEM_DECISION_TYPE
    warp_option = required_option_id_containing(
        stratagem_request,
        stratagems.WARP_RIDERS_STRATAGEM_ID,
    )
    command_points_before_use = state.command_point_total("player-a")

    action_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-warp-riders-use",
            request=stratagem_request,
            selected_option_id=warp_option,
        )
    )
    action_request = decision_request(action_status)
    assert action_request.decision_type == SELECT_MOVEMENT_ACTION_DECISION_TYPE
    assert state.command_point_total("player-a") == command_points_before_use - 1

    persisting_effect = _required_generic_rule_effect_for_unit(
        state,
        unit_instance_id=BLOODCRUSHERS_UNIT_ID,
        source_rule_id=stratagems.WARP_RIDERS_RULE_IR_SOURCE_ID,
    )
    effect_payload = cast(dict[str, JsonValue], persisting_effect.effect_payload)
    rule_effect = cast(dict[str, JsonValue], effect_payload["effect"])
    assert effect_payload["effect_kind"] == "generic_rule_execution"
    assert rule_effect["kind"] == "grant_ability"
    assert _rule_effect_parameters(rule_effect)["ability"] == stratagems.MOBILE
    assert persisting_effect.target_unit_instance_ids == (BLOODCRUSHERS_UNIT_ID,)

    move_status = submit_action_and_movement_proposal(
        lifecycle,
        request=action_request,
        option_id=MovementPhaseActionKind.NORMAL_MOVE.value,
        action_result_id="phase17g-warp-riders-normal-move-action",
        proposal_result_id="phase17g-warp-riders-normal-move-proposal",
        unit_instance_id=BLOODCRUSHERS_UNIT_ID,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE,
        movement_mode=MovementMode.NORMAL,
        witness=straight_line_witness_for_unit(
            lifecycle,
            unit_instance_id=BLOODCRUSHERS_UNIT_ID,
            dx=traversal_dx,
            dy=traversal_dy,
        ),
    )

    assert move_status.status_kind in {
        LifecycleStatusKind.ADVANCED,
        LifecycleStatusKind.WAITING_FOR_DECISION,
    }
    movement_event = event_payload(lifecycle, "movement_activation_completed")
    model_movements = cast(list[JsonValue], movement_event["model_movements"])
    first_model_movement = cast(dict[str, JsonValue], model_movements[0])
    assert "MOBILE" in cast(list[str], first_model_movement["movement_keywords"])
    assert first_model_movement["temporary_movement_keywords"] == ["MOBILE"]


def _cavalcade_from_beyond_the_veil_arrives_from_strategic_reserves_round_one() -> None:
    config = cavalcade_config(include_reserve_unit=True)
    lifecycle, movement_status = advance_to_movement_unit_selection_with_reserve(config)
    state = fall_back_state(lifecycle)
    reserve_state = state.reserve_state_for_unit(CAVALCADE_RESERVE_UNIT_ID)
    assert reserve_state is not None
    assert reserve_state.status is ReserveStatus.IN_RESERVES
    assert reserve_state.reserve_kind is ReserveKind.STRATEGIC_RESERVES
    grant_cp(state, player_id="player-a", amount=2)
    command_points_before_use = state.command_point_total("player-a")
    summary = runtime_content_bundle(lifecycle).to_summary_payload()

    assert (
        stratagems.FROM_BEYOND_THE_VEIL_RECORD_ID
        in summary["stratagem_index_record_ids_by_player_id"]["player-a"]
    )
    assert (
        stratagems.FROM_BEYOND_THE_VEIL_RECORD_ID
        not in summary["stratagem_index_record_ids_by_player_id"]["player-b"]
    )

    selection_request = decision_request(movement_status)
    action_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-from-veil-select-board-unit",
            request=selection_request,
            selected_option_id=CAVALCADE_UNIT_ID,
        )
    )
    action_status = _decline_stratagem_window_if_present(
        lifecycle,
        action_status,
        result_id="phase17g-from-veil-decline-warp-riders",
    )
    action_request = decision_request(action_status)
    movement_status = submit_action_and_movement_proposal(
        lifecycle,
        request=action_request,
        option_id=MovementPhaseActionKind.NORMAL_MOVE.value,
        action_result_id="phase17g-from-veil-normal-move-action",
        proposal_result_id="phase17g-from-veil-normal-move-proposal",
        unit_instance_id=CAVALCADE_UNIT_ID,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE,
        movement_mode=MovementMode.NORMAL,
        witness=straight_line_witness_for_unit(
            lifecycle,
            unit_instance_id=CAVALCADE_UNIT_ID,
            dx=1.0,
        ),
    )
    reserve_selection_request = decision_request(movement_status)
    assert reserve_selection_request.decision_type == SELECT_MOVEMENT_UNIT_DECISION_TYPE
    movement_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-from-veil-select-reserve-unit",
            request=reserve_selection_request,
            selected_option_id=reserve_state.unit_instance_id,
        )
    )
    movement_status = _decline_stratagem_window_if_present(
        lifecycle,
        movement_status,
        result_id="phase17g-from-veil-decline-reserve-warp-riders",
    )
    reserve_action_request = decision_request(movement_status)
    assert reserve_action_request.decision_type == SELECT_MOVEMENT_ACTION_DECISION_TYPE
    assert {option.option_id for option in reserve_action_request.options} == {
        MovementPhaseActionKind.INGRESS.value,
        MovementPhaseActionKind.REMAIN_STATIONARY.value,
    }
    movement_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-from-veil-complete-reserve-activation",
            request=reserve_action_request,
            selected_option_id=MovementPhaseActionKind.REMAIN_STATIONARY.value,
        )
    )
    movement_status = decline_stratagem_target_proposal_if_present(
        lifecycle,
        movement_status,
        result_id="phase17g-from-veil-decline-fire-overwatch",
    )
    stratagem_request = decision_request(movement_status)
    assert stratagem_request.decision_type == STRATAGEM_DECISION_TYPE
    from_beyond_option = required_option_id_containing(
        stratagem_request,
        stratagems.FROM_BEYOND_THE_VEIL_STRATAGEM_ID,
    )

    placement_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-from-veil-use",
            request=stratagem_request,
            selected_option_id=from_beyond_option,
        )
    )
    placement_request = decision_request(placement_status)
    proposal_request = MovementProposalRequest.from_decision_request_payload(
        placement_request.payload
    )
    assert placement_request.decision_type == PLACEMENT_PROPOSAL_DECISION_TYPE
    assert proposal_request.proposal_kind is ProposalKind.STRATEGIC_RESERVES
    assert proposal_request.placement_kinds == (BattlefieldPlacementKind.STRATEGIC_RESERVES,)
    assert proposal_request.context is not None
    assert proposal_request.context["stratagem_handler_id"] == GENERIC_RULE_IR_STRATAGEM_HANDLER_ID
    assert "generic_rule_execution_result" in proposal_request.context
    assert "generic_rule_effect" in proposal_request.context
    assert proposal_request.context["from_start_of_battle"] is True
    assert (
        fall_back_state(lifecycle).command_point_total("player-a") == command_points_before_use - 2
    )

    final_status = submit_placement_proposal(
        lifecycle,
        request=placement_request,
        result_id="phase17g-from-veil-placement",
        unit_instance_id=reserve_state.unit_instance_id,
        placement_kind=BattlefieldPlacementKind.STRATEGIC_RESERVES,
        attempted_placement=strategic_reserve_placement(
            state,
            unit_instance_id=reserve_state.unit_instance_id,
        ),
    )

    assert final_status.status_kind is not LifecycleStatusKind.INVALID
    arrived_state = fall_back_state(lifecycle).reserve_state_for_unit(
        reserve_state.unit_instance_id
    )
    assert arrived_state is not None
    assert arrived_state.status is ReserveStatus.ARRIVED
    movement_phase_state = fall_back_state(lifecycle).movement_phase_state
    assert movement_phase_state is not None
    assert reserve_state.unit_instance_id in movement_phase_state.moved_unit_ids
    resolved_event = event_payload(lifecycle, "rapid_ingress_resolved")
    stratagem_use = cast(dict[str, JsonValue], resolved_event["stratagem_use"])
    assert stratagem_use["stratagem_id"] == stratagems.FROM_BEYOND_THE_VEIL_STRATAGEM_ID
    assert stratagem_use["handler_id"] == GENERIC_RULE_IR_STRATAGEM_HANDLER_ID

    payload = lifecycle.to_payload()
    restored = GameLifecycle.from_payload(deepcopy(payload))
    assert restored.to_payload() == payload

    forged_payload: GameLifecyclePayload = deepcopy(payload)
    _rewrite_carried_ingress_effect_as_non_placement(forged_payload)
    with pytest.raises(GameLifecycleError, match="Primary reserve RuleIR effect descriptor drift"):
        GameLifecycle.from_payload(forged_payload)


def _cavalcade_apocalyptic_steeds_applies_movement_upgrade_through_lifecycle() -> None:
    config = cavalcade_config(apocalyptic_steeds=True)
    lifecycle, movement_status = advance_to_movement_unit_selection(config)
    state = fall_back_state(lifecycle)
    bundle = runtime_content_bundle(lifecycle)
    summary = bundle.to_summary_payload()
    army = state.army_definitions[0]
    unit = army.unit_by_id(CAVALCADE_UNIT_ID)
    first_model_id = unit.own_models[0].model_instance_id

    assert (
        enhancements.APOCALYPTIC_STEEDS_SOURCE_RULE_ID in summary["enhancement_effect_binding_ids"]
    )
    assert (
        enhancements.APOCALYPTIC_STEEDS_SOURCE_RULE_ID in summary["selected_execution_record_ids"]
    )
    persisting_effect = _required_generic_rule_effect_for_unit(
        state,
        unit_instance_id=CAVALCADE_UNIT_ID,
        source_rule_id=enhancements.APOCALYPTIC_STEEDS_RULE_IR_SOURCE_ID,
    )
    generic_payload = cast(dict[str, JsonValue], persisting_effect.effect_payload)
    rule_effect = cast(dict[str, JsonValue], generic_payload["effect"])
    assert generic_payload["execution_id"] == enhancements.APOCALYPTIC_STEEDS_SOURCE_RULE_ID
    assert rule_effect["kind"] == "modify_characteristic"
    assert _rule_effect_parameters(rule_effect) == {"characteristic": "movement", "delta": 1}
    assert (
        bundle.runtime_modifier_registry.modified_movement_inches(
            MovementBudgetModifierContext(
                state=state,
                unit_instance_id=CAVALCADE_UNIT_ID,
                model_instance_id=first_model_id,
                movement=CharacteristicValue(Characteristic.MOVEMENT, int(6.0), int(6.0), int(6.0)),
            )
        )
        == 7.0
    )

    effect_event = event_payload(lifecycle, "enhancement_effects_applied")
    effect_payloads = cast(list[JsonValue], effect_event["effects"])
    effect_payload = cast(dict[str, JsonValue], effect_payloads[0])
    replay_payload = cast(dict[str, JsonValue], effect_payload["replay_payload"])
    persisting_payload = cast(dict[str, JsonValue], effect_payload["persisting_effect"])
    assert effect_payload["effect_id"] == enhancements.APOCALYPTIC_STEEDS_SOURCE_RULE_ID
    assert effect_payload["source_id"] == enhancements.APOCALYPTIC_STEEDS_RULE_IR_SOURCE_ID
    assert effect_payload["enhancement_id"] == enhancements.ENHANCEMENT_ID
    assert persisting_payload["source_rule_id"] == enhancements.APOCALYPTIC_STEEDS_RULE_IR_SOURCE_ID
    assert replay_payload["execution_id"] == enhancements.APOCALYPTIC_STEEDS_SOURCE_RULE_ID

    selection_request = decision_request(movement_status)
    action_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-cavalcade-select-apocalyptic-steeds",
            request=selection_request,
            selected_option_id=CAVALCADE_UNIT_ID,
        )
    )
    action_status = _decline_stratagem_window_if_present(
        lifecycle,
        action_status,
        result_id="phase17g-cavalcade-apocalyptic-decline-warp-riders",
    )
    action_request = decision_request(action_status)
    assert action_request.decision_type == SELECT_MOVEMENT_ACTION_DECISION_TYPE
    move_status = submit_action_and_movement_proposal(
        lifecycle,
        request=action_request,
        option_id=MovementPhaseActionKind.NORMAL_MOVE.value,
        action_result_id="phase17g-cavalcade-normal-move-action",
        proposal_result_id="phase17g-cavalcade-normal-move-proposal",
        unit_instance_id=CAVALCADE_UNIT_ID,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE,
        movement_mode=MovementMode.NORMAL,
        witness=straight_line_witness_for_unit(
            lifecycle,
            unit_instance_id=CAVALCADE_UNIT_ID,
            dx=7.0,
        ),
    )

    assert move_status.status_kind in {
        LifecycleStatusKind.ADVANCED,
        LifecycleStatusKind.WAITING_FOR_DECISION,
    }


def _cavalcade_soul_shattering_charge_extends_melee_targeting_through_lifecycle() -> None:
    lifecycle, engaged_model_id, extended_model_id = soul_shattering_charge_fixture()
    state = fall_back_state(lifecycle)
    bundle = runtime_content_bundle(lifecycle)
    summary = bundle.to_summary_payload()

    assert (
        enhancements.SOUL_SHATTERING_CHARGE_HOOK_ID in summary["fight_activation_ability_hook_ids"]
    )
    assert (
        enhancements.SOUL_SHATTERING_CHARGE_SOURCE_RULE_ID
        in summary["selected_execution_record_ids"]
    )

    activation_request = decision_request(
        _drain_fight_movement_requests(
            lifecycle,
            lifecycle.advance_until_decision_or_terminal(),
        )
    )
    assert activation_request.decision_type == FIGHT_ACTIVATION_DECISION_TYPE
    ability_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-soul-shattering-activation",
            request=activation_request,
            selected_option_id=fight_activation_option_id(
                unit_instance_id=CAVALCADE_UNIT_ID,
                fight_type=FightTypeKind.NORMAL,
            ),
        )
    )
    ability_request = decision_request(ability_status)
    assert ability_request.decision_type == FIGHT_ACTIVATION_ABILITY_DECISION_TYPE
    ability_option_id = f"use:{enhancements.SOUL_SHATTERING_CHARGE_ABILITY_ID}"
    assert ability_option_id in {option.option_id for option in ability_request.options}

    melee_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-soul-shattering-use",
            request=ability_request,
            selected_option_id=ability_option_id,
        )
    )
    melee_request = decision_request(melee_status)
    assert melee_request.decision_type == SUBMIT_MELEE_DECLARATION_DECISION_TYPE
    proposal_request = MeleeDeclarationProposalRequest.from_decision_request(melee_request)
    engaged_weapon = _required_melee_weapon_for_model(
        proposal_request,
        model_instance_id=engaged_model_id,
    )
    extended_weapon = _required_melee_weapon_for_model(
        proposal_request,
        model_instance_id=extended_model_id,
    )

    assert ENEMY_UNIT_ID in _engaged_target_ids(engaged_weapon)
    assert ENEMY_UNIT_ID in _engaged_target_ids(extended_weapon)

    accepted_status = lifecycle.submit_decision(
        ParameterizedSubmission(
            request_id=melee_request.request_id,
            result_id="phase17g-soul-shattering-melee",
            payload=_melee_proposal_payload(
                proposal_request=proposal_request,
                declarations=(
                    _melee_declaration_for_weapon(engaged_weapon),
                    _melee_declaration_for_weapon(extended_weapon),
                ),
            ),
        ).to_result(melee_request)
    )

    assert accepted_status.status_kind in {
        LifecycleStatusKind.ADVANCED,
        LifecycleStatusKind.WAITING_FOR_DECISION,
    }
    used_event = event_payload(lifecycle, "fight_activation_ability_used")
    ability_use = cast(dict[str, JsonValue], used_event["ability_use"])
    persisting_effect = cast(dict[str, JsonValue], used_event["persisting_effect"])
    effect_payload = cast(dict[str, JsonValue], persisting_effect["effect_payload"])
    assert ability_use["hook_id"] == enhancements.SOUL_SHATTERING_CHARGE_HOOK_ID
    assert ability_use["source_id"] == enhancements.SOUL_SHATTERING_CHARGE_RULE_IR_SOURCE_ID
    assert ability_use["enhancement_id"] == enhancements.SOUL_SHATTERING_CHARGE_ENHANCEMENT_ID
    assert effect_payload["effect_kind"] == "fight_activation_melee_targeting_distance"

    accepted_event = event_payload(lifecycle, "melee_declaration_accepted")
    accepted_proposal = cast(dict[str, JsonValue], accepted_event["proposal"])
    assert accepted_proposal["unit_instance_id"] == CAVALCADE_UNIT_ID
    fight_state = state.fight_phase_state
    assert fight_state is not None
    assert fight_state.attack_sequence is not None
    extended_pools = tuple(
        pool
        for pool in fight_state.attack_sequence.attack_pools
        if pool.attacker_model_instance_id == extended_model_id
        and pool.target_unit_instance_id == ENEMY_UNIT_ID
    )
    assert len(extended_pools) == 1
    assert (
        enhancements.SOUL_SHATTERING_CHARGE_RULE_IR_SOURCE_ID
        in extended_pools[0].targeting_rule_ids
    )


def _state_at_phase(state: GameState, phase: BattlePhase) -> GameState:
    phase_state = GameState.from_payload(state.to_payload())
    while phase_state.current_battle_phase is not phase:
        if phase_state.current_battle_phase is None:
            raise AssertionError("battle state ended before expected phase")
        phase_state.advance_to_next_battle_phase()
    return phase_state


def _rewrite_carried_ingress_effect_as_non_placement(
    payload: GameLifecyclePayload,
) -> None:
    matching_records = tuple(
        record
        for record in payload["decisions"]["records"]
        if record["request"]["decision_type"] == PLACEMENT_PROPOSAL_DECISION_TYPE
        and _request_carries_generic_rule_effect(record["request"])
    )
    if len(matching_records) != 1:
        raise AssertionError("test requires one generic RuleIR ingress placement decision")
    record = matching_records[0]
    request_payload = cast(dict[str, JsonValue], record["request"]["payload"])
    proposal_request = cast(dict[str, JsonValue], request_payload["proposal_request"])
    context = cast(dict[str, JsonValue], proposal_request["context"])
    generic_effect = cast(dict[str, JsonValue], context["generic_rule_effect"])
    effect_descriptor = cast(dict[str, JsonValue], generic_effect["effect"])
    effect_descriptor["kind"] = "ability_grant"
    execution = cast(dict[str, JsonValue], context["generic_rule_execution_result"])
    execution["effect_payloads"] = [deepcopy(generic_effect)]
    request_id = record["request"]["request_id"]
    record_id = record["record_id"]
    for event in payload["decisions"]["event_log"]:
        event_payload = event["payload"]
        if not isinstance(event_payload, dict):
            continue
        if (
            event["event_type"] == "decision_requested"
            and event_payload.get("request_id") == request_id
        ):
            event["payload"] = validate_json_value(deepcopy(record["request"]))
        if (
            event["event_type"] == "decision_recorded"
            and event_payload.get("record_id") == record_id
        ):
            event["payload"] = validate_json_value(deepcopy(record))


def _request_carries_generic_rule_effect(request: DecisionRequestPayload) -> bool:
    request_payload = request["payload"]
    if not isinstance(request_payload, dict):
        return False
    proposal_request = request_payload.get("proposal_request")
    if not isinstance(proposal_request, dict):
        return False
    context = proposal_request.get("context")
    return isinstance(context, dict) and "generic_rule_effect" in context


def _drain_fight_movement_requests(
    lifecycle: GameLifecycle,
    status: LifecycleStatus,
) -> LifecycleStatus:
    current = status
    while (
        current.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        and current.decision_request is not None
        and current.decision_request.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
    ):
        request = current.decision_request
        proposal_request = MovementProposalRequest.from_decision_request_payload(request.payload)
        assert proposal_request.proposal_kind in {
            ProposalKind.PILE_IN,
            ProposalKind.CONSOLIDATE,
        }
        context = cast(dict[str, JsonValue], proposal_request.context)
        current = lifecycle.submit_decision(
            ParameterizedSubmission(
                request_id=request.request_id,
                result_id=f"{request.request_id}:phase17g-no-move",
                payload=cast(
                    JsonValue,
                    {
                        "proposal_request_id": proposal_request.request_id,
                        "proposal_kind": proposal_request.proposal_kind.value,
                        "unit_instance_id": proposal_request.unit_instance_id,
                        "movement_phase_action": proposal_request.movement_phase_action,
                        "movement_mode": context["movement_mode"],
                    },
                ),
            ).to_result(request)
        )
    return current


def _required_melee_weapon_for_model(
    request: MeleeDeclarationProposalRequest,
    *,
    model_instance_id: str,
) -> dict[str, JsonValue]:
    for weapon in request.available_weapons:
        payload = cast(dict[str, JsonValue], weapon)
        if payload["model_instance_id"] != model_instance_id:
            continue
        if payload["is_extra_attacks"] is True:
            continue
        if ENEMY_UNIT_ID in _engaged_target_ids(payload):
            return payload
    raise AssertionError(f"missing required melee weapon for model {model_instance_id}")


def _engaged_target_ids(weapon_payload: dict[str, JsonValue]) -> tuple[str, ...]:
    return tuple(cast(list[str], weapon_payload["engaged_target_unit_instance_ids"]))


def _melee_declaration_for_weapon(
    weapon_payload: dict[str, JsonValue],
) -> MeleeWeaponDeclaration:
    return MeleeWeaponDeclaration(
        attacker_model_instance_id=cast(str, weapon_payload["model_instance_id"]),
        wargear_id=cast(str, weapon_payload["wargear_id"]),
        weapon_profile_id=cast(str, weapon_payload["weapon_profile_id"]),
        target_allocations=(MeleeTargetAllocation(ENEMY_UNIT_ID),),
    )


def _melee_proposal_payload(
    *,
    proposal_request: MeleeDeclarationProposalRequest,
    declarations: tuple[MeleeWeaponDeclaration, ...],
) -> JsonValue:
    return cast(
        JsonValue,
        MeleeDeclarationProposal(
            proposal_request_id=proposal_request.request_id,
            proposal_kind=MELEE_DECLARATION_PROPOSAL_KIND,
            player_id=proposal_request.actor_id,
            battle_round=proposal_request.battle_round,
            unit_instance_id=proposal_request.unit_instance_id,
            source_decision_request_id=proposal_request.source_decision_request_id,
            source_decision_result_id=proposal_request.source_decision_result_id,
            declarations=declarations,
        ).to_payload(),
    )


def _required_generic_rule_effect_for_unit(
    state: GameState,
    *,
    unit_instance_id: str,
    source_rule_id: str,
) -> PersistingEffect:
    matches = tuple(
        effect
        for effect in state.persisting_effects_for_unit(unit_instance_id)
        if effect.source_rule_id == source_rule_id
        and isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("effect_kind") == "generic_rule_execution"
    )
    if len(matches) != 1:
        raise AssertionError(f"expected one generic RuleIR effect for {source_rule_id}")
    return matches[0]


def _rule_effect_parameters(rule_effect: dict[str, JsonValue]) -> dict[str, JsonValue]:
    raw_parameters = rule_effect.get("parameters")
    if not isinstance(raw_parameters, list):
        raise TypeError("generic RuleIR effect must include parameters")
    parameters: dict[str, JsonValue] = {}
    for raw_parameter in raw_parameters:
        if not isinstance(raw_parameter, dict):
            raise TypeError("generic RuleIR effect parameter must be an object")
        key = raw_parameter.get("key")
        if type(key) is not str:
            raise AssertionError("generic RuleIR effect parameter requires key")
        if key in parameters:
            raise AssertionError(f"duplicate generic RuleIR effect parameter: {key}")
        parameters[key] = raw_parameter.get("value")
    return parameters


def _decline_stratagem_window_if_present(
    lifecycle: GameLifecycle,
    status: LifecycleStatus,
    *,
    result_id: str,
) -> LifecycleStatus:
    request = decision_request(status)
    if request.decision_type != STRATAGEM_DECISION_TYPE:
        return status
    return lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id=result_id,
            request=request,
            selected_option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        )
    )


@pytest.mark.parametrize(
    "scenario",
    [
        pytest.param(
            _cavalcade_unholy_avalanche_grants_fall_back_shoot_and_charge_permissions,
            id="unholy-avalanche",
        ),
        pytest.param(
            _cavalcade_apocalyptic_steeds_applies_movement_upgrade_through_lifecycle,
            id="apocalyptic-steeds",
        ),
        pytest.param(
            _cavalcade_soul_shattering_charge_extends_melee_targeting_through_lifecycle,
            id="soul-shattering-charge",
        ),
        pytest.param(
            _cavalcade_warp_riders_moves_bloodcrushers_through_exact_event_ruin, id="warp-riders"
        ),
        pytest.param(
            _cavalcade_from_beyond_the_veil_arrives_from_strategic_reserves_round_one,
            id="from-beyond-the-veil",
        ),
    ],
)
def test_cavalcade_native_lifecycle(scenario: Callable[[], None]) -> None:
    scenario()


@pytest.mark.parametrize(
    ("choice", "shocked"),
    [
        pytest.param("accept", False, id="unshocked"),
        pytest.param("accept", True, id="battle-shocked"),
        pytest.param("decline", False, id="decline"),
        pytest.param("invalid", False, id="invalid-target"),
    ],
)
def test_cavalcade_inescapable_manifestations_native_window(choice: str, shocked: bool) -> None:
    definitions = _component_definitions(
        chaos_daemons_monster_mash_2026_11.catalog_package(), detachment_id="cavalcade-of-chaos"
    )
    friendly = "own:mounted"
    enemy = "foe:enemy"
    battle = scene(
        definitions,
        (selection(definitions, "000001115", "mounted"),),
        (selection(definitions, "000001125", "enemy"),),
        phase=BattlePhase.COMMAND if shocked else BattlePhase.MOVEMENT,
        active="opponent",
        seed="v995:inescapable-manifestations",
        rng_seed_label="v995:inescapable-hazard-2" if shocked else None,
    )
    locate(battle, friendly, tuple(Pose.at(30 + i * 4, 10) for i in range(3)))
    locate(
        battle,
        enemy,
        tuple(Pose.at(30 + i * 2.5, 12.5) for i, _ in enumerate(battle.units[enemy].own_models)),
    )
    grant_cp(battle.state, player_id="owner", amount=1)
    anchor(battle)
    assert not unit_within_shadow_of_chaos(
        state=battle.state, player_id="owner", unit_instance_id=enemy
    )
    destroy_models_with_recorded_mortal_wounds(
        state=battle.state,
        decisions=battle.session.lifecycle.decision_controller,
        unit_instance_id=enemy,
        model_instance_ids=battle.units[enemy].own_model_ids()[1:],
        application_id="inescapable:prior-enemy-casualties",
        destroying_player_id="owner",
    )
    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    selection_request = begin(session)
    if shocked and selection_request.decision_type == STRATAGEM_TARGET_PROPOSAL_DECISION_TYPE:
        assert selection_request.actor_id == "opponent"
        assert "insane-bravery" in str(selection_request.payload)
        selection_request = decision_request(
            session.submit_parameterized_payload(
                request_id=selection_request.request_id,
                payload=stratagem_decline_payload(),
                result_id="inescapable:decline-insane-bravery",
            )
        )
    if shocked:
        (roll,) = events(session, "battle_shock_test_resolved")
        outcome = roll["battle_shock_result"]
        assert isinstance(outcome, dict)
        tested = outcome["request"]
        assert isinstance(tested, dict)
        assert tested["unit_instance_id"] == enemy
        assert outcome["passed"] is False, outcome
        assert enemy in fall_back_state(session.lifecycle).battle_shocked_unit_ids, roll
    else:
        assert enemy not in battle.state.battle_shocked_unit_ids
    assert selection_request.decision_type == SELECT_MOVEMENT_UNIT_DECISION_TYPE
    assert selection_request.actor_id == "opponent"
    action_request = decision_request(
        session.submit_option(
            request_id=selection_request.request_id,
            option_id=enemy,
            result_id="inescapable:select-falling-back-enemy",
        )
    )
    declared_mode = (
        FallBackModeKind.DESPERATE_ESCAPE if shocked else FallBackModeKind.ORDERED_RETREAT
    )
    declared_option = f"{MovementPhaseActionKind.FALL_BACK.value}:{declared_mode.value}"
    assert action_request.decision_type == SELECT_MOVEMENT_ACTION_DECISION_TYPE
    assert declared_option in {option.option_id for option in action_request.options}
    request = decision_request(
        session.submit_option(
            request_id=action_request.request_id,
            option_id=declared_option,
            result_id="inescapable:declare-fall-back",
        )
    )
    assert request.decision_type == STRATAGEM_DECISION_TYPE
    assert request.actor_id == "owner"
    command_points = battle.state.command_point_total("owner")
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    viewer = ViewerContext.for_player("owner")
    offer = restored.view_for_context(viewer=viewer)["pending_decision"]
    assert offer is not None
    (use_option,) = (
        option["option_id"]
        for option in offer["options"]
        if stratagems.INESCAPABLE_MANIFESTATIONS_STRATAGEM_ID in option["option_id"]
    )
    assert friendly in use_option
    if choice == "invalid":
        with pytest.raises(DecisionError, match="option"):
            restored.submit_viewer_option(
                viewer=viewer,
                request_id=offer["request_id"],
                option_id=use_option.replace(friendly, enemy),
                result_id="inescapable:invalid-owner",
            )
        assert restored.to_persistence_payload() == checkpoint

    proposal = decision_request(
        restored.submit_viewer_option(
            viewer=viewer,
            request_id=offer["request_id"],
            option_id=use_option if choice == "accept" else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id=f"inescapable:{choice}",
        )
    )
    movement = MovementProposalRequest.from_decision_request_payload(proposal.payload)
    assert proposal.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
    assert movement.unit_instance_id == enemy
    assert movement.context is not None
    state = fall_back_state(restored.lifecycle)
    sources = movement.context.get("forced_desperate_escape_sources", [])
    if choice == "accept":
        assert movement.context["declared_fall_back_mode"] == declared_mode.value
        assert movement.context["fall_back_mode"] == FallBackModeKind.DESPERATE_ESCAPE.value
        assert isinstance(sources, list)
        (forced,) = sources
        assert isinstance(forced, dict)
        assert forced["source_stratagem_id"] == stratagems.INESCAPABLE_MANIFESTATIONS_STRATAGEM_ID
        assert forced["desperate_escape_roll_modifier"] == (-1 if shocked else 0)
        assert state.command_point_total("owner") == command_points - 1
        assert forced["battle_shock_timing"] == "after_move"
        status = restored.submit_parameterized_payload(
            request_id=proposal.request_id,
            payload=validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=proposal.request_id,
                    proposal_kind=ProposalKind.FALL_BACK,
                    unit_instance_id=enemy,
                    movement_phase_action=MovementPhaseActionKind.FALL_BACK.value,
                    movement_mode=MovementMode.FALL_BACK.value,
                    fall_back_mode=FallBackModeKind.DESPERATE_ESCAPE.value,
                    witness=straight_line_witness_for_unit(
                        restored.lifecycle,
                        unit_instance_id=enemy,
                        dy=5.0,
                        include_midpoint=False,
                    ),
                ).to_payload()
            ),
            result_id="inescapable:fall-back-path",
        )
        assert status.status_kind in {
            LifecycleStatusKind.ADVANCED,
            LifecycleStatusKind.WAITING_FOR_DECISION,
            LifecycleStatusKind.TERMINAL,
        }, status.to_payload()
        casualty = status.decision_request
        if (
            casualty is not None
            and casualty.decision_type == SELECT_DESPERATE_ESCAPE_MODEL_DECISION_TYPE
        ):
            status = restored.submit_option(
                request_id=casualty.request_id,
                option_id=casualty.options[0].option_id,
                result_id="inescapable:fall-back-casualty",
            )
            assert status.status_kind in {
                LifecycleStatusKind.ADVANCED,
                LifecycleStatusKind.WAITING_FOR_DECISION,
                LifecycleStatusKind.TERMINAL,
            }, status.to_payload()
        (completion,) = events(restored, "movement_activation_completed")
        assert completion["unit_instance_id"] == enemy
        assert completion["movement_phase_action"] == MovementPhaseActionKind.FALL_BACK.value
        assert not events(restored, "forced_desperate_escape_battle_shock_resolved")
        rolls = events(restored, "desperate_escape_roll_resolved")
        assert len(rolls) == 1
        assert rolls[0]["unit_instance_id"] == enemy
        for resolved in rolls:
            die = cast(dict[str, JsonValue], resolved["desperate_escape_roll"])
            modifiers = cast(list[dict[str, JsonValue]], die["roll_modifiers"])
            assert [modifier["operand"] for modifier in modifiers] == ([-1] if shocked else [])
    else:
        assert movement.context["fall_back_mode"] == declared_mode.value
        assert not sources
        assert state.command_point_total("owner") == command_points

    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id=f"inescapable:{choice}:{shocked}")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("active", "choice"),
    [
        pytest.param("owner", "accept", id="own-command"),
        pytest.param("opponent", "accept", id="opposing-command"),
        pytest.param("owner", "decline", id="decline"),
        pytest.param("owner", "invalid", id="invalid-target"),
        pytest.param("owner", "both", id="dual-owner-restore"),
    ],
)
def test_corrupt_realspace_native_command_window(active: str, choice: str) -> None:
    definitions = _incursion_component_definitions()
    friendly = "own:flamers"
    enemy = "foe:enemy"
    battle = scene(
        definitions,
        (selection(definitions, "000001125", "flamers"),),
        (selection(definitions, "000001125", "enemy"),),
        phase=BattlePhase.COMMAND,
        active=active,
        seed=f"v995:corrupt-realspace:{active}",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    mission = battle.state.mission_setup
    assert mission is not None
    marker = next(
        row
        for row in mission.objective_markers
        if row.objective_marker_id.endswith("-upper-central")
    )
    locate(
        battle,
        friendly,
        tuple(Pose.at(marker.x_inches + dx, marker.y_inches + 2.0) for dx in (-2.5, 0, 2.5)),
    )
    grant_cp(battle.state, player_id="owner", amount=1)
    second_marker = next(
        row for row in mission.objective_markers if row.objective_marker_id.endswith("-right-home")
    )
    if choice == "both":
        locate(
            battle,
            enemy,
            tuple(
                Pose.at(second_marker.x_inches + dx, second_marker.y_inches + 2.0)
                for dx in (-2.5, 0, 2.5)
            ),
        )
        grant_cp(battle.state, player_id="opponent", amount=1)
    anchor(battle)

    session = battle.session
    bundle = runtime_content_bundle(session.lifecycle)
    eligible = stratagem_use_options_from_index(
        state=battle.state,
        index=bundle.stratagem_indexes_by_player_id["owner"],
        context=StratagemEligibilityContext.from_state(
            state=battle.state,
            player_id="owner",
            trigger_kind=Trigger.START_PHASE,
            timing_window_id="corrupt:command-start:eligibility",
        ),
    )
    assert any(CORRUPT_REALSPACE_STRATAGEM_ID in option.option_id for option in eligible), eligible
    request = begin(session)
    assert request.decision_type == STRATAGEM_DECISION_TYPE
    assert request.actor_id == "owner"
    assert battle.state.current_battle_phase is BattlePhase.COMMAND
    assert battle.state.active_player_id == active
    start_ledgers = {
        player: battle.state.command_point_ledger_for_player(player)
        for player in battle.state.player_ids
    }
    owner = "owner"
    if choice == "both":
        request = decision_request(
            session.submit_option(
                request_id=request.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id="corrupt:first-decline",
            )
        )
        assert request.decision_type == STRATAGEM_DECISION_TYPE
        assert request.actor_id == "opponent"
        owner = "opponent"
        friendly, enemy = enemy, friendly
        marker = second_marker
    assert battle.state.command_step_state is not None
    assert not battle.state.command_step_state.command_points_granted
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    viewer = ViewerContext.for_player(owner)
    offer = restored.view_for_context(viewer=viewer)["pending_decision"]
    assert offer is not None
    (option_id,) = (
        option["option_id"]
        for option in offer["options"]
        if CORRUPT_REALSPACE_STRATAGEM_ID in option["option_id"]
    )
    assert friendly in option_id
    if choice == "invalid":
        with pytest.raises(DecisionError, match="option"):
            restored.submit_viewer_option(
                viewer=viewer,
                request_id=offer["request_id"],
                option_id=option_id.replace(friendly, enemy),
                result_id="corrupt:invalid-target",
            )
        assert restored.to_persistence_payload() == checkpoint
    restored.submit_viewer_option(
        viewer=viewer,
        request_id=offer["request_id"],
        option_id=option_id if choice in {"accept", "both"} else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id=f"corrupt:{choice}",
    )

    state = fall_back_state(restored.lifecycle)
    paid = choice in {"accept", "both"}
    assert state.current_battle_phase is BattlePhase.MOVEMENT
    (command_started,) = events(restored, "command_step_started")
    assert command_started["active_player_id"] == active
    uses = tuple(
        row
        for row in state.stratagem_use_records
        if row.stratagem_id == CORRUPT_REALSPACE_STRATAGEM_ID
    )
    assert len(uses) == int(paid)
    for player, baseline in start_ledgers.items():
        ledger = state.command_point_ledger_for_player(player)
        spent = paid and player == owner
        transactions = ledger.transactions[len(baseline.transactions) :]
        expected = (((CommandPointSourceKind.STRATAGEM_SPEND, -1),) if spent else ()) + (
            (CommandPointSourceKind.COMMAND_PHASE_START, 1),
        )
        assert tuple((row.source_kind, row.amount) for row in transactions) == expected
        assert ledger.command_points == baseline.command_points + 1 - int(spent)
        if spent:
            assert uses[0].command_point_transaction_id == transactions[0].transaction_id
    if paid:
        (sticky,) = state.sticky_objective_control_states
        assert sticky.objective_id == marker.objective_marker_id
        assert sticky.originating_unit_instance_id == friendly
        assert isinstance(sticky.replay_payload, dict)
        assert sticky.replay_payload["shadow_of_chaos_aura_inches"] == 6.0
        (use,) = uses
        assert use.player_id == owner
        assert use.command_point_cost == 1
        assert use.command_point_transaction_id is not None
    else:
        assert not state.sticky_objective_control_states
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id=f"corrupt:{active}:{choice}")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("target_case", ["nurglings", "enemy-control", "out-of-range", "attached"])
def test_corrupt_realspace_marker_and_rules_unit_authority(target_case: str) -> None:
    attached = target_case == "attached"
    definitions = _incursion_component_definitions(
        package=chaos_daemons_monster_mash_exalted_2026_11.catalog_package() if attached else None
    )
    holder = selection(definitions, "000001125", "holder")
    other = selection(definitions, "000001126" if attached else "000001133", "candidate")
    battle = scene(
        definitions,
        (holder, other),
        (holder,),
        phase=BattlePhase.COMMAND,
        seed=f"v995:corrupt-marker:{target_case}",
        attachments=(AttachmentDeclaration("candidate", "holder"),) if attached else (),
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    state = battle.state
    mission = state.mission_setup
    assert mission is not None
    marker = next(
        row
        for row in mission.objective_markers
        if row.objective_marker_id.endswith("-upper-central")
    )
    marker_id = marker.objective_marker_id
    marker_holder = "foe:holder" if target_case == "enemy-control" else "own:holder"
    locate(
        battle,
        marker_holder,
        tuple(Pose.at(marker.x_inches + dx, marker.y_inches - 2.5) for dx in (-2.5, 0, 2.5)),
    )
    if attached:
        (formation,) = state.starting_attached_unit_records
        target_id = formation.attached_unit_instance_id
        component_ids = formation.component_unit_instance_ids
        locate(battle, "own:candidate", (Pose.at(marker.x_inches + 5, marker.y_inches - 2.5),))
    else:
        target_id = "own:candidate"
        component_ids = ()
        if target_case != "out-of-range":
            locate(
                battle,
                target_id,
                tuple(
                    Pose.at(marker.x_inches + dx, marker.y_inches + 2.5) for dx in (-2.5, 0, 2.5)
                ),
            )
        assert not current_unit_objective_control(
            state=state, unit_instance_id=target_id
        ).has_positive_objective_control
    control = resolve_objective_control(
        ObjectiveControlContext.from_game_state(
            state,
            timing=ObjectiveControlTiming.PHASE_END,
            phase=BattlePhase.COMMAND,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
        )
    ).result_by_objective_id(marker_id)
    assert control.controlled_by_player_id == (
        "opponent" if target_case == "enemy-control" else "owner"
    )
    assert any(
        row.unit_instance_id in (target_id, *component_ids) for row in control.contributors
    ) == (target_case != "out-of-range")
    grant_cp(state, player_id="owner", amount=1)
    anchor(battle)

    session = battle.session
    index = runtime_content_bundle(session.lifecycle).stratagem_indexes_by_player_id["owner"]
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id="owner",
        trigger_kind=Trigger.START_PHASE,
        timing_window_id=f"corrupt:marker:{target_case}",
    )
    (record,) = (
        row
        for row in index.records_for(Trigger.START_PHASE)
        if row.definition.stratagem_id == CORRUPT_REALSPACE_STRATAGEM_ID
    )
    marker_selection = objective_marker_effect_selection(marker_id)
    binding = StratagemTargetBinding(
        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
        target_player_id="owner",
        target_unit_instance_id=target_id,
    )
    allowed = target_case in {"nurglings", "attached"}
    assert _stratagem_unavailable_reason(
        state=state,
        record=record,
        context=context,
        target_binding=binding,
        effect_selection=marker_selection,
    ) == (None if allowed else "no_controlled_objective_marker")
    for component_id in component_ids:
        assert (
            _stratagem_unavailable_reason(
                state=state,
                record=record,
                context=context,
                target_binding=replace(binding, target_unit_instance_id=component_id),
                effect_selection=marker_selection,
            )
            == "target_not_canonical_rules_unit"
        )

    request = begin(session)
    matching_options = tuple(
        option
        for option in request.options
        if isinstance(option.payload, dict)
        and option.payload.get("target_binding") == binding.to_payload()
        and option.payload.get("effect_selection") == marker_selection
    )
    assert len(matching_options) == int(allowed)
    if not allowed:
        return
    assert request.decision_type == STRATAGEM_DECISION_TYPE
    assert request.actor_id == "owner"
    if attached:
        assert (
            tuple(
                option
                for option in request.options
                if option.option_id != DECLINE_STRATAGEM_WINDOW_OPTION_ID
            )
            == matching_options
        )
    (option,) = matching_options
    status = session.submit_option(
        request_id=request.request_id,
        option_id=option.option_id,
        result_id=f"corrupt:marker:{target_case}:use",
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.to_payload()
    (sticky,) = state.sticky_objective_control_states
    assert sticky.objective_id == marker_id
    assert sticky.originating_unit_instance_id == target_id
    if attached:
        checkpoint = session.to_persistence_payload()
        restored = LocalGameSession.from_persistence_payload(checkpoint)
        assert restored.to_persistence_payload() == checkpoint
        replay = ReplayRunner.from_payload(
            restored.replay_artifact(artifact_id="corrupt:marker:attached")
        ).run()
        assert replay.reproduced_exactly, replay.to_payload()


def test_inescapable_manifestations_targets_mounted_friend_of_attached_fallback() -> None:
    definitions = _component_definitions(
        chaos_daemons_monster_mash_exalted_2026_11.catalog_package(),
        detachment_id="cavalcade-of-chaos",
    )
    crusher = "000001115"
    flamer = "000001125"
    battle = scene(
        definitions,
        (
            selection(definitions, crusher, "engaged"),
            selection(definitions, crusher, "distant"),
            selection(definitions, flamer, "engaged-unmounted"),
        ),
        (
            selection(definitions, flamer, "bodyguard"),
            selection(definitions, "000001126", "leader"),
        ),
        phase=BattlePhase.MOVEMENT,
        active="opponent",
        seed="v995:inescapable:attached",
        enemy_attachments=(AttachmentDeclaration("leader", "bodyguard"),),
    )
    locate(battle, "own:engaged", tuple(Pose.at(10 + i * 4, 10) for i in range(3)))
    locate(battle, "own:distant", tuple(Pose.at(10 + i * 4, 22) for i in range(3)))
    locate(battle, "foe:bodyguard", tuple(Pose.at(10 + i * 2.5, 12.5) for i in range(3)))
    locate(battle, "foe:leader", (Pose.at(17.5, 12.5),))
    locate(battle, "own:engaged-unmounted", tuple(Pose.at(10 + i * 2.5, 14.5) for i in range(3)))
    state = battle.state
    (formation,) = state.starting_attached_unit_records
    target_id = formation.attached_unit_instance_id
    engaged = current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=target_id
    )
    assert set(engaged) == {"own:engaged", "own:engaged-unmounted"}
    grant_cp(state, player_id="owner", amount=1)
    anchor(battle)
    session = battle.session
    selection_request = begin(session)
    assert selection_request.decision_type == SELECT_MOVEMENT_UNIT_DECISION_TYPE
    assert tuple(
        option.option_id for option in selection_request.options if option.option_id == target_id
    ) == (target_id,)
    action = decision_request(
        session.submit_option(
            request_id=selection_request.request_id,
            option_id=target_id,
            result_id="inescapable:attached:select",
        )
    )
    assert action.decision_type == SELECT_MOVEMENT_ACTION_DECISION_TYPE
    offer = decision_request(
        session.submit_option(
            request_id=action.request_id,
            option_id=ORDERED_FALL_BACK_OPTION_ID,
            result_id="inescapable:attached:fall-back",
        )
    )
    assert offer.decision_type == STRATAGEM_DECISION_TYPE
    assert offer.actor_id == "owner"
    (use,) = (
        option for option in offer.options if option.option_id != DECLINE_STRATAGEM_WINDOW_OPTION_ID
    )
    assert (
        use.option_id
        == f"use-stratagem:{stratagems.INESCAPABLE_MANIFESTATIONS_STRATAGEM_ID}:target:own:engaged"
    )
    assert isinstance(use.payload, dict)
    record = use.payload["catalog_record"]
    assert isinstance(record, dict)
    definition = record["definition"]
    assert isinstance(definition, dict)
    assert definition["effect_descriptor"] == (
        "That enemy unit must use the Desperate Escape mode. "
        "If that enemy unit is Battle-shocked, subtract 1 from those hazard rolls."
    )
    command_points = state.command_point_total("owner")
    proposal = decision_request(
        session.submit_option(
            request_id=offer.request_id,
            option_id=use.option_id,
            result_id="inescapable:attached:use",
        )
    )
    assert proposal.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
    movement = MovementProposalRequest.from_decision_request_payload(proposal.payload)
    assert movement.unit_instance_id == target_id
    assert movement.context is not None
    assert movement.context["fall_back_mode"] == FallBackModeKind.DESPERATE_ESCAPE.value
    (registered,) = events(session, "forced_fall_back_desperate_escape_registered")
    assert registered["forcing_unit_instance_id"] == "own:engaged"
    assert registered["fall_back_unit_instance_id"] == target_id
    assert state.command_point_total("owner") == command_points - 1
