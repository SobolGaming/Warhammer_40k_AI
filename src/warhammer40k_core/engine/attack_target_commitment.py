"""Suspend a validated targeting intent until its mandatory test has completed."""

# pyright: reportPrivateUsage=false
from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.attack_target_battle_shock import (
    RESOLVED,
    AttackTargetTest,
    _intent,
    intent_actor,
)
from warhammer40k_core.engine.battle_shock import BattleShockTestReason
from warhammer40k_core.engine.battle_shock_batch import BattleShockBatch, observe_batch
from warhammer40k_core.engine.charge_target_continuation import is_charge_target_replacement_request
from warhammer40k_core.engine.fight_resolution import (
    SUBMIT_MELEE_DECLARATION_DECISION_TYPE,
    melee_declaration_proposal_from_payload,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.target_replacement import (
    SELECT_TARGET_REPLACEMENT_DECISION_TYPE,
    TargetReplacementContext,
    replacement_selection,
)
from warhammer40k_core.engine.weapon_declaration import (
    SUBMIT_SHOOTING_DECLARATION_DECISION_TYPE,
    shooting_declaration_proposal_from_json,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.lifecycle import GameLifecycle


def selection(record: DecisionRecord) -> tuple[str, tuple[str, ...]]:
    kind = record.request.decision_type
    if kind == SUBMIT_SHOOTING_DECLARATION_DECISION_TYPE:
        shot = shooting_declaration_proposal_from_json(record.result.payload)
        return shot.unit_instance_id, tuple(
            sorted(
                {
                    d.target_unit_instance_id
                    for d in shot.declarations
                    if d.target_unit_instance_id is not None
                }
            )
        )
    if kind == SUBMIT_MELEE_DECLARATION_DECISION_TYPE:
        melee = melee_declaration_proposal_from_payload(record.result.payload)
        return melee.unit_instance_id, tuple(
            sorted({target for d in melee.declarations for target in d.target_unit_instance_ids})
        )
    if kind == SELECT_TARGET_REPLACEMENT_DECISION_TYPE:
        current = TargetReplacementContext.from_payload(record.request.payload)
        ids = replacement_selection(request=record.request, result=record.result, current=current)
        return current.source_unit_instance_id, () if ids is None else ids
    raise GameLifecycleError("Target test requires an attack declaration or replacement.")


def apply_recorded_choice(host: GameLifecycle, record: DecisionRecord) -> LifecycleStatus:
    kind = record.request.decision_type
    if host._runtime_content_bundle is not None and kind in (
        SUBMIT_SHOOTING_DECLARATION_DECISION_TYPE,
        SUBMIT_MELEE_DECLARATION_DECISION_TYPE,
        SELECT_TARGET_REPLACEMENT_DECISION_TYPE,
    ):
        state = host._require_state()
        if (
            kind != SELECT_TARGET_REPLACEMENT_DECISION_TYPE
            or not is_charge_target_replacement_request(state=state, request=record.request)
        ):
            for binding in host._runtime_content_bundle.battle_shock_hook_registry.bindings:
                rule = binding.batch_source_validator
                if not isinstance(rule, AttackTargetTest):
                    continue
                attacker, targets = selection(record)
                bearer = rule.bearer(state, targets, intent_actor(record))
                if bearer is None:
                    continue
                phase, active = state.current_battle_phase, state.active_player_id
                if phase is None or active is None:
                    raise GameLifecycleError("Target test requires a current phase.")
                observe_batch(
                    host.decision_controller,
                    BattleShockBatch(
                        game_id=state.game_id,
                        battle_round=state.battle_round,
                        active_player_id=active,
                        player_id=bearer[2],
                        phase=phase,
                        hook_id=rule.hook,
                        source_id=rule.source,
                        occurrence_id=record.request.request_id,
                        reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
                        target_unit_ids=(attacker,),
                        phase_start_shocked_ids=tuple(sorted(state.battle_shocked_unit_ids)),
                    ),
                )
                return host.advance_until_decision_or_terminal()
    return host._decision_dispatch_registry.handler_for(kind).applier(record, record.result)


def continue_attack(host: GameLifecycle) -> LifecycleStatus | None:
    decisions = host.decision_controller
    tail = decisions.event_log.newest_first()
    completed = next(tail, None)
    if completed is None or completed.event_type != "battle_shock_batch_completed":
        return None
    outcome = next(tail, None)
    if outcome is None or outcome.event_type != RESOLVED:
        return None
    data = outcome.payload
    if (
        not isinstance(data, dict)
        or not isinstance(completed.payload, dict)
        or completed.payload.get("batch_event_id") != data.get("batch_event_id")
    ):
        raise GameLifecycleError("Target test continuation lost its batch.")
    request_id = data.get("request_id")
    if not isinstance(request_id, str):
        raise GameLifecycleError("Target test lacks an attack intent.")
    record = _intent(decisions.records, request_id)
    if data.get("result_id") != record.result.result_id or type(data.get("passed")) is not bool:
        raise GameLifecycleError("Target test continuation drifted.")
    decisions.event_log.append(
        "attack_target_test_continued",
        {"request_id": request_id, "resolution_event_id": outcome.event_id},
    )
    if not data["passed"]:
        if (
            record.request.decision_type == SUBMIT_SHOOTING_DECLARATION_DECISION_TYPE
            and host._require_state().out_of_phase_shooting_state is not None
        ):
            status = _resume_reaction(host)
            if host._result_resolves_active_reaction_frame(record.result):
                return host._continue_or_resolve_out_of_phase_reaction(
                    result=record.result, status=status
                )
            return status
        return None
    handler = host._decision_dispatch_registry.handler_for(record.request.decision_type)
    return handler.applier(record, record.result)


def validate_replacement_origin(record: DecisionRecord, events: tuple[EventRecord, ...]) -> None:
    if record.request.decision_type != SELECT_TARGET_REPLACEMENT_DECISION_TYPE:
        return
    current = TargetReplacementContext.from_payload(record.request.payload)
    if current.actor_id != intent_actor(record) or not current.selection_id.startswith("weapons:"):
        raise GameLifecycleError("Target test requires an attack replacement.")
    for event in reversed(events):
        data = event.payload
        if not isinstance(data, dict):
            continue
        if event.event_type == "melee_declaration_accepted":
            if data.get("attack_sequence_id") == current.action_id:
                melee = melee_declaration_proposal_from_payload(data["proposal"])
                if (
                    melee.unit_instance_id == current.source_unit_instance_id
                    and melee.player_id == current.actor_id
                ):
                    return
        elif event.event_type in (
            "shooting_declaration_accepted",
            "out_of_phase_shooting_declaration_accepted",
        ):
            ordinary = event.event_type == "shooting_declaration_accepted"
            identity = (
                "attack-sequence:" + str(data.get("result_id"))
                if ordinary
                else data.get("attack_sequence_id")
            )
            player = data.get("active_player_id" if ordinary else "player_id")
            if (
                identity == current.action_id
                and data.get("unit_instance_id") == current.source_unit_instance_id
                and player == current.actor_id
            ):
                return
    raise GameLifecycleError("Attack replacement lacks an accepted source sequence.")


def _resume_reaction(host: GameLifecycle) -> LifecycleStatus:
    """Keep the original source, eligibility, Snap restriction and prior grants."""
    from warhammer40k_core.engine.phases.shooting_model import ShootingUnitSelection
    from warhammer40k_core.engine.phases.shooting_unit_selection import (
        _continue_out_of_phase_after_shooting_unit_grants,
    )

    state = host._require_state()
    out = state.out_of_phase_shooting_state
    if out is None:
        raise GameLifecycleError("Attack target test lost its reactive shooter.")
    handler = host._shooting_phase_handler
    status = _continue_out_of_phase_after_shooting_unit_grants(
        state=state,
        decisions=host.decision_controller,
        selection=ShootingUnitSelection(
            out.player_id,
            out.battle_round,
            out.selected_unit_instance_id,
            out.source_decision_request_id,
            out.source_decision_result_id,
        ),
        runtime_modifier_registry=handler.runtime_modifier_registry,
        completion_hooks=handler.attack_sequence_completed_hooks,
        ruleset_descriptor=handler.ruleset_descriptor,
        army_catalog=handler.army_catalog,
        shooting_target_restriction_hooks=handler.shooting_target_restriction_hooks,
        reaction_effect_ids=out.grant_effect_ids,
    )
    if status is None:
        raise GameLifecycleError("Attack target test cannot resume the reactive declaration.")
    return status
