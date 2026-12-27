"""Mandatory end-of-Movement damage tables with one roll per enemy rules unit."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
from typing import Literal, cast

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.dice import (
    D3RollResult,
    DiceExpression,
    DiceRollResult,
    DiceRollResultPayload,
    DiceRollSpec,
)
from warhammer40k_core.engine.ability_damage_context import ability_damage_source_context
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
    continue_mortal_wound_application,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import (
    EventRecord,
    JsonValue,
    canonical_json,
    validate_json_value,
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
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
    rules_unit_view_from_armies,
)
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndHookBinding, TurnEndRequestContext
from warhammer40k_core.rules.ability_damage_source import AbilityDamageSource

_KIND = "movement_area_damage"
_ROLLED = _KIND + "_rolled"
_DONE = _KIND + "_resolved"
AREA_DAMAGE_EVENTS = (_ROLLED, _DONE)
AREA_DAMAGE_HOOK_PREFIX = _KIND + ":"


def _text(data: dict[str, JsonValue], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise GameLifecycleError(f"Missing movement area damage {key}.")
    return value


@dataclass(frozen=True, slots=True)
class MovementEndAreaDamage:
    datasheet_id: str
    sheet_source_id: str
    profile_id: str
    descriptor: DatasheetAbilityDescriptor
    source: AbilityDamageSource
    radius: int
    outcomes: tuple[int | Literal["D3", "D6"], ...]

    def __post_init__(self) -> None:
        if (
            self.descriptor.source_id != self.source.source_rule_id
            or type(self.radius) is not int
            or self.radius <= 0
            or len(self.outcomes) != 6
            or any(not ((type(v) is int and v >= 0) or v in ("D3", "D6")) for v in self.outcomes)
        ):
            raise GameLifecycleError("Movement area damage descriptor drift.")

    @property
    def kind(self) -> str:
        return AREA_DAMAGE_HOOK_PREFIX + self.source.source_rule_id

    def binding(self) -> TurnEndHookBinding:
        return TurnEndHookBinding(
            hook_id=self.kind,
            source_id=self.source.source_rule_id,
            trigger_kind=TimingTriggerKind.END_PHASE,
            candidate_handler=self._discover,
            history_validator=self._history,
        )

    def continuation(self) -> MortalWoundFeelNoPainContinuationHookBinding:
        return MortalWoundFeelNoPainContinuationHookBinding(
            hook_id=self.kind + ":damage",
            source_id=self.source.source_rule_id,
            source_kind=self.kind,
            handler=self._resume,
            completion_handler=self._complete,
        )

    def _discover(self, ctx: TurnEndRequestContext) -> tuple[TimingRuleCandidate, ...]:
        state = ctx.state
        player = state.active_player_id
        if (
            ctx.completed_phase is not BattlePhase.MOVEMENT
            or player is None
            or state.battlefield_state is None
        ):
            return ()
        army = state.army_definition_for_player(player)
        if army is None:
            return ()
        candidates: list[TimingRuleCandidate] = []
        for unit in army.units:
            if (
                unit.datasheet_id != self.datasheet_id
                or self.sheet_source_id not in unit.datasheet_source_ids
            ):
                continue
            if tuple(
                a for a in unit.datasheet_abilities if a.ability_id == self.descriptor.ability_id
            ) != (self.descriptor,):
                raise GameLifecycleError("Movement area damage source drift.")
            active = active_ability_model_ids_for_unit(state=state, unit=unit)
            for bearer in unit.alive_own_models():
                model = bearer.model_instance_id
                if (
                    bearer.model_profile_id != self.profile_id
                    or model not in active
                    or model not in state.battlefield_state.placed_model_ids()
                ):
                    continue
                occurrence = f"{self.kind}:{state.battle_round}:{player}:{model}"
                if any(
                    ev.event_type == _ROLLED
                    and isinstance(ev.payload, dict)
                    and ev.payload.get("occurrence_id") == occurrence
                    for ev in ctx.decisions.event_log.records
                ):
                    continue
                root = rules_unit_view_by_id(
                    state=state, unit_instance_id=unit.unit_instance_id
                ).unit_instance_id
                targets = sorted(
                    u.unit_instance_id
                    for u in placed_alive_rules_unit_views(state=state)
                    if u.owner_player_id != player
                    and rules_units_within(
                        state,
                        root,
                        u.unit_instance_id,
                        self.radius,
                        attacker_model_instance_id=model,
                    )
                )
                if not targets:
                    continue
                data = ability_damage_source_context(
                    source=self.source,
                    source_context={
                        "source_kind": self.kind,
                        "source_rule_id": self.source.source_rule_id,
                        "occurrence_id": occurrence,
                        "battle_round": state.battle_round,
                        "player_id": player,
                        "phase": BattlePhase.MOVEMENT.value,
                        "source_model_instance_id": model,
                        "source_rules_unit_instance_id": root,
                        "targets": list(targets),
                    },
                )
                candidates.append(
                    TimingRuleCandidate(
                        participant=SequencingParticipant(
                            participant_id=occurrence,
                            player_id=player,
                            source_rule_id=self.source.source_rule_id,
                            requirement=SequencingRequirement.MANDATORY,
                            payload={"source_model_instance_id": model},
                        ),
                        activate=partial(self._apply, state, ctx.decisions, data, 0),
                    )
                )
        return tuple(candidates)

    def _apply(
        self,
        state: GameState,
        decisions: DecisionController,
        data: dict[str, JsonValue],
        index: int,
    ) -> LifecycleStatus | None:
        targets = data.get("targets")
        if not isinstance(targets, list):
            raise GameLifecycleError("Movement area damage requires a target snapshot.")
        model = _text(data, "source_model_instance_id")
        player = _text(data, "player_id")
        for i in range(index, len(targets)):
            uid = targets[i]
            if not isinstance(uid, str):
                raise GameLifecycleError("Invalid area damage target.")
            target = rules_unit_view_by_id(state=state, unit_instance_id=uid)
            if target.owner_player_id == player or target.unit_instance_id != uid:
                raise GameLifecycleError("Movement area damage target drift.")
            dice = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
            result = dice.roll(
                DiceRollSpec(
                    expression=DiceExpression(quantity=1, sides=6),
                    reason=self.descriptor.name,
                    roll_type=_KIND,
                    actor_id=model,
                )
            )
            face = result.current_total
            outcome = self.outcomes[face - 1]
            damage_roll_id = None
            if outcome == "D3":
                d3 = dice.roll_d3(
                    reason=self.descriptor.name, roll_type=_KIND + "_d3", actor_id=model
                )
                damage_roll_id = d3.source_d6_result.roll_id
                amount = d3.value
            elif outcome == "D6":
                d6 = dice.roll(
                    DiceRollSpec(
                        expression=DiceExpression(quantity=1, sides=6),
                        reason=self.descriptor.name,
                        roll_type=_KIND + "_d6",
                        actor_id=model,
                    )
                )
                damage_roll_id = d6.original_result.roll_id
                amount = d6.current_total
            else:
                amount = outcome
            row: dict[str, JsonValue] = {
                **data,
                "target_index": i,
                "target_unit_instance_id": uid,
                "roll_id": result.original_result.roll_id,
                "d6": face,
                "damage_roll_id": damage_roll_id,
                "mortal_wounds": amount,
            }
            decisions.event_log.append(_ROLLED, row)
            if amount == 0:
                decisions.event_log.append(_DONE, {**row, "application": None})
                continue
            progress = MortalWoundApplicationProgress.start(
                application_id=f"{_text(data, 'occurrence_id')}:{i}",
                source_rule_id=self.source.source_rule_id,
                source_context=row,
                target_unit_instance_id=uid,
                defender_player_id=target.owner_player_id,
                mortal_wounds=amount,
                spill_over=True,
                destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                    state=state,
                    destroying_player_id=player,
                    source_rules_unit_instance_id=_text(data, "source_rules_unit_instance_id"),
                    source_model_instance_id=model,
                    destruction_source_kind=DestructionSourceKind.ABILITY,
                    action_phase=BattlePhase.MOVEMENT,
                    source_step=_KIND,
                ),
            )
            routed = continue_mortal_wound_application(
                state=state,
                decisions=decisions,
                request_id=state.next_decision_request_id(),
                progress=progress,
                dice_manager=dice,
            )
            paused = _route(state, decisions, routed)
            if paused is not None:
                return paused
        return None

    def _targets_before(
        self,
        state: GameState,
        decisions: DecisionController,
        index: int,
        player: str,
        model: str,
        root: str,
    ) -> list[str]:
        from warhammer40k_core.engine.battlefield_state import (
            ModelPlacement,
            geometry_model_for_placement,
        )
        from warhammer40k_core.engine.objective_control_replacement_history import (
            catalog_armies_before_event,
        )
        from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
            physical_model_authority_before_event,
        )
        from warhammer40k_core.engine.shooting_selection_range import target_in_range_model_ids
        from warhammer40k_core.geometry.volume import Model

        # Match the historical poses to the profiles that owned them when the
        # table opened, including any models pruned by a later replacement.
        armies, _ = catalog_armies_before_event(state, decisions.event_log.records, index)
        placed = {
            p.model_instance_id: p
            for p in physical_model_authority_before_event(
                state=state,
                event_records=decisions.event_log.records,
                decision_records=decisions.records,
                event_index=index,
            )
            if p.presence == "battlefield"
        }
        caster = None
        enemy: dict[str, list[Model]] = {}
        for army in armies:
            for unit in army.units:
                view = rules_unit_view_from_armies(
                    armies=armies, unit_instance_id=unit.unit_instance_id
                )
                for m in unit.own_models:
                    mid = m.model_instance_id
                    if army.player_id == player and mid != model:
                        continue
                    row = placed.get(mid)
                    if row is None or row.pose is None:
                        continue
                    shape = geometry_model_for_placement(
                        model=m,
                        placement=ModelPlacement(
                            army_id=army.army_id,
                            player_id=army.player_id,
                            unit_instance_id=unit.unit_instance_id,
                            model_instance_id=mid,
                            pose=row.pose,
                            split_origin=unit.split_origin,
                        ),
                    )
                    if army.player_id != player:
                        enemy.setdefault(view.unit_instance_id, []).append(shape)
                    elif (
                        unit.datasheet_id == self.datasheet_id
                        and self.sheet_source_id in unit.datasheet_source_ids
                        and self.descriptor in unit.datasheet_abilities
                        and m.model_profile_id == self.profile_id
                        and view.unit_instance_id == root
                    ):
                        caster = shape
        if caster is None:
            raise GameLifecycleError("Movement area damage lacks a live source at activation.")
        return sorted(
            uid
            for uid, models in enemy.items()
            if target_in_range_model_ids(
                attacker_models=(caster,), target_models=tuple(models), range_inches=self.radius
            )
        )

    def _dice_authority(
        self, row: dict[str, JsonValue], events: tuple[EventRecord, ...], i: int
    ) -> int:
        actor = _text(row, "source_model_instance_id")
        face = row.get("d6")
        if type(face) is not int or not 1 <= face <= 6 or type(row.get("mortal_wounds")) is not int:
            raise GameLifecycleError("Movement area damage roll value drift.")
        outcome = self.outcomes[face - 1]
        start = i - (3 if outcome == "D3" else 2 if outcome == "D6" else 1)
        if start < 1:
            raise GameLifecycleError("Movement area damage lacks dice.")
        amount = outcome

        def roll(position: int, spec: DiceRollSpec, key: str) -> DiceRollResult:
            ev = events[position]
            if ev.event_type != "dice_rolled" or not isinstance(ev.payload, dict):
                raise GameLifecycleError("Movement area damage missing D6.")
            result = DiceRollResult.from_payload(cast(DiceRollResultPayload, ev.payload))
            if result.spec != spec or result.roll_id != _text(row, key):
                raise GameLifecycleError("Movement area damage D6 source drift.")
            return result

        d6 = DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason=self.descriptor.name,
            roll_type=_KIND,
            actor_id=actor,
        )
        if roll(start, d6, "roll_id").total != face:
            raise GameLifecycleError("Movement area damage D6 drift.")
        if outcome == "D3":
            spec = DiceRollManager.d3_source_spec(
                reason=self.descriptor.name, roll_type=_KIND + "_d3", actor_id=actor
            )
            d3 = D3RollResult.from_source_d6_result(roll(start + 1, spec, "damage_roll_id"))
            if (
                events[i - 1].event_type != "d3_roll_resolved"
                or events[i - 1].payload != d3.to_payload()
            ):
                raise GameLifecycleError("Movement area damage D3 drift.")
            amount = d3.value
        elif outcome == "D6":
            amount = roll(start + 1, replace(d6, roll_type=_KIND + "_d6"), "damage_roll_id").total
        elif row.get("damage_roll_id") is not None:
            raise GameLifecycleError("Movement area damage unexpected die.")
        if row.get("mortal_wounds") != amount:
            raise GameLifecycleError("Movement area damage amount drift.")
        return start

    def _history(self, state: GameState, decisions: DecisionController) -> None:
        from warhammer40k_core.engine.mortal_wound_application_authority import (
            completion_events_for_authority,
            mortal_wound_application_authority_inventory,
        )
        from warhammer40k_core.engine.mortal_wound_model_allocation import (
            is_mortal_wound_resolution_request,
            mortal_wound_resolution_progress,
        )
        from warhammer40k_core.engine.timing_batch_runtime import (
            TIMING_BATCH_EVENT_TYPE,
            timing_batch_from_event,
        )

        records = decisions.event_log.records
        selected: dict[str, int] = {}
        target_rows: dict[str, list[dict[str, JsonValue]]] = {}
        completed: set[str] = set()
        pending: dict[str, dict[str, JsonValue]] = {}
        authorities = None
        roll_indexes: dict[str, int] = {}
        for i, event in enumerate(records):
            data = event.payload
            if (
                event.event_type == TIMING_BATCH_EVENT_TYPE
                and isinstance(data, dict)
                and data.get("transition") in ("selected", "completed")
            ):
                batch = timing_batch_from_event(event)
                pid = (
                    batch.selected_participant_id
                    if data["transition"] == "selected"
                    else batch.completed_participant_ids[-1]
                )
                if pid is None or not any(
                    p.participant_id == pid and p.source_rule_id == self.source.source_rule_id
                    for p in batch.participants
                ):
                    continue
                if data["transition"] == "selected":
                    if pid in selected:
                        raise GameLifecycleError("Duplicate movement area damage activation.")
                    selected[pid] = i
                    target_rows[pid] = []
                elif pid not in selected or pid in completed or pid in pending:
                    raise GameLifecycleError("Movement area damage completion order drift.")
                else:
                    completed.add(pid)
                continue
            if event.event_type not in AREA_DAMAGE_EVENTS:
                continue
            if not isinstance(data, dict):
                raise GameLifecycleError("Malformed movement area damage event.")
            if data.get("source_rule_id") != self.source.source_rule_id:
                continue
            pid = _text(data, "occurrence_id")
            if pid not in selected or pid in completed:
                raise GameLifecycleError("Movement area damage outside its activation.")
            if event.event_type == _DONE:
                rolled = pending.pop(pid, None)
                if rolled is None or canonical_json(data) != canonical_json(
                    {**rolled, "application": data.get("application")}
                ):
                    raise GameLifecycleError("Movement area damage resolution drift.")
                if data["mortal_wounds"] == 0:
                    if data["application"] is not None:
                        raise GameLifecycleError("Unexpected movement area damage application.")
                else:
                    if authorities is None:
                        authorities = mortal_wound_application_authority_inventory(
                            event_records=records, game_id=state.game_id
                        )
                    pair = authorities.get(f"{pid}:{data['target_index']}")
                    if (
                        pair is None
                        or canonical_json(pair[1].source_context) != canonical_json(rolled)
                        or pair[1].target_unit_instance_id != data["target_unit_instance_id"]
                        or pair[1].mortal_wounds != data["mortal_wounds"]
                    ):
                        raise GameLifecycleError("Movement area damage application source drift.")
                    prefix = records[roll_indexes[pid] + 1 : i]
                    if not prefix or prefix[0] != pair[0]:
                        raise GameLifecycleError(
                            "Area damage lacks its immediate mortal-wound start."
                        )
                    ends = completion_events_for_authority(authority=pair[1], event_records=prefix)
                    if (
                        len(ends) != 1
                        or not isinstance(ends[0].payload, dict)
                        or canonical_json(data["application"])
                        != canonical_json(ends[0].payload.get("application"))
                    ):
                        raise GameLifecycleError("Movement area damage result drift.")
                continue
            start = self._dice_authority(data, records, i)
            rows = target_rows[pid]
            targets = data.get("targets")
            if (
                pid in pending
                or type(data.get("target_index")) is not int
                or data.get("target_index") != len(rows)
                or not isinstance(targets, list)
                or len(rows) >= len(targets)
                or data.get("target_unit_instance_id") != targets[len(rows)]
            ):
                raise GameLifecycleError("Movement area damage target order drift.")
            if rows:
                if any(
                    data.get(k) != rows[0][k]
                    for k in (
                        "targets",
                        "player_id",
                        "battle_round",
                        "source_model_instance_id",
                        "source_rules_unit_instance_id",
                    )
                ):
                    raise GameLifecycleError("Movement area damage snapshot drift.")
            else:
                self._opening(state, decisions, selected[pid], data, start)
            if (
                data.get("source_kind") != self.kind
                or data.get("phase") != BattlePhase.MOVEMENT.value
                or data.get("ability_damage_source") != self.source.to_payload()
                or type(data.get("battle_round")) is not int
            ):
                raise GameLifecycleError("Movement area damage classification drift.")
            rows.append(data)
            pending[pid] = data
            roll_indexes[pid] = i
        for pid, rows in target_rows.items():
            if not rows:
                raise GameLifecycleError("Movement area damage activation has no roll.")
            if pid in completed:
                if [r["target_unit_instance_id"] for r in rows] != rows[0]["targets"]:
                    raise GameLifecycleError("Movement area damage lost a target.")
            elif pid not in pending or not any(
                is_mortal_wound_resolution_request(q)
                and canonical_json(mortal_wound_resolution_progress(q).source_context)
                == canonical_json(pending[pid])
                for q in decisions.queue.pending_requests
            ):
                raise GameLifecycleError("Movement area damage lacks its pending request.")

    def _opening(
        self,
        state: GameState,
        decisions: DecisionController,
        index: int,
        row: dict[str, JsonValue],
        start: int,
    ) -> None:
        from warhammer40k_core.engine.timing_batch_runtime import timing_batch_from_event

        records = decisions.event_log.records
        batch = timing_batch_from_event(records[index])
        window = batch.context.timing_window
        model = _text(row, "source_model_instance_id")
        owner = _text(row, "player_id")
        number = row.get("battle_round")
        root = _text(row, "source_rules_unit_instance_id")
        if type(number) is not int or number > state.battle_round:
            raise GameLifecycleError("Movement area damage round drift.")
        pid = f"{self.kind}:{number}:{owner}:{model}"
        expected = SequencingParticipant(
            participant_id=pid,
            player_id=owner,
            source_rule_id=self.source.source_rule_id,
            requirement=SequencingRequirement.MANDATORY,
            payload={"source_model_instance_id": model},
        )
        if (
            start != index + 1
            or expected not in batch.participants
            or batch.selected_participant_id != pid
            or row.get("occurrence_id") != pid
            or batch.context.player_ids != state.player_ids
            or batch.context.active_player_id != owner
            or batch.context.conflict_id != window.window_id
            or window.phase is not BattlePhase.MOVEMENT
            or window.battle_round != number
            or window.active_player_id != owner
            or window.descriptor.trigger_kind is not TimingTriggerKind.END_PHASE
            or window.window_id
            != f"timing-window:{state.game_id}:round-{number:02d}:turn:{owner}:phase:movement:end"
        ):
            raise GameLifecycleError("Movement area damage timing authority drift.")
        before = [
            e.event_type
            for e in records[:index]
            if e.event_type in ("timing_window_opened", "timing_window_resolved")
            and isinstance(e.payload, dict)
            and e.payload.get("timing_window") == window.to_payload()
        ]
        if before != ["timing_window_opened"] or row["targets"] != self._targets_before(
            state, decisions, index, owner, model, root
        ):
            raise GameLifecycleError("Movement area damage opening targets drift.")

    def _resume(self, ctx: MortalWoundFeelNoPainContinuationContext) -> LifecycleStatus | None:
        routed = resolve_mortal_wound_decision(
            state=ctx.state,
            decisions=ctx.decisions,
            request=ctx.request,
            result=ctx.result,
            next_request_id=ctx.state.next_decision_request_id(),
            dice_manager=ctx.dice_manager,
        )
        if routed.request is not None:
            return _route(ctx.state, ctx.decisions, routed)
        if routed.application is None:
            raise GameLifecycleError("Missing movement damage result.")
        return self._complete(
            MortalWoundApplicationCompletionContext(
                ctx.state, ctx.decisions, routed.progress, routed.application
            )
        )

    def _complete(self, ctx: MortalWoundApplicationCompletionContext) -> LifecycleStatus | None:
        data = ctx.progress.source_context
        if (
            not isinstance(data, dict)
            or data.get("source_rule_id") != self.source.source_rule_id
            or data.get("ability_damage_source") != self.source.to_payload()
            or data.get("player_id") != ctx.state.active_player_id
            or ctx.state.current_battle_phase is not BattlePhase.MOVEMENT
        ):
            raise GameLifecycleError("Movement damage completion has invalid source.")
        index = data.get("target_index")
        if type(index) is not int:
            raise GameLifecycleError("Movement damage completion index drift.")
        _record(ctx)
        return self._apply(ctx.state, ctx.decisions, data, index + 1)


def _route(
    state: GameState, decisions: DecisionController, routed: MortalWoundRoutingResult
) -> LifecycleStatus | None:
    if routed.request is not None:
        decisions.request_decision(routed.request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage, decision_request=routed.request
        )
    if routed.application is None:
        raise GameLifecycleError("Movement area damage failed to resolve.")
    _record(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )
    return None


def _record(ctx: MortalWoundApplicationCompletionContext) -> None:
    data = ctx.progress.source_context
    if not isinstance(data, dict):
        raise GameLifecycleError("Missing movement damage source.")
    rows = [
        ev
        for ev in ctx.decisions.event_log.records
        if ev.event_type in (_ROLLED, _DONE)
        and isinstance(ev.payload, dict)
        and ev.payload.get("occurrence_id") == data.get("occurrence_id")
    ]
    if (
        not rows
        or len(rows) % 2 != 1
        or any(ev.event_type != (_ROLLED if i % 2 == 0 else _DONE) for i, ev in enumerate(rows))
        or data.get("target_unit_instance_id") != ctx.progress.target_unit_instance_id
        or data.get("mortal_wounds") != ctx.progress.mortal_wounds
        or rows[-1].event_type != _ROLLED
        or canonical_json(rows[-1].payload) != canonical_json(data)
        or data.get("target_index") != len(rows) // 2
    ):
        raise GameLifecycleError("Movement area damage lost the pending target.")
    ctx.decisions.event_log.append(
        _DONE, {**data, "application": validate_json_value(ctx.application.to_payload())}
    )
