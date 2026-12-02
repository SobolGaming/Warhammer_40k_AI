"""Core14.03 and FAQ19: retained control, expiry, and source producer gates."""

import json
from copy import deepcopy
from dataclasses import replace

import pytest
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.faction_batch01 import Scene, anchor, locate, scene, selection, translate
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section14_boundaries import boundary_case, constructed_sticky, move_checkpoint
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.ability_catalog import catalog_ability_records_from_catalog
from warhammer40k_core.engine.catalog_sticky_objective_runtime import (
    catalog_sticky_objective_hook_bindings,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlContext,
    ObjectiveControlRecord,
    ObjectiveControlTiming,
    resolve_objective_control,
)
from warhammer40k_core.engine.objective_control_record_authority import (
    ObjectiveControlRecordAuthority,
    sticky_objective_states_before_boundary,
    validate_objective_control_record_authority,
    validate_objective_control_record_authority_lifecycle_integrity,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import load_player_army_list
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionStatus,
    execute_rule_ir,
)
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.runtime_rule_ir_authority import (
    runtime_rule_ir_authority_index_from_bundle,
)
from warhammer40k_core.engine.sticky_objective_control import (
    PhaseEndObjectiveControlContext,
    PhaseEndObjectiveControlHookRegistry,
    StickyObjectiveControlState,
    apply_sticky_objective_control,
    sticky_objective_control_state_is_expired,
)
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
)


@pytest.mark.parametrize(
    ("owner_present", "enemy_present", "expected", "expired"),
    [
        (False, False, "owner", False),
        (True, True, "owner", False),
        (False, True, "opponent", True),
        (True, False, "owner", False),
    ],
)
def test_secured_zero_tie_and_strictly_greater_enemy_control(
    section14_definitions: Section02Definitions,
    owner_present: bool,
    enemy_present: bool,
    expected: str,
    expired: bool,
) -> None:
    state, unit, enemy = boundary_case(section14_definitions)
    assert state.mission_setup is not None
    marker = state.mission_setup.objective_markers[0]
    sticky = constructed_sticky(state, unit, marker.objective_marker_id)
    state.record_sticky_objective_control_state(sticky)
    move_checkpoint(state, unit, marker.x_inches + (0 if owner_present else 20), marker.y_inches)
    move_checkpoint(state, enemy, marker.x_inches + (0 if enemy_present else 25), marker.y_inches)
    raw = resolve_objective_control(
        ObjectiveControlContext.from_game_state(
            state,
            timing=ObjectiveControlTiming.PHASE_END,
            phase=BattlePhase.MOVEMENT,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
        )
    )
    retained = apply_sticky_objective_control(record=raw, states=(sticky,))
    result = retained.result_by_objective_id(marker.objective_marker_id)
    assert result.controlled_by_player_id == expected
    assert (
        sticky_objective_control_state_is_expired(
            state=sticky, record=raw, player_ids=state.player_ids
        )
        is expired
    )
    assert (result.retained_control_source_id is None) is expired
    assert (
        StickyObjectiveControlState.from_payload(json.loads(json.dumps(sticky.to_payload())))
        == sticky
    )
    committed = state.record_objective_control_boundary(
        completed_phase=BattlePhase.MOVEMENT,
        timing=ObjectiveControlTiming.PHASE_END,
        runtime_modifier_registry=RuntimeModifierRegistry.empty(),
    )
    assert committed == retained
    assert (sticky not in state.sticky_objective_control_states) is expired
    assert all(
        r.retained_control_source_id is None
        for r in committed.results
        if r.objective_id != marker.objective_marker_id
    )


@pytest.mark.parametrize("phase", [BattlePhase.COMMAND, BattlePhase.MOVEMENT])
@pytest.mark.parametrize("active", ["owner", "opponent"])
def test_native_tormentors_source_produces_secured_state_only_at_own_command_end(
    section14_definitions: Section02Definitions,
    phase: BattlePhase,
    active: str,
) -> None:
    state, unit, _ = boundary_case(section14_definitions, phase=phase, sheet="000004079")
    state.active_player_id = active
    catalog = section14_definitions.package.army_catalog
    # Filter by stable source identity, then exercise the native catalog producer.
    records = tuple(
        r
        for r in catalog_ability_records_from_catalog(catalog)
        if r.definition.source_id in {a.source_id for a in unit.datasheet_abilities}
    )
    assert records
    indexes = {
        "owner": AbilityCatalogIndex.from_records(records),
        "opponent": AbilityCatalogIndex.from_records(()),
    }
    registry = PhaseEndObjectiveControlHookRegistry.from_bindings(
        catalog_sticky_objective_hook_bindings(
            ability_indexes_by_player_id=indexes, armies=tuple(state.army_definitions)
        )
    )
    assert registry.bindings
    before = state.to_payload()
    states = registry.states_for(
        PhaseEndObjectiveControlContext(
            state=state,
            event_log=DecisionController().event_log,
            completed_phase=phase,
            runtime_modifier_registry=RuntimeModifierRegistry.empty(),
        )
    )
    assert state.to_payload() == before
    assert bool(states) is (phase is BattlePhase.COMMAND and active == "owner")
    for sticky in states:
        assert sticky.originating_unit_instance_id == unit.unit_instance_id
        assert sticky.source_rule_id in {a.source_id for a in unit.datasheet_abilities}
        assert sticky.player_id == "owner"
        state.record_sticky_objective_control_state(sticky)
        assert state.mission_setup is not None
        marker = next(
            m
            for m in state.mission_setup.objective_markers
            if m.objective_marker_id == sticky.objective_id
        )
        move_checkpoint(state, unit, marker.x_inches + 20, marker.y_inches)
        record = state.record_objective_control_boundary(
            completed_phase=phase,
            timing=ObjectiveControlTiming.PHASE_END,
            runtime_modifier_registry=RuntimeModifierRegistry.empty(),
        )
        assert record.result_by_objective_id(sticky.objective_id).controlled_by_player_id == "owner"


def test_secured_state_rejects_duplicate_wrong_game_and_opponent_owner_atomically(
    section14_definitions: Section02Definitions,
) -> None:
    state, unit, _ = boundary_case(section14_definitions)
    assert state.mission_setup is not None
    sticky = constructed_sticky(
        state, unit, state.mission_setup.objective_markers[0].objective_marker_id
    )
    state.record_sticky_objective_control_state(sticky)
    before = state.to_payload()
    for invalid in (
        sticky,
        replace(sticky, state_id="different", game_id="wrong"),
        replace(sticky, state_id="opponent", player_id="opponent"),
    ):
        with pytest.raises(GameLifecycleError):
            state.record_sticky_objective_control_state(invalid)
        assert state.to_payload() == before


def test_native_objective_ravaged_expires_at_phase_end_after_turn_end() -> None:
    case, initial = _objective_ravaged_scene()
    state = case.state
    assert state.mission_setup is not None
    secured = min(
        state.mission_setup.objective_markers, key=lambda marker: abs(marker.x_inches - 22)
    )
    ordinary = max(state.mission_setup.objective_markers, key=lambda marker: marker.x_inches)
    witness = None
    for index in range(30):
        outcome = case.session.advance_until_decision_or_terminal()
        if any(
            record.active_player_id == "opponent"
            and record.timing is ObjectiveControlTiming.TURN_END
            for record in state.objective_control_records
        ):
            break
        request = outcome.decision_request
        assert request is not None, outcome
        if request.decision_type == "select_movement_unit" and witness is None:
            (witness,) = state.sticky_objective_control_states
            assert witness.objective_id == secured.objective_marker_id
            assert (
                translate(case, "own:jakhals", 6.5).status_kind is not LifecycleStatusKind.INVALID
            )
            continue
        if request.decision_type == "submit_stratagem_target_proposal":
            case.session.submit_parameterized_payload(
                request_id=request.request_id,
                payload=stratagem_decline_payload(),
                result_id=f"s14:ravaged:{index}",
            )
            continue
        options = [option.option_id for option in request.options]
        if request.decision_type == "select_movement_unit":
            choice = options[0]
        elif request.decision_type == "select_movement_action":
            choice = "remain_stationary"
        else:
            choice = next(
                option
                for option in options
                if option in {"decline_stratagem_window", "pass"}
                or option.endswith((":decline", ":skip", ":none"))
                or option.startswith(("finish_", "complete_"))
            )
        case.session.submit_option(
            request_id=request.request_id, option_id=choice, result_id=f"s14:ravaged:{index}"
        )
    else:
        pytest.fail("Opponent turn did not complete")

    assert witness is not None
    events = case.session.lifecycle.decision_controller.event_log.records
    records = tuple(state.objective_control_records)
    by_boundary = {(r.active_player_id, r.phase, r.timing): r for r in records}
    fight = by_boundary["owner", "fight", ObjectiveControlTiming.PHASE_END]
    turn = by_boundary["owner", "fight", ObjectiveControlTiming.TURN_END]
    expiry = by_boundary["opponent", "command", ObjectiveControlTiming.PHASE_END]
    later_turn = by_boundary["opponent", "fight", ObjectiveControlTiming.TURN_END]
    authorities = {
        item.objective_control_record_id: item
        for item in state.objective_control_record_authorities
    }

    for record, expected_owner, raw_oc, expected_inventory in (
        (fight, "owner", {"owner": 0}, (witness,)),
        (turn, "owner", {"owner": 0, "opponent": 2}, (witness,)),
        (expiry, "opponent", {"opponent": 2}, ()),
        (later_turn, "opponent", {"opponent": 2}, ()),
    ):
        result = record.result_by_objective_id(secured.objective_marker_id)
        assert result.controlled_by_player_id == expected_owner
        assert {row.player_id: row.score for row in result.scores} == raw_oc
        assert result.retained_control_source_id == (
            witness.source_rule_id if expected_inventory else None
        )
        assert (
            authorities[record.record_id].retained_sticky_objective_control_states
            == expected_inventory
        )
        (event_index,) = (
            i
            for i, event in enumerate(events)
            if event.event_type == "end_boundary_objective_control_determined"
            and isinstance(event.payload, dict)
            and event.payload.get("record_ids") == [record.record_id]
        )
        assert (
            sticky_objective_states_before_boundary(
                prior_events=events[: event_index + 1], records=records, player_ids=state.player_ids
            )
            == expected_inventory
        )
    assert (
        turn.result_by_objective_id(ordinary.objective_marker_id).controlled_by_player_id
        == "opponent"
    )
    assert not state.sticky_objective_control_states

    saved = case.session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(
            json.loads(json.dumps(saved))
        ).to_persistence_payload()
        == saved
    )
    artifact = ReplayArtifact.capture(
        artifact_id="s14:objective-ravaged",
        initial_lifecycle_payload=initial,
        final_lifecycle=case.session.lifecycle,
    )
    assert (
        ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload())))
        .run()
        .reproduced_exactly
    )

    forged = replace(witness, state_id="s14:forged", objective_id=ordinary.objective_marker_id)
    _reject_rehashed_retention(
        case.session.lifecycle,
        turn,
        authorities[turn.record_id],
        (witness, forged),
        match="lacks exact creation-event authority",
    )
    _reject_rehashed_retention(
        case.session.lifecycle,
        later_turn,
        authorities[later_turn.record_id],
        (witness,),
        current_sticky=(witness,),
        match="history sticky witnesses drifted",
    )


def _reject_rehashed_retention(
    lifecycle: GameLifecycle,
    record: ObjectiveControlRecord,
    authority: ObjectiveControlRecordAuthority,
    witnesses: tuple[StickyObjectiveControlState, ...],
    *,
    match: str,
    current_sticky: tuple[StickyObjectiveControlState, ...] = (),
) -> None:
    changed = apply_sticky_objective_control(record=record, states=witnesses)
    changed_authority = ObjectiveControlRecordAuthority.create(
        record=changed,
        boundary_checkpoint=authority.boundary_checkpoint,
        retained_sticky_objective_control_states=witnesses,
    )
    # Exercise the same authority used during restore after rehashing the OC record.
    # Mission-scoring evidence would independently reject its old record hash.
    state = deepcopy(lifecycle.state)
    assert state is not None
    index = state.objective_control_records.index(record)
    state.objective_control_records[index] = changed
    state.objective_control_record_authorities[index] = changed_authority
    state.sticky_objective_control_states = list(current_sticky)
    validate_objective_control_record_authority(
        state=state,
        record=changed,
        authority=changed_authority,
        record_history=tuple(state.objective_control_records),
    )
    bundle = build_runtime_content_bundle_for_armies(
        config=lifecycle.config, armies=tuple(state.army_definitions)
    )
    decisions = lifecycle.decision_controller
    with pytest.raises(GameLifecycleError, match=match):
        validate_objective_control_record_authority_lifecycle_integrity(
            state=state,
            event_records=decisions.event_log.records,
            decision_records=decisions.records,
            runtime_modifier_registry=bundle.runtime_modifier_registry,
            phase_end_objective_control_hook_registry=bundle.phase_end_objective_control_hook_registry,
            rule_ir_authority_index=runtime_rule_ir_authority_index_from_bundle(bundle),
            faction_rule_execution_registry=bundle.faction_rule_execution_registry,
            runtime_content_activation=bundle.activation,
        )


def _objective_ravaged_scene() -> tuple[Scene, GameLifecyclePayload]:
    roster = load_player_army_list(ROSTER_PATH)
    package = build_catalog_package(roster, retained_source_rows(roster))
    catalog = package.army_catalog
    rhino_id = "000002640"
    jakhals_id = "000002628"
    rhino = catalog.datasheet_by_id(rhino_id)
    # Only the two Rhinos get a test modifier. Objective Ravaged is the native Jakhals rule.
    text = "Subtract 2 from this unit's Objective Control until your opponent's next Fight ends."
    span = TextSpan(text=text, start=0, end=len(text))
    rule = RuleIR(
        rule_id="s14:rhino-oc:rule",
        source_id="s14:rhino-oc",
        normalized_text=text,
        parser_version="s14:fixture",
        clauses=(
            RuleClause(
                clause_id="s14:rhino-oc:clause",
                source_span=span,
                target=RuleTargetSpec(kind=RuleTargetKind.THIS_UNIT, source_span=span),
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
                        source_span=span,
                        parameters=(
                            RuleParameter("characteristic", "objective_control"),
                            RuleParameter("delta", -2),
                        ),
                    ),
                ),
                duration=RuleDuration(
                    kind=RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    source_span=span,
                    parameters=(
                        RuleParameter("endpoint", "phase"),
                        RuleParameter("relative", "next"),
                        RuleParameter("phase", "fight"),
                        RuleParameter("owner", "opponent"),
                    ),
                ),
            ),
        ),
    )
    modifier = DatasheetAbilityDescriptor(
        ability_id="s14:rhino-oc",
        source_id=rule.source_id,
        name="Test OC Modifier",
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        effect_description=text,
        rule_ir_payload=rule.to_payload(),
    )
    definitions = Section02Definitions(
        replace(
            package,
            army_catalog=replace(
                catalog,
                datasheets=tuple(
                    replace(sheet, abilities=(*rhino.abilities, modifier))
                    if sheet.datasheet_id == rhino_id
                    else sheet
                    for sheet in catalog.datasheets
                ),
                detachments=tuple(
                    replace(detachment, force_disposition_ids=("purge-the-foe", "take-and-hold"))
                    if detachment.detachment_id == "berzerker-warband"
                    else detachment
                    for detachment in catalog.detachments
                ),
            ),
        ),
        0,
    )
    case = scene(
        definitions,
        (selection(definitions, jakhals_id, "jakhals"),),
        (
            selection(definitions, rhino_id, "sticky-foe"),
            selection(definitions, rhino_id, "ordinary-foe"),
        ),
        phase=BattlePhase.COMMAND,
        seed="objective-ravaged-boundary-regression",
        detachment_id_by_faction={"world-eaters": "berzerker-warband"},
    )
    state = case.state
    assert state.mission_setup is not None
    secured = min(
        state.mission_setup.objective_markers, key=lambda marker: abs(marker.x_inches - 22)
    )
    ordinary = max(state.mission_setup.objective_markers, key=lambda marker: marker.x_inches)
    x, y = secured.x_inches, secured.y_inches
    locate(
        case,
        "own:jakhals",
        tuple(Pose.at(x + 3.2 + 1.62 * (i // 5), y + 1.54 * ((i % 5) - 2)) for i in range(10)),
    )
    locate(case, "foe:sticky-foe", (Pose.at(x - 2.8, y),))
    locate(case, "foe:ordinary-foe", (Pose.at(ordinary.x_inches, ordinary.y_inches),))
    anchor(case)
    for unit_id in ("foe:sticky-foe", "foe:ordinary-foe"):
        result = execute_rule_ir(
            rule_ir=rule,
            context=RuleExecutionContext(
                game_id=state.game_id,
                player_id="opponent",
                battle_round=state.battle_round,
                phase=BattlePhaseKind.COMMAND,
                active_player_id="owner",
                source_unit_instance_id=unit_id,
                target_unit_instance_ids=(unit_id,),
                state=state,
                event_log=case.session.lifecycle.decision_controller.event_log,
            ),
        )
        assert result.status is RuleExecutionStatus.APPLIED
    initial = case.session.lifecycle.to_payload()
    case.session = session_from_casualty_checkpoint(GameLifecycle.from_payload(initial))
    assert case.session.lifecycle.state is not None
    case.state = case.session.lifecycle.state
    return case, initial
