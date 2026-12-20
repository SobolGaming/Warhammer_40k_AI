"""Authenticate opt-in setup grants before resuming a configured selected-unit decision."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine import unit_grant_preparation as flow
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.event_log import JsonValue, canonical_json
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    DECLINE_FIGHT_UNIT_GRANT_OPTION_ID,
    SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE,
)
from warhammer40k_core.engine.generic_detachment_rule_effects import formation_inventory
from warhammer40k_core.engine.generic_rule_ability_registry_defaults import (
    DEFAULT_GENERIC_RULE_ABILITY_REGISTRY as REGISTRY,
)
from warhammer40k_core.engine.missions import mission_scoring_policies_from_setup
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    SetupStep,
)
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    DECLINE_SHOOTING_UNIT_GRANT_OPTION_ID,
    SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.decision_request import DecisionRequest
    from warhammer40k_core.engine.effects import PersistingEffect
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
    from warhammer40k_core.engine.game_state import GameState


_FAMILIES = {
    SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE: frozenset(
        (d.coverage_descriptor_id, d.source_rule_id)
        for d in REGISTRY.shooting_unit_selected_grant_abilities
        if d.include_formation_grants
    ),
    SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE: frozenset(
        (d.coverage_descriptor_id, d.source_rule_id)
        for d in REGISTRY.fight_unit_selected_grant_abilities
        if d.include_formation_grants
    ),
}
_REGISTERED = frozenset(pair for family in _FAMILIES.values() for pair in family)
_DESCRIPTORS = frozenset(key for key, _ in _REGISTERED)


def validate_formation_grants(
    *,
    state: GameState,
    decisions: DecisionController,
    formation_armies: tuple[ArmyDefinition, ...],
    bundle: RuntimeContentBundle,
) -> None:
    """Use the same mustered armies already authenticated by lifecycle restore."""
    registry = bundle.faction_rule_execution_registry
    selected = frozenset(bundle.activation.selected_execution_record_ids)
    inventories: list[tuple[str, str, tuple[PersistingEffect, ...]]] = []
    eligible: dict[str, set[tuple[str, str]]] = {}
    for record in registry.all_records():
        if record.coverage_descriptor_id not in _DESCRIPTORS or record.execution_id not in selected:
            continue
        if not any(
            army.detachment_selection.faction_id == record.faction_id
            and record.detachment_id in army.detachment_selection.detachment_ids
            for army in formation_armies
        ):
            continue
        ir = registry.resolved_generic_rule_ir(record.execution_id)
        expected = formation_inventory(
            game_id=state.game_id, armies=formation_armies, record=record, rule_ir=ir
        )
        if not expected:
            continue
        inventories.append((record.coverage_descriptor_id, record.execution_id, expected))
        # Commitment preparations name the execution record. The installed
        # effect names the printed IR source, verified separately above.
        if (record.coverage_descriptor_id, record.execution_id) not in _REGISTERED:
            raise GameLifecycleError(
                "Formation grant execution does not match its registered family."
            )
        for decision_type, family in _FAMILIES.items():
            for coverage, source in family:
                if coverage == record.coverage_descriptor_id and source == record.execution_id:
                    eligible.setdefault(decision_type, set()).update(
                        (e.owner_player_id, source) for e in expected
                    )
    if not inventories:
        return
    from warhammer40k_core.engine.grant_leadership_reroll import verify

    if (
        state.current_battle_phase is BattlePhase.FIGHT
        and SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE in eligible
    ):
        verify(
            state,
            decisions,
            bundle.fight_unit_selected_grant_hook_registry,
            fight_hooks=bundle.fight_unit_selected_hook_registry,
        )
    elif SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE in eligible:
        verify(state, decisions, bundle.shooting_unit_selected_grant_hook_registry)
    # Keep the full ledger for configured grants, irrespective of current casualties.
    # Index only setup entries and the decision witnesses required by the active family.
    witnesses: list[tuple[DecisionRecord, DecisionRequest]] = []
    for request in decisions.queue.pending_requests:
        if request.decision_type in eligible:
            witness = _validate_commitment(
                state, decisions, request, bundle, eligible[request.decision_type]
            )
            if witness is not None:
                witnesses.append(witness)
    setup_events: list[tuple[int, EventRecord]] = []
    selections = {record.record_id for record, _ in witnesses}
    offers = {offer.request_id for _, offer in witnesses}
    linked: list[EventRecord] = []
    events = decisions.event_log.records
    terminal = state.stage is GameLifecycleStage.COMPLETE
    if terminal:
        _validate_battle_end(state, decisions, events)
    accepted: dict[str, int] = {}
    echoes: dict[str, list[tuple[int, EventRecord]]] = {}
    for pos, event in enumerate(events):
        if isinstance(event.payload, dict):
            if event.event_type == "decision_recorded":
                logged_request = event.payload.get("request")
                if (
                    isinstance(logged_request, dict)
                    and logged_request.get("decision_type") == "select_dice_reroll"
                ):
                    body = logged_request.get("payload")
                    if isinstance(body, dict) and (
                        "preparation_request_id" in body or "preparation_result_id" in body
                    ):
                        rid = event.payload.get("record_id")
                        if not isinstance(rid, str) or rid in accepted:
                            raise GameLifecycleError("Completed Leadership recorded twice.")
                        accepted[rid] = pos
            elif flow.COMMITMENT_RESULT_KEY in event.payload and "leadership_roll" in event.payload:
                key_id = event.payload[flow.COMMITMENT_RESULT_KEY]
                if isinstance(key_id, str):
                    echoes.setdefault(key_id, []).append((pos, event))
        if event.event_type == "game_completed" and (not terminal or pos != len(events) - 1):
            raise GameLifecycleError("Formation grant expiration outside battle end.")
        if event.event_type in {"generic_detachment_rule_effects_applied", "setup_step_completed"}:
            setup_events.append((pos, event))
        elif witnesses and isinstance(event.payload, dict):
            field = "record_id" if event.event_type == "decision_recorded" else "request_id"
            key = event.payload.get(field)
            if isinstance(key, str) and (
                (event.event_type == "decision_recorded" and key in selections)
                or (event.event_type == "decision_requested" and key in offers)
            ):
                linked.append(event)
    for coverage, execution, expected in inventories:
        _validate_inventory(
            state=state,
            setup_events=setup_events,
            expected=expected,
            coverage=coverage,
            execution=execution,
        )
    if accepted or echoes:
        from warhammer40k_core.engine.completed_grant_rolls import validate_completed

        validate_completed(
            state,
            decisions.records,
            events,
            eligible,
            formation_armies,
            accepted,
            echoes,
            {
                (e.owner_player_id, execution): frozenset(e.target_unit_instance_ids)
                for _, execution, expected in inventories
                for e in expected
            },
            frozenset(req.request_id for req in decisions.queue.pending_requests),
        )
    for selection_record, offer in witnesses:
        _check_chronology(selection_record, offer, linked)


def _validate_battle_end(
    state: GameState, decisions: DecisionController, events: tuple[EventRecord, ...]
) -> None:
    """Check the final boundary emitted by BattleRoundFlow before expiring any slots."""
    if (
        state.mission_setup is None
        or state.battle_round
        != mission_scoring_policies_from_setup(state.mission_setup).game_length_battle_rounds
        or state.active_player_id is not None
        or state.battle_phase_index is not None
        or not state.battle_phase_sequence
        or decisions.queue.pending_requests
        or len(events) < 2
        or events[-2].event_type != "battle_phase_completed"
        or events[-1].event_type != "game_completed"
    ):
        raise GameLifecycleError("Formation grant expiration requires a completed battle.")
    phase = events[-2].payload
    if (
        not isinstance(phase, dict)
        or phase.get("game_id") != state.game_id
        or phase.get("completed_phase") != state.battle_phase_sequence[-1].value
        or type(phase.get("battle_round")) is not int
        or phase.get("battle_round") != state.battle_round
        or not isinstance(phase.get("phase_body_status"), str)
        or phase.get("active_player_id", False) is not None
        or phase.get("next_phase", False) is not None
        or canonical_json(events[-1].payload) != canonical_json(state.game_result_payload())
    ):
        raise GameLifecycleError("Formation grant expiration differs from final records.")


def _validate_inventory(
    *,
    state: GameState,
    setup_events: list[tuple[int, EventRecord]],
    expected: tuple[PersistingEffect, ...],
    coverage: str,
    execution: str,
) -> None:

    slots = {e.effect_id for e in expected}
    if len(slots) != len(expected):
        raise GameLifecycleError("Duplicate configured formation grant.")
    actual = [
        e
        for e in state.persisting_effects
        if e.effect_id in slots
        or (
            isinstance(e.effect_payload, dict)
            and e.effect_payload.get("execution_id") == execution
            and "generic_detachment_effect_id" in e.effect_payload
        )
    ]
    step = SetupStep.DECLARE_BATTLE_FORMATIONS
    entered: list[int] = []
    completed: list[int] = []
    installs: list[tuple[int, dict[str, JsonValue]]] = []
    for i, event in setup_events:
        data = event.payload
        if not isinstance(data, dict):
            continue
        if event.event_type == "setup_step_completed" and data.get("game_id") == state.game_id:
            if data.get("next_setup_step") == step.value:
                entered.append(i)
            if data.get("step") == step.value:
                completed.append(i)
        if event.event_type != "generic_detachment_rule_effects_applied":
            continue
        effects = data.get("persisting_effects")
        if (
            data.get("execution_id") == execution
            or data.get("coverage_descriptor_id") == coverage
            or (
                isinstance(effects, list)
                and any(isinstance(e, dict) and e.get("effect_id") in slots for e in effects)
            )
        ):
            installs.append((i, data))
    # A saved setup can precede this provider, including pending formation choices.
    setup = state.stage is GameLifecycleStage.SETUP
    if (
        setup
        and not completed
        and not actual
        and not installs
        and state.current_setup_step is not None
        and state.setup_sequence.index(state.current_setup_step) <= state.setup_sequence.index(step)
    ):
        return
    if (
        len(entered) != 1
        or len(installs) != 1
        or len(completed) > 1
        or (not completed and (not setup or state.current_setup_step != step))
    ):
        raise GameLifecycleError("Formation grant installation history missing or ambiguous.")
    pos, data = installs[0]
    if pos <= entered[0] or (completed and pos >= completed[0]):
        raise GameLifecycleError("Formation grant installation outside formation step.")
    reference = {
        "game_id": state.game_id,
        "execution_id": execution,
        "coverage_descriptor_id": coverage,
        "persisting_effects": [e.to_payload() for e in expected],
    }
    if canonical_json(data) != canonical_json(reference):
        raise GameLifecycleError("Formation grant installation differs from configured source.")
    # Installation records always describe the full original inventory. Live
    # slots follow the same expiration predicate as GameState.advance_to_next_battle_phase.
    if state.stage is GameLifecycleStage.COMPLETE:
        boundary = EffectExpirationBoundary.battle_end()
        expected = tuple(e for e in expected if not e.expires_at(boundary))
    if len(actual) != len(expected) or canonical_json(
        {e.effect_id: e.to_payload() for e in actual}
    ) != canonical_json({e.effect_id: e.to_payload() for e in expected}):
        raise GameLifecycleError("Formation grant inventory differs from configured source.")


def _validate_commitment(
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    bundle: RuntimeContentBundle,
    eligible: set[tuple[str, str]],
) -> tuple[DecisionRecord, DecisionRequest] | None:
    from warhammer40k_core.engine.phases.fight import _fight_unit_selected_context
    from warhammer40k_core.engine.phases.shooting_unit_selection import (
        _active_shooting_unit_selection,
        _shooting_unit_selected_context,
    )

    if request.decision_type == SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE:
        selection = _active_shooting_unit_selection(state)
        player, unit, rid, result_id = (
            selection.player_id,
            selection.unit_instance_id,
            selection.request_id,
            selection.result_id,
        )
        if not any(owner == player for owner, _ in eligible):
            _reject_foreign(request, eligible)
            return None
        prep = flow.preparation_for(
            bundle.shooting_unit_selected_grant_hook_registry.grants_for(
                _shooting_unit_selected_context(state=state, selection=selection)
            )
        )
        phase = BattlePhase.SHOOTING
        decline = DECLINE_SHOOTING_UNIT_GRANT_OPTION_ID
    else:
        battle = state.fight_phase_state
        if battle is None or battle.active_activation is None:
            raise GameLifecycleError("Formation grant requires an active Fight selection.")
        activation = battle.active_activation
        player, unit, rid, result_id = (
            activation.player_id,
            activation.unit_instance_id,
            activation.request_id,
            activation.result_id,
        )
        if not any(owner == player for owner, _ in eligible):
            _reject_foreign(request, eligible)
            return None
        prep = flow.preparation_for(
            bundle.fight_unit_selected_grant_hook_registry.grants_for(
                _fight_unit_selected_context(state=state, activation=activation)
            )
        )
        phase = BattlePhase.FIGHT
        decline = DECLINE_FIGHT_UNIT_GRANT_OPTION_ID
    # The later grant menu follows a recorded commitment. It cannot substitute for it.
    if prep is None:
        if flow.is_commitment_request(request):
            raise GameLifecycleError("Formation grant lacks a live preparation.")
        return None
    if (player, prep.source_rule_id) not in eligible:
        _reject_foreign(request, eligible)
        return None
    prior: list[DecisionRecord] = []
    references: list[DecisionRecord] = []
    for r in decisions.records:
        if r.result.result_id == result_id and r.request.request_id == rid:
            references.append(r)
        if (
            r.request.decision_type == request.decision_type
            and isinstance(r.request.payload, dict)
            and r.request.payload.get("selection_result_id") == result_id
            and flow.is_commitment_request(r.request)
        ):
            prior.append(r)
    if len(prior) > 1 or (prior and flow.is_commitment_request(request)):
        raise GameLifecycleError("Duplicate formation grant commitment.")
    original = prior[0].request if prior else request
    expected = flow.commitment_decision(
        state=state,
        request_id=original.request_id,
        decision_type=request.decision_type,
        actor_id=player,
        phase=phase,
        unit_id=unit,
        selection_request_id=rid,
        selection_result_id=result_id,
        preparation=prep,
        decline_option_id=decline,
    )
    if request.actor_id != player or canonical_json(expected.to_payload()) != canonical_json(
        original.to_payload()
    ):
        raise GameLifecycleError("Formation grant request differs from selected actor or source.")
    if len(references) != 1 or references[0].result.actor_id != player:
        raise GameLifecycleError("Formation grant selection lacks original decision.")
    selection_record = references[0]
    selection_result = selection_record.result
    if selection_result.decision_type in {"select_shooting_unit", "select_fight_activation"}:
        if (
            not isinstance(selection_result.payload, dict)
            or selection_result.payload.get("unit_instance_id") != unit
        ):
            raise GameLifecycleError("Formation grant selected unit identity drift.")
        if selection_result.decision_type != (
            "select_shooting_unit" if phase == BattlePhase.SHOOTING else "select_fight_activation"
        ):
            raise GameLifecycleError("Formation grant selected phase drift.")
    if prior:
        flow.validate_commitment(
            request=original,
            result=prior[0].result,
            preparation=prep,
            unit_id=unit,
            selection_request_id=rid,
            selection_result_id=result_id,
        )
    return selection_record, expected


def _reject_foreign(request: DecisionRequest, eligible: set[tuple[str, str]]) -> None:
    if isinstance(request.payload, dict):
        value = request.payload.get(flow.PREPARATION_KEY)
        if isinstance(value, dict) and any(
            value.get("source_rule_id") == source for _, source in eligible
        ):
            raise GameLifecycleError("Formation grant source is foreign to current selection.")


def _check_chronology(
    selection_record: DecisionRecord, expected: DecisionRequest, linked: list[EventRecord]
) -> None:
    chronology: list[str] = []
    for event in linked:
        if not isinstance(event.payload, dict):
            continue
        if (
            event.event_type == "decision_recorded"
            and event.payload.get("record_id") == selection_record.record_id
        ):
            if canonical_json(event.payload) != canonical_json(selection_record.to_payload()):
                raise GameLifecycleError("Formation grant selection record drift.")
            chronology.append("selection")
        if (
            event.event_type == "decision_requested"
            and event.payload.get("request_id") == expected.request_id
        ):
            if canonical_json(event.payload) != canonical_json(expected.to_payload()):
                raise GameLifecycleError("Formation grant request history differs from selection.")
            chronology.append("offer")
    if chronology != ["selection", "offer"]:
        raise GameLifecycleError("Formation grant commitment history missing or out of order.")
