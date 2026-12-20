"""Reproduce ordinary committed Leadership rerolls at their original journal cutoffs."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.dice import (
    DiceExpression,
    DiceRollSpec,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.core.modified_dice import (
    ModifiedRollResult,
    ModifiedRollResultPayload,
    UnmodifiedRollResult,
)
from warhammer40k_core.engine import unit_grant_preparation as flow
from warhammer40k_core.engine.decision import (
    _RNG_HISTORY_NEUTRAL_EVENT_TYPES,
    DICE_REROLL_DECISION_TYPE,
    DiceRollManager,
    _rng_history_event_id,
    _validated_rng_history_projection,
)
from warhammer40k_core.engine.event_log import EventLog, JsonValue, canonical_json
from warhammer40k_core.engine.fight_model_authority_history import (
    ModelAuthorityTimeline,
    build_model_authority_timeline,
)
from warhammer40k_core.engine.generic_rule_ability_registry_defaults import (
    registered_leadership_source,
)
from warhammer40k_core.engine.grant_leadership_reroll import marked
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_from_armies

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.decision_request import DecisionRequest
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState


def _require(ok: bool, reason: str) -> None:
    if not ok:
        raise GameLifecycleError("Completed Leadership " + reason + ".")


def _same(a: object, b: object) -> bool:
    return canonical_json(a) == canonical_json(b)


def _encoded(value: object) -> str:
    return json.dumps(
        value, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True
    )


class GrantAuditDice(DiceRollManager):
    """Ephemeral cursor over typed records, with a private append-only copy."""

    def __init__(self, seed: str, records: tuple[DecisionRecord, ...]) -> None:
        self._accepted = records
        self._prefix: list[EventRecord] = []
        super().__init__(seed, event_log=EventLog(self._prefix))

    def project_pair(self, offer: EventRecord, accepted: EventRecord) -> bool:
        """Reuse a request projection only across identical, adjacent typed witnesses.

        Both events and the controller records have been independently decoded.
        Keep the ordinary projector for extra keys (including secret metadata),
        non-adjacent offers, or differing copies. Never compare projected bytes
        to establish equality: they deliberately omit some physical evidence.
        """
        index = len(self._decision_records)
        if (
            offer.event_type != "decision_requested"
            or accepted.event_type != "decision_recorded"
            or offer.event_type in _RNG_HISTORY_NEUTRAL_EVENT_TYPES
            or accepted.event_type in _RNG_HISTORY_NEUTRAL_EVENT_TYPES
            or index >= len(self._accepted)
        ):
            return False
        record = self._accepted[index]
        payload = record.to_payload()
        if (
            record.record_id != f"decision-record-{index + 1:06d}"
            or _encoded(payload["request"]) != _encoded(offer.payload)
            or _encoded(payload) != _encoded(accepted.payload)
        ):
            return False
        # Both wrapper shapes have fixed keys, which makes recursive projection
        # of the contained request identical to its standalone projection.
        body = _validated_rng_history_projection(cast(JsonValue, payload))
        if not isinstance(body, dict):
            raise GameLifecycleError("Completed Leadership decision shape drift.")
        for event, part in ((offer, body["request"]), (accepted, body)):
            wrapper = event.to_payload()
            wrapper["event_id"] = _rng_history_event_id(
                event, neutral_event_count=self._rng_history_neutral_event_count
            )
            wrapper["payload"] = part
            self.rng.append_history(_encoded(part))
            self.rng.append_history(_encoded(wrapper))
        self._decision_request_counter += 1
        self._decision_records.append(record)
        self._rng_history_scanned_event_count += 2
        return True

    def _project_segment(self, segment: tuple[EventRecord, ...]) -> None:
        start = 0
        for i in range(len(segment) - 1):
            if (
                segment[i].event_type != "decision_requested"
                or segment[i + 1].event_type != "decision_recorded"
            ):
                continue
            if start < i:
                self._seed_history_segment(segment[start:i])
            start = i
            if self.project_pair(segment[i], segment[i + 1]):
                start = i + 2
        if start < len(segment):
            self._seed_history_segment(segment[start:])

    def advance(
        self,
        events: tuple[EventRecord, ...],
        stop: int,
        selection: DecisionRecord,
        commit: DecisionRecord,
    ) -> None:
        _require(len(self._prefix) <= stop <= len(events), "non-monotonic roll cutoff")
        segment = events[len(self._prefix) : stop]
        self._prefix.extend(segment)
        self._project_segment(segment)
        _require(self._decision_records[-2:] == [selection, commit], "accepted prefix drift")

    def next_request_id(self) -> str:
        return f"decision-request-{self._decision_request_counter + 1:06d}"

    def offer(self, expected: DecisionRequest) -> None:
        request = self.event_log.append("decision_requested", expected.to_payload())
        self._seed_history_segment((request,))


def _validate_one(
    cursor: GrantAuditDice,
    timeline: ModelAuthorityTimeline,
    state: GameState,
    events: tuple[EventRecord, ...],
    at: int,
    selection: DecisionRecord,
    commit: DecisionRecord,
    choice: DecisionRecord,
    eligible: dict[str, set[tuple[str, str]]],
    armies: tuple[ArmyDefinition, ...],
    echoes: list[tuple[int, EventRecord]],
    targets: dict[tuple[str, str], frozenset[str]],
    outstanding: frozenset[str],
) -> None:
    # Only a direct first roll and whole-roll permission are currently enrolled.
    data = commit.request.payload
    q = choice.request
    if not isinstance(data, dict) or not isinstance(q.payload, dict) or not marked(q):
        raise GameLifecycleError("Completed Leadership request linkage missing.")
    prep = flow.UnitGrantPreparation.from_payload(data[flow.PREPARATION_KEY])
    actor = commit.request.actor_id
    unit = data["unit_instance_id"]
    source = q.payload["source"]
    if not isinstance(unit, str) or not isinstance(source, dict) or not isinstance(actor, str):
        raise GameLifecycleError("Completed Leadership source missing.")
    ability = source["source_ability_id"]
    if not isinstance(ability, str):
        raise GameLifecycleError("Completed Leadership ability missing.")
    _require(
        (actor, prep.source_rule_id) in eligible.get(commit.request.decision_type, set())
        and flow.accepted_commitment(prep, commit.result)
        and not prep.auto_pass
        and q.actor_id == actor
        and data["game_id"] == state.game_id,
        "commitment drift",
    )
    phase = data["phase"]
    selected = selection.result.payload
    context = selection.request.payload
    _require(
        isinstance(selected, dict)
        and isinstance(context, dict)
        and phase in ("shooting", "fight")
        and selection.request.decision_type
        == ("select_fight_activation" if phase == "fight" else "select_shooting_unit")
        and commit.request.decision_type == f"select_{phase}_unit_grant"
        and selection.request.actor_id == actor
        and selected.get("unit_instance_id") == unit
        and data["selection_request_id"] == selection.request.request_id
        and data["selection_result_id"] == selection.result.result_id
        and all(context.get(key) == data[key] for key in ("game_id", "phase", "battle_round")),
        "selection link drift",
    )
    enrolled = registered_leadership_source(prep.source_rule_id, ability)
    if enrolled is None or enrolled.preparation != prep:
        raise GameLifecycleError("Completed Leadership unregistered source.")
    selection.result.validate_for_request(selection.request)
    commit.result.validate_for_request(commit.request)
    # Use the original formation and gear. The Pact itself can kill its bearer.
    view = rules_unit_view_from_armies(
        armies=tuple(army for army in armies if army.player_id == actor),
        unit_instance_id=unit,
    )
    matches = [
        (component.unit, model, descriptor)
        for component in view.components
        if not enrolled.requires_leading or component.role == "leader"
        if component.unit.datasheet_id == enrolled.datasheet_id
        for descriptor in component.unit.datasheet_abilities
        if descriptor.ability_id == ability
        and descriptor.source_id == enrolled.source_id
        and descriptor.source_wargear_id == enrolled.wargear_id
        for model in component.unit.own_models
        if model.model_profile_id == enrolled.model_profile_id
        and (enrolled.wargear_id is None or enrolled.wargear_id in model.wargear_ids)
    ]
    if len(matches) != 1 or view.unit_instance_id != unit:
        raise GameLifecycleError("Completed Leadership lacks one mustered bearer.")
    bearer, model, descriptor = matches[0]
    covered = targets.get((actor, prep.source_rule_id), frozenset())
    _require(
        bearer.unit_instance_id in covered
        and at >= 4
        and timeline.has_placed_living_model_before_event(
            model_instance_id=model.model_instance_id, event_index=at - 3
        )
        and (
            not enrolled.requires_leading
            or any(
                timeline.has_placed_living_model_before_event(
                    model_instance_id=body.model_instance_id, event_index=at - 3
                )
                for guard in view.components
                if guard.role == "bodyguard" and guard.unit.unit_instance_id in covered
                for body in guard.unit.own_models
            )
        ),
        "missing living formation at commitment",
    )
    permit = RerollPermission(
        source_id=ability,
        timing_window=prep.leadership_roll_type,
        owning_player_id=actor,
        eligible_roll_type=prep.leadership_roll_type,
        component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
    )
    _require(
        at >= 4
        and events[at - 4].event_type == "decision_requested"
        and _same(events[at - 4].payload, commit.request.to_payload())
        and events[at - 3].event_type == "decision_recorded"
        and _same(events[at - 3].payload, commit.to_payload()),
        "commitment order drift",
    )
    # The log copy owns the append cursor. No endpoint draw count or recorded die is an input.
    cursor.advance(events, at - 2, selection, commit)
    initial = cursor.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=2, sides=6),
            reason=f"{prep.label} Leadership test for {unit}",
            roll_type=prep.leadership_roll_type,
            actor_id=unit,
        )
    )
    expected = cursor.build_reroll_request(
        initial,
        request_id=cursor.next_request_id(),
        actor_id=actor,
        permission=permit,
        extra_payload={
            "preparation_request_id": commit.request.request_id,
            "preparation_result_id": commit.result.result_id,
            "origin": data,
            "original_event_id": events[at - 2].event_id,
            "source": {
                "source_id": descriptor.source_id,
                "source_ability_id": ability,
                "source_unit_instance_id": bearer.unit_instance_id,
                "source_model_instance_id": model.model_instance_id,
                "source_wargear_id": descriptor.source_wargear_id,
                "rules_unit_instance_id": unit,
            },
        },
    )
    _require(_same(q.to_payload(), expected.to_payload()), "first roll or grant drift")
    cursor.offer(expected)
    final = cursor.resolve_reroll(initial, request=expected, result=choice.result)
    generated = cursor.event_log.records_since(at - 2)
    stop = at - 2 + len(generated)
    _require(
        _same([e.to_payload() for e in generated], [e.to_payload() for e in events[at - 2 : stop]]),
        "RNG journal drift",
    )
    _require(bool(echoes), "resolution missing")
    first = echoes[0][1].payload
    if not isinstance(first, dict):
        raise GameLifecycleError("Completed Leadership missing first outcome.")
    damage = None
    if first.get("passed") is False:
        d3 = cursor.roll_d3(
            reason=f"{prep.label} mortal wounds for {unit}",
            roll_type=prep.mortal_wounds_roll_type,
            actor_id=unit,
        )
        damage = d3.to_payload()
        generated_damage = cursor.event_log.records_since(stop)
        _require(
            _same(
                [e.to_payload() for e in generated_damage],
                [e.to_payload() for e in events[stop : stop + len(generated_damage)]],
            ),
            "failure damage draw drift",
        )
        stop += len(generated_damage)
        start = events[stop]
        application = start.payload
        _require(
            start.event_type == "mortal_wound_application_started"
            and isinstance(application, dict)
            and application.get("application_id")
            == (f"{commit.result.result_id}:{prep.source_rule_id}:mortal-wounds")
            and application.get("target_unit_instance_id") == unit
            and application.get("defender_player_id") == actor
            and application.get("mortal_wounds") == d3.value
            and application.get("source_rule_id") == prep.source_rule_id
            and _same(
                application.get("source_context"),
                {
                    "source_kind": prep.mortal_wound_source_kind,
                    flow.PREPARATION_KEY: prep.to_payload(),
                    "resolution_payload": {
                        k: v
                        for k, v in first.items()
                        if k not in ("request_id", "remaining_mortal_wounds")
                    }
                    | {"mortal_wound_application": None},
                },
            ),
            "failure lineage drift",
        )
    else:
        _require(
            len(echoes) == 1
            and echoes[0][0] == stop
            and echoes[0][1].event_type == prep.resolved_event_type
            and first.get("mortal_wound_application") is None,
            "pass aftermath drift",
        )
    pending_id: str | None = None
    resolved = False
    for pos, event in echoes:
        outcome = event.payload
        if not isinstance(outcome, dict):
            raise GameLifecycleError("Completed Leadership outcome missing.")
        _require(
            not resolved
            and pos >= stop
            and event.event_type in (prep.pending_event_type, prep.resolved_event_type)
            and outcome["commitment_request_id"] == commit.request.request_id
            and outcome["player_id"] == actor
            and outcome["unit_instance_id"] == unit
            and outcome["source_rule_id"] == prep.source_rule_id
            and outcome["selection_result_id"] == selection.result.result_id
            and outcome["selection_request_id"] == selection.request.request_id
            and outcome["phase"] == data["phase"]
            and outcome["battle_round"] == data["battle_round"]
            and outcome["game_id"] == state.game_id
            and outcome["leadership_auto_pass"] is False
            and _same(outcome["d3_result"], damage)
            and all(
                _same(outcome[k], first[k])
                for k in ("leadership_target", "leadership_modified_roll", "passed")
            )
            and _same(outcome["leadership_roll"], final.to_payload()),
            "outcome drift",
        )
        modified = ModifiedRollResult.from_payload(
            cast(ModifiedRollResultPayload, outcome["leadership_modified_roll"])
        )
        _require(
            modified.unmodified == UnmodifiedRollResult.from_state(final)
            and type(outcome["leadership_target"]) is int
            and outcome["passed"] is (modified.final_value >= outcome["leadership_target"]),
            "modified components drift",
        )
        resolved = event.event_type == prep.resolved_event_type
        if not resolved:
            pending = outcome["request_id"]
            if not isinstance(pending, str):
                raise GameLifecycleError("Completed Leadership allocation offer drift.")
            pending_id = pending
            offered = events[pos - 1]
            _require(
                offered.event_type == "decision_requested"
                and isinstance(offered.payload, dict)
                and offered.payload.get("request_id") == outcome["request_id"]
                and offered.payload.get("actor_id") == actor
                and outcome["mortal_wound_application"] is None,
                "allocation offer drift",
            )
        elif damage is not None:
            applied = outcome["mortal_wound_application"]
            _require(
                isinstance(applied, dict)
                and applied.get("target_unit_instance_id") == unit
                and applied.get("mortal_wounds") == damage["value"],
                "completed damage target drift",
            )
    _require(
        resolved or (pending_id is not None and pending_id in outstanding),
        "terminal resolution absent",
    )


def validate_completed(
    state: GameState,
    records: tuple[DecisionRecord, ...],
    events: tuple[EventRecord, ...],
    eligible: dict[str, set[tuple[str, str]]],
    armies: tuple[ArmyDefinition, ...],
    positions: dict[str, int],
    results: dict[str, list[tuple[int, EventRecord]]],
    targets: dict[tuple[str, str], frozenset[str]],
    outstanding: frozenset[str],
) -> None:
    """Only candidates identified during the existing formation pass require a prefix."""
    used: set[str] = set()
    if positions:
        timeline = build_model_authority_timeline(
            state=state, event_records=events, decision_records=records
        )
        cursor = GrantAuditDice(state.private_rng_seed, records)
    else:
        _require(
            not any(marked(record.request) for record in records)
            and not any(
                isinstance(event.payload, dict)
                and isinstance(roll := event.payload.get("leadership_roll"), dict)
                and roll.get("rerolls")
                for group in results.values()
                for _, event in group
            ),
            "missing acceptance",
        )
        return
    for i, choice in enumerate(records):
        if choice.request.decision_type != DICE_REROLL_DECISION_TYPE:
            continue
        if not marked(choice.request):
            continue
        _require(i >= 2, "missing commitment")
        commit = records[i - 1]
        cid = commit.result.result_id
        _require(
            cid not in used and flow.is_commitment_request(commit.request),
            "duplicate or displaced choice",
        )
        used.add(cid)
        try:
            _validate_one(
                cursor,
                timeline,
                state,
                events,
                positions.pop(choice.record_id),
                records[i - 2],
                commit,
                choice,
                eligible,
                armies,
                results.get(cid, []),
                targets,
                outstanding,
            )
        except GameLifecycleError:
            raise
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise GameLifecycleError("Completed Leadership evidence malformed.") from exc
    _require(not positions, "choice record absent")
    for cid, group in results.items():
        if cid in used:
            continue
        for _, event in group:
            body = event.payload
            roll = body.get("leadership_roll") if isinstance(body, dict) else None
            if isinstance(roll, dict) and roll.get("rerolls"):
                raise GameLifecycleError("Completed Leadership lacks accepted choice.")
