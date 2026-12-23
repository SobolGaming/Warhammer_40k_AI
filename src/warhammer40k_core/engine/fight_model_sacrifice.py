"""Optional ordered model sacrifices on selection to fight, before declaring attacks."""

from __future__ import annotations

from typing import cast

from warhammer40k_core.core.dice import (
    DiceExpression,
    DiceRollResult,
    DiceRollSpec,
)
from warhammer40k_core.engine.ability_damage_context import ability_damage_source_context
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
    continue_mortal_wound_application,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionRequest, parameterized_decision_option
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import (
    EventRecord,
    JsonValue,
    canonical_json,
    validate_json_value,
)
from warhammer40k_core.engine.fight_order_records import FightActivationSelection
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FIGHT_MODEL_SACRIFICE_PROPOSAL_KIND as KIND,
)
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    SUBMIT_FIGHT_MODEL_SACRIFICE_DECISION_TYPE as DECISION,
)
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FightModelSacrifice,
    FightUnitSelectedGrantRegistry,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import resolve_mortal_wound_decision
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

_ROLL = KIND + "_rolled"
_DESTROYED = KIND + "_destroyed"
_DAMAGE = KIND + "_damage"
_DONE = KIND + "_completed"


def _obj(data: JsonValue) -> dict[str, JsonValue]:
    if not isinstance(data, dict):
        raise GameLifecycleError("Fight sacrifice requires an object.")
    return data


def _text(data: dict[str, JsonValue], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise GameLifecycleError(f"Invalid sacrifice {key}.")
    return value


def _ids(data: dict[str, JsonValue], key: str) -> tuple[str, ...]:
    value = data.get(key)
    if not isinstance(value, list) or any(not isinstance(x, str) or not x for x in value):
        raise GameLifecycleError(f"Invalid sacrifice {key}.")
    ids = tuple(cast(list[str], value))
    if len(set(ids)) != len(ids):
        raise GameLifecycleError("Duplicate sacrifice selection.")
    return ids


def _choice(request: DecisionRequest, result: DecisionResult) -> tuple[str | None, tuple[str, ...]]:
    result.validate_for_request(request)
    data = _obj(result.payload)
    grant = _obj(request.payload)
    if (
        set(data)
        != {"proposal_kind", "proposal_request_id", "target_unit_instance_id", "model_instance_ids"}
        or data["proposal_kind"] != KIND
        or data["proposal_request_id"] != request.request_id
    ):
        raise GameLifecycleError("Invalid sacrifice proposal identity.")
    ids = _ids(data, "model_instance_ids")
    target = data["target_unit_instance_id"]
    if target is None and not ids:
        return None, ()
    if (
        not isinstance(target, str)
        or target not in _ids(grant, "eligible_target_unit_instance_ids")
        or not ids
        or not set(ids) <= set(_ids(grant, "eligible_model_instance_ids"))
    ):
        raise GameLifecycleError("Ineligible sacrifice choice.")
    return target, ids


def _offer(
    state: GameState, rule: FightModelSacrifice, a: FightActivationSelection
) -> dict[str, JsonValue] | None:
    fight = state.fight_phase_state
    if (
        fight is None
        or state.current_battle_phase is not BattlePhase.FIGHT
        or a.additional_model_instance_id is not None
        or fight.overrun_pile_in_is_completed(activation_result_id=a.result_id)
    ):
        return None
    root = rules_unit_view_by_id(state=state, unit_instance_id=a.unit_instance_id)
    if (
        root.unit_instance_id != a.unit_instance_id
        or root.owner_player_id != a.player_id
        or state.battlefield_state is None
    ):
        return None
    eligible: list[JsonValue] = []
    for component in root.rules_present_components:
        unit = component.unit
        if (
            unit.datasheet_id != rule.datasheet_id
            or rule.sheet_source_id not in unit.datasheet_source_ids
            or rule.descriptor not in unit.datasheet_abilities
        ):
            continue
        active = active_ability_model_ids_for_unit(state=state, unit=unit)
        eligible.extend(
            m.model_instance_id
            for m in unit.own_models
            if m.is_alive
            and m.model_instance_id in active
            and m.model_profile_id == rule.profile_id
            and rule.materialization_id in m.source_ids
            and state.battlefield_state.model_placement_or_none(m.model_instance_id) is not None
        )
    if not eligible:
        return None
    targets = current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=a.unit_instance_id
    )
    if not targets:
        return None
    return {
        "submission_kind": "parameterized",
        "proposal_kind": KIND,
        "active_player_id": state.active_player_id,
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "player_id": a.player_id,
        "source_phase": BattlePhase.FIGHT.value,
        "source_rule_id": rule.source.source_rule_id,
        "activation_request_id": a.request_id,
        "activation_result_id": a.result_id,
        "unit_instance_id": a.unit_instance_id,
        "eligible_model_instance_ids": eligible,
        "eligible_target_unit_instance_ids": list(targets),
        "success_threshold": rule.threshold,
    }


def _request(key: str, data: dict[str, JsonValue]) -> DecisionRequest:
    return DecisionRequest(
        key, DECISION, _text(data, "player_id"), data, (parameterized_decision_option(),)
    )


def _records(
    decisions: DecisionController, a: FightActivationSelection
) -> tuple[DecisionRecord, ...]:
    return tuple(
        r
        for r in decisions.records
        if r.request.decision_type == DECISION
        and _obj(r.request.payload).get("activation_request_id") == a.request_id
        and _obj(r.request.payload).get("activation_result_id") == a.result_id
    )


def _rule(
    registry: FightUnitSelectedGrantRegistry, request: DecisionRequest
) -> FightModelSacrifice:
    matched = [
        r
        for r in registry.sacrifices()
        if r.source.source_rule_id == _text(_obj(request.payload), "source_rule_id")
    ]
    if len(matched) != 1:
        raise GameLifecycleError("Unknown fight sacrifice grant.")
    return matched[0]


def _validate_offer(
    state: GameState,
    decisions: DecisionController,
    registry: FightUnitSelectedGrantRegistry,
    request: DecisionRequest,
) -> None:
    fight = state.fight_phase_state
    if fight is None or (a := fight.active_activation) is None or _records(decisions, a):
        raise GameLifecycleError("No open sacrifice activation.")
    data = _offer(state, _rule(registry, request), a)
    if data is None or canonical_json(
        _request(request.request_id, data).to_payload()
    ) != canonical_json(request.to_payload()):
        raise GameLifecycleError("Fight sacrifice offer drift.")


def validate_submission(
    state: GameState,
    decisions: DecisionController,
    registry: FightUnitSelectedGrantRegistry,
    request: DecisionRequest,
    result: DecisionResult,
) -> None:
    _validate_offer(state, decisions, registry, request)
    _choice(request, result)


def _rows(decisions: DecisionController, qid: str) -> list[EventRecord]:
    return [
        ev
        for ev in decisions.event_log.records
        if ev.event_type in {_ROLL, _DESTROYED, _DAMAGE, _DONE}
        and _obj(ev.payload).get("request_id") == qid
    ]


def _complete(ctx: MortalWoundApplicationCompletionContext) -> LifecycleStatus | None:
    data = _obj(ctx.progress.source_context)
    rows = _rows(ctx.decisions, _text(data, "request_id"))
    if (
        not rows
        or rows[-1].event_type != _DESTROYED
        or canonical_json(_without_death(rows[-1])) != canonical_json(data)
        or ctx.progress.target_unit_instance_id != data.get("target_unit_instance_id")
        or ctx.progress.mortal_wounds != 1
    ):
        raise GameLifecycleError("Fight sacrifice allocation source drift.")
    ctx.decisions.event_log.append(
        _DAMAGE, {**data, "application": validate_json_value(ctx.application.to_payload())}
    )
    return None


def _without_death(event: EventRecord) -> dict[str, JsonValue]:
    data = _obj(event.payload).copy()
    _text(data, "model_destroyed_event_id")
    del data["model_destroyed_event_id"]
    return data


def _route(
    state: GameState, decisions: DecisionController, routed: MortalWoundRoutingResult
) -> LifecycleStatus | None:
    if routed.request is not None:
        decisions.request_decision(routed.request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage, decision_request=routed.request
        )
    if routed.application is None:
        raise GameLifecycleError("Fight sacrifice has no mortal wound resolution.")
    return _complete(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )


def _resume(ctx: MortalWoundFeelNoPainContinuationContext) -> LifecycleStatus | None:
    return _route(
        ctx.state,
        ctx.decisions,
        resolve_mortal_wound_decision(
            state=ctx.state,
            decisions=ctx.decisions,
            request=ctx.request,
            result=ctx.result,
            next_request_id=ctx.state.next_decision_request_id(),
            dice_manager=ctx.dice_manager,
        ),
    )


def damage_continuation(source_id: str) -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=KIND + ":" + source_id + ":damage",
        source_id=source_id,
        source_kind=KIND + ":" + source_id,
        handler=_resume,
        completion_handler=_complete,
    )


def _spec(rule: FightModelSacrifice, actor: str) -> DiceRollSpec:
    return DiceRollSpec(
        expression=DiceExpression(quantity=1, sides=6),
        reason=rule.descriptor.name,
        roll_type=KIND,
        actor_id=actor,
    )


def _outcome(
    rule: FightModelSacrifice, record: DecisionRecord, mid: str, index: int, die: DiceRollResult
) -> dict[str, JsonValue]:
    p = _obj(record.request.payload)
    return ability_damage_source_context(
        source=rule.source,
        source_context={
            "source_kind": KIND + ":" + rule.source.source_rule_id,
            "source_rule_id": rule.source.source_rule_id,
            "request_id": record.request.request_id,
            "result_id": record.result.result_id,
            "activation_request_id": p["activation_request_id"],
            "activation_result_id": p["activation_result_id"],
            "player_id": record.request.actor_id,
            "source_rules_unit_instance_id": p["unit_instance_id"],
            "source_model_instance_id": mid,
            "target_unit_instance_id": _obj(record.result.payload)["target_unit_instance_id"],
            "model_index": index,
            "roll_id": die.roll_id,
            "d6": die.total,
            "success_threshold": rule.threshold,
            "successful": die.total >= rule.threshold,
        },
    )


def _destroy(
    state: GameState,
    decisions: DecisionController,
    a: FightActivationSelection,
    row: dict[str, JsonValue],
    key: str,
) -> LifecycleStatus | None:
    mid = _text(row, "source_model_instance_id")
    source = _text(row, "source_rule_id")
    rid = _text(row, "result_id")
    if state.active_player_id is None:
        raise GameLifecycleError("Fight sacrifice requires active player.")
    state.record_persisting_effect(
        PersistingEffect(
            effect_id=key,
            source_rule_id=source,
            owner_player_id=a.player_id,
            target_unit_instance_ids=(a.unit_instance_id,),
            started_battle_round=state.battle_round,
            started_phase=BattlePhase.FIGHT,
            expiration=EffectExpiration.end_phase(
                battle_round=state.battle_round,
                phase=BattlePhase.FIGHT,
                player_id=state.active_player_id,
            ),
            effect_payload={
                "effect_kind": KIND,
                "model_instance_id": mid,
                "source_decision_result_id": rid,
            },
        )
    )
    return destroy_model_with_rule_reactions(
        state=state,
        decisions=decisions,
        model_instance_id=mid,
        rules_unit_instance_id=a.unit_instance_id,
        destroying_player_id=a.player_id,
        source_rule_id=source,
        source_effect_ids=(key,),
        source_phase=BattlePhase.FIGHT,
        source_step=KIND,
        source_result_id=rid,
        completion_event_type=_DESTROYED,
        completion_event_payload=row,
        source_rules_unit_instance_id=a.unit_instance_id,
        source_model_instance_id=mid,
    ).status


def _damage(
    state: GameState,
    decisions: DecisionController,
    a: FightActivationSelection,
    row: dict[str, JsonValue],
    key: str,
) -> LifecycleStatus | None:
    uid = _text(row, "target_unit_instance_id")
    enemy = rules_unit_view_by_id(state=state, unit_instance_id=uid)
    if enemy.owner_player_id == a.player_id or enemy.unit_instance_id != uid:
        raise GameLifecycleError("Fight sacrifice enemy drift.")
    if not enemy.alive_models():
        decisions.event_log.append(_DAMAGE, {**row, "application": None})
        return None
    progress = MortalWoundApplicationProgress.start(
        application_id=key,
        source_rule_id=_text(row, "source_rule_id"),
        source_context=row,
        target_unit_instance_id=uid,
        defender_player_id=enemy.owner_player_id,
        mortal_wounds=1,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=a.player_id,
            source_rules_unit_instance_id=a.unit_instance_id,
            source_model_instance_id=_text(row, "source_model_instance_id"),
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.FIGHT,
            source_step=KIND,
        ),
    )
    return _route(
        state,
        decisions,
        continue_mortal_wound_application(
            state=state,
            decisions=decisions,
            request_id=state.next_decision_request_id(),
            progress=progress,
            dice_manager=DiceRollManager(state.private_rng_seed, event_log=decisions.event_log),
        ),
    )


def _completion(r: DecisionRecord) -> dict[str, JsonValue]:
    return {
        "request_id": r.request.request_id,
        "result_id": r.result.result_id,
        **_obj(r.result.payload),
    }


def sacrifice_in_progress(
    state: GameState, decisions: DecisionController, registry: FightUnitSelectedGrantRegistry
) -> bool:
    """Keep an accepted commitment ahead of unrelated core ability choices."""
    fight = state.fight_phase_state
    if fight is None or fight.active_activation is None or not registry.sacrifices():
        return False
    records = _records(decisions, fight.active_activation)
    if not records:
        return False
    if len(records) != 1:
        raise GameLifecycleError("Multiple sacrifice commitments on one activation.")
    rows = _rows(decisions, records[0].request.request_id)
    return not rows or rows[-1].event_type != _DONE


def advance_sacrifice(
    state: GameState,
    decisions: DecisionController,
    registry: FightUnitSelectedGrantRegistry,
    a: FightActivationSelection,
) -> LifecycleStatus | None:
    rules = registry.sacrifices()
    if not rules:
        return None
    records = _records(decisions, a)
    if not records:
        offers = [data for rule in rules if (data := _offer(state, rule, a)) is not None]
        if not offers:
            return None
        if len(offers) != 1:
            raise GameLifecycleError("Competing sacrifice grants require explicit ordering.")
        request = decisions.request_decision(_request(state.next_decision_request_id(), offers[0]))
        return LifecycleStatus.waiting_for_decision(stage=state.stage, decision_request=request)
    if len(records) != 1:
        raise GameLifecycleError("Multiple sacrifice commitments on one activation.")
    record = records[0]
    rule = _rule(registry, record.request)
    _, ids = _choice(record.request, record.result)
    qid = record.request.request_id
    rows = _rows(decisions, qid)
    if rows and rows[-1].event_type == _DONE:
        return None
    # Completed applications and failed dice consume a committed model exactly once.
    index = sum(
        e.event_type == _DAMAGE
        or (e.event_type == _ROLL and _obj(e.payload)["successful"] is False)
        for e in rows
    )
    for i in range(index, len(ids)):
        key = f"{KIND}:{qid}:{i}"
        if i == index and rows and rows[-1].event_type == _DESTROYED:
            row = _without_death(rows[-1])
        else:
            result = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log).roll(
                _spec(rule, a.player_id)
            )
            row = _outcome(rule, record, ids[i], i, result.original_result)
            decisions.event_log.append(_ROLL, row)
            if not row["successful"]:
                continue
            status = _destroy(state, decisions, a, row, key)
            if status is not None:
                return status
        status = _damage(state, decisions, a, row, key)
        if status is not None:
            return status
    decisions.event_log.append(_DONE, _completion(record))
    return None


def _historical_offer(
    state: GameState,
    decisions: DecisionController,
    index: int,
    request: DecisionRequest,
    rule: FightModelSacrifice,
) -> None:
    from warhammer40k_core.engine.battlefield_state import (
        ModelPlacement,
        geometry_model_for_placement,
    )
    from warhammer40k_core.engine.physical_engagement import geometry_models_are_physically_engaged
    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        physical_model_authority_before_event,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_from_armies
    from warhammer40k_core.geometry.volume import Model

    actors = tuple(state.army_definitions)
    data = _obj(request.payload)
    unit_id = _text(data, "unit_instance_id")
    player = _text(data, "player_id")
    placement = {
        p.model_instance_id: p
        for p in physical_model_authority_before_event(
            state=state,
            event_records=decisions.event_log.records,
            decision_records=decisions.records,
            event_index=index,
        )
        if p.presence in {"battlefield", "retained_destroyed"}
    }
    friendly: list[Model] = []
    enemy: dict[str, list[Model]] = {}
    models: list[str] = []
    for army in actors:
        for unit in army.units:
            root = rules_unit_view_from_armies(
                armies=actors, unit_instance_id=unit.unit_instance_id
            )
            if army.player_id == player and root.unit_instance_id != unit_id:
                continue
            for m in unit.own_models:
                row = placement.get(m.model_instance_id)
                if row is None or row.pose is None:
                    continue
                shape = geometry_model_for_placement(
                    model=m,
                    placement=ModelPlacement(
                        army_id=army.army_id,
                        player_id=army.player_id,
                        unit_instance_id=unit.unit_instance_id,
                        model_instance_id=m.model_instance_id,
                        pose=row.pose,
                        split_origin=unit.split_origin,
                    ),
                )
                if army.player_id != player:
                    enemy.setdefault(root.unit_instance_id, []).append(shape)
                    continue
                friendly.append(shape)
                if (
                    row.presence == "battlefield"
                    and unit.datasheet_id == rule.datasheet_id
                    and rule.sheet_source_id in unit.datasheet_source_ids
                    and rule.descriptor in unit.datasheet_abilities
                    and m.model_profile_id == rule.profile_id
                    and rule.materialization_id in m.source_ids
                ):
                    models.append(m.model_instance_id)
    targets = sorted(
        uid
        for uid, shapes in enemy.items()
        if geometry_models_are_physically_engaged(
            first_models=tuple(friendly),
            second_models=tuple(shapes),
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
        )
    )
    if (
        not models
        or not targets
        or models != data.get("eligible_model_instance_ids")
        or targets != data.get("eligible_target_unit_instance_ids")
    ):
        raise GameLifecycleError("Fight sacrifice physical offer drift.")


def _history_activation(
    state: GameState,
    decisions: DecisionController,
    index: int,
    request: DecisionRequest,
    rule: FightModelSacrifice,
) -> None:
    data = _obj(request.payload)
    from warhammer40k_core.engine.active_player_boundary_history import (
        active_player_authority_before_event,
    )
    from warhammer40k_core.engine.fight_order import (
        FIGHT_ACTIVATION_DECISION_TYPE,
        FIGHT_INTERRUPT_DECISION_TYPE,
        current_fight_activation_selection_from_payload,
        fight_interrupt_request_from_payload,
    )

    activation = None
    interrupted = False
    for event in reversed(decisions.event_log.records[:index]):
        if event.event_type in {
            "fight_activation_completed",
            "overrun_pile_in_requested",
            "overrun_pile_in_not_available",
            "melee_declaration_requested",
            "melee_declaration_accepted",
        }:
            break
        if event.event_type in {"fight_activation_selected", "fight_interrupt_activation_selected"}:
            interrupted = event.event_type == "fight_interrupt_activation_selected"
            activation = _obj(_obj(event.payload).get("activation_selection"))
            break
    if activation is None:
        raise GameLifecycleError("Fight sacrifice missing activation.")
    a = activation
    selects = [
        r
        for r in decisions.records
        if r.request.request_id == a.get("request_id")
        and r.result.result_id == a.get("result_id")
        and r.request.actor_id == a.get("player_id")
    ]
    if len(selects) != 1:
        raise GameLifecycleError("Fight sacrifice selection record drift.")
    selection = selects[0].request
    expected_decision = (
        FIGHT_INTERRUPT_DECISION_TYPE if interrupted else FIGHT_ACTIVATION_DECISION_TYPE
    )
    if selection.decision_type != expected_decision:
        raise GameLifecycleError("Fight sacrifice activation family drift.")
    restored = current_fight_activation_selection_from_payload(
        result_payload=selects[0].result.payload,
        request_id=selection.request_id,
        result_id=selects[0].result.result_id,
        interrupt_id=(
            fight_interrupt_request_from_payload(selects[0].result.payload).interrupt_id
            if interrupted
            else None
        ),
    )
    if canonical_json(restored.to_payload()) != canonical_json(a):
        raise GameLifecycleError("Fight sacrifice selected unit drift.")
    if not interrupted:
        player = _text(_obj(selection.payload), "active_player_id")
    else:
        player = active_player_authority_before_event(
            state=state, decisions=decisions, event_index=index
        ).turn_player_id
    expected: dict[str, JsonValue] = {
        "submission_kind": "parameterized",
        "proposal_kind": KIND,
        "active_player_id": player,
        "game_id": state.game_id,
        "battle_round": a["battle_round"],
        "player_id": a["player_id"],
        "source_phase": BattlePhase.FIGHT.value,
        "source_rule_id": rule.source.source_rule_id,
        "activation_request_id": a["request_id"],
        "activation_result_id": a["result_id"],
        "unit_instance_id": a["unit_instance_id"],
        "eligible_model_instance_ids": data.get("eligible_model_instance_ids"),
        "eligible_target_unit_instance_ids": data.get("eligible_target_unit_instance_ids"),
        "success_threshold": rule.threshold,
    }
    if a.get("additional_model_instance_id") is not None or canonical_json(
        _request(request.request_id, expected).to_payload()
    ) != canonical_json(request.to_payload()):
        raise GameLifecycleError("Fight sacrifice activation provenance drift.")
    _historical_offer(state, decisions, index, request, rule)


def _evidence(
    state: GameState,
    decisions: DecisionController,
    record: DecisionRecord,
    rule: FightModelSacrifice,
    record_index: int,
    stages: list[int],
) -> None:
    from warhammer40k_core.core.dice import DiceRollResultPayload
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        completion_events_for_authority,
        mortal_wound_application_authority_inventory,
    )
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        is_mortal_wound_resolution_request,
        mortal_wound_resolution_progress,
    )
    from warhammer40k_core.engine.rule_model_destruction import (
        is_rule_model_destruction_reaction_request,
    )

    events = decisions.event_log.records
    p = _obj(record.request.payload)
    actor = _text(p, "player_id")
    target, ids = _choice(record.request, record.result)
    cursor = 0
    previous = record_index

    def take(kind: str) -> int:
        nonlocal cursor, previous
        if (
            cursor >= len(stages)
            or stages[cursor] <= previous
            or events[stages[cursor]].event_type != kind
        ):
            raise GameLifecycleError("Fight sacrifice progress drift.")
        previous = stages[cursor]
        cursor += 1
        return previous

    for index, mid in enumerate(ids):
        i = take(_ROLL)
        prev = events[i - 1]
        if prev.event_type != "dice_rolled" or not isinstance(prev.payload, dict):
            raise GameLifecycleError("Missing sacrifice die.")
        die = DiceRollResult.from_payload(cast(DiceRollResultPayload, prev.payload))
        row = _outcome(rule, record, mid, index, die)
        if die.spec != _spec(rule, actor) or canonical_json(events[i].payload) != canonical_json(
            row
        ):
            raise GameLifecycleError("Fight sacrifice rolled evidence drift.")
        if not row["successful"]:
            continue
        if cursor == len(stages) and any(
            is_rule_model_destruction_reaction_request(q)
            and canonical_json(
                _obj(_obj(q.payload).get("destruction_context")).get("completion_event_payload")
            )
            == canonical_json(row)
            for q in decisions.queue.pending_requests
        ):
            return
        j = take(_DESTROYED)
        death_id = _text(_obj(events[j].payload), "model_destroyed_event_id")
        if canonical_json(_without_death(events[j])) != canonical_json(row) or not any(
            e.event_id == death_id
            and e.event_type == "model_destroyed"
            and _obj(e.payload).get("model_instance_id") == mid
            for e in events[i + 1 : j]
        ):
            raise GameLifecycleError("Fight sacrifice destruction provenance drift.")
        key = f"{KIND}:{record.request.request_id}:{index}"
        if cursor == len(stages) and any(
            is_mortal_wound_resolution_request(q)
            and (progress := mortal_wound_resolution_progress(q)).application_id == key
            and canonical_json(progress.source_context) == canonical_json(row)
            for q in decisions.queue.pending_requests
        ):
            return
        k = take(_DAMAGE)
        packet = _obj(events[k].payload)
        application = packet.get("application")
        if canonical_json(packet) != canonical_json({**row, "application": application}):
            raise GameLifecycleError("Fight sacrifice damage identity drift.")
        pair = mortal_wound_application_authority_inventory(
            event_records=events, game_id=state.game_id
        ).get(key)
        if application is None:
            from warhammer40k_core.engine.fight_model_authority_history import (
                battle_rules_unit_model_ids_before_event,
                build_model_authority_timeline,
            )

            timeline = build_model_authority_timeline(
                state=state, event_records=events, decision_records=decisions.records
            )
            if (
                pair is not None
                or target is None
                or any(
                    timeline.has_living_model_before_event(model_instance_id=mid, event_index=k)
                    for mid in battle_rules_unit_model_ids_before_event(
                        state=state, event_records=events, unit_instance_id=target, event_index=k
                    )
                )
            ):
                raise GameLifecycleError("Sacrifice skipped a live target.")
            continue
        if (
            pair is None
            or pair[0] not in events[j + 1 : k]
            or canonical_json(pair[1].source_context) != canonical_json(row)
            or pair[1].target_unit_instance_id != target
            or pair[1].mortal_wounds != 1
        ):
            raise GameLifecycleError("Fight sacrifice damage authority drift.")
        ends = completion_events_for_authority(authority=pair[1], event_records=events[j + 1 : k])
        if len(ends) != 1 or canonical_json(
            _obj(ends[0].payload).get("application")
        ) != canonical_json(application):
            raise GameLifecycleError("Fight sacrifice allocation result drift.")
    completed = events[take(_DONE)]
    if cursor != len(stages) or canonical_json(completed.payload) != canonical_json(
        _completion(record)
    ):
        raise GameLifecycleError("Fight sacrifice completion drift.")


def validate_history(
    state: GameState, decisions: DecisionController, registry: FightUnitSelectedGrantRegistry
) -> None:
    events = decisions.event_log.records
    stages: dict[str, list[int]] = {}
    offers: dict[str, int] = {}
    commits: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()
    for i, event in enumerate(events):
        if event.event_type in {_ROLL, _DESTROYED, _DAMAGE, _DONE}:
            stages.setdefault(_text(_obj(event.payload), "request_id"), []).append(i)
        elif event.event_type in {"decision_requested", "decision_recorded"}:
            data = _obj(event.payload)
            grant = data if event.event_type == "decision_requested" else _obj(data.get("request"))
            if grant.get("decision_type") != DECISION:
                continue
            qid = _text(grant, "request_id")
            table = offers if event.event_type == "decision_requested" else commits
            if qid in table:
                raise GameLifecycleError("Duplicate sacrifice decision evidence.")
            table[qid] = i
    for request in decisions.queue.pending_requests:
        if request.decision_type == DECISION:
            _validate_offer(state, decisions, registry, request)
            entry = offers.pop(request.request_id, None)
            if entry is None or canonical_json(events[entry].payload) != canonical_json(
                request.to_payload()
            ):
                raise GameLifecycleError("Fight sacrifice pending offer drift.")
    for record in decisions.records:
        if record.request.decision_type != DECISION:
            continue
        request = record.request
        key = request.request_id
        opened = offers.pop(key, None)
        committed = commits.pop(key, None)
        data = _obj(request.payload)
        anchor = (_text(data, "activation_request_id"), _text(data, "activation_result_id"))
        if (
            anchor in seen
            or opened is None
            or committed is None
            or opened >= committed
            or canonical_json(events[opened].payload) != canonical_json(request.to_payload())
            or canonical_json(events[committed].payload) != canonical_json(record.to_payload())
        ):
            raise GameLifecycleError("Sacrifice record lost its activation or offer.")
        seen.add(anchor)
        rule = _rule(registry, request)
        _history_activation(state, decisions, opened, request, rule)
        _evidence(state, decisions, record, rule, committed, stages.pop(key, []))
    if offers or commits or stages:
        raise GameLifecycleError("Orphan fight sacrifice evidence.")
