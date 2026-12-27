"""Bind each immediate catalog materialization test to its original D6."""

from typing import TypeIs

from warhammer40k_core.core.dice import (
    DiceExpression,
    DiceRollResult,
    DiceRollSource,
    DiceRollSpec,
    DiceRollState,
)
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, canonical_json
from warhammer40k_core.engine.phase import GameLifecycleError

_ROLL_TYPE = "catalog.model_materialization.trigger"


def is_materialization_die(event: EventRecord) -> bool:
    if event.event_type != "dice_rolled" or not isinstance(event.payload, dict):
        return False
    spec = event.payload.get("spec")
    return isinstance(spec, dict) and spec.get("roll_type") == _ROLL_TYPE


def _valid_source(source: JsonValue) -> TypeIs[DiceRollSource]:
    return source in ("rng", "fixed", "injected")


def materialization_spec(model_id: str, player_id: str) -> DiceRollSpec:
    return DiceRollSpec(
        expression=DiceExpression(quantity=1, sides=6),
        reason=f"Model materialization for {model_id}",
        roll_type=_ROLL_TYPE,
        actor_id=player_id,
    )


def validate_materialization_die(
    *,
    events: tuple[EventRecord, ...],
    index: int,
    payload: dict[str, JsonValue],
    model_id: str,
    player_id: str,
    threshold: int,
) -> None:
    # No reroll, override or intervening decision is issued between this die
    # and its result. A failed test has no placement to authenticate it later.
    raw = payload.get("roll")
    if not isinstance(raw, dict):
        raise GameLifecycleError("Catalog materialization roll payload is malformed.")
    original = raw.get("original_result")
    if not isinstance(original, dict):
        raise GameLifecycleError("Catalog materialization roll payload is malformed.")
    spec = materialization_spec(model_id, player_id)
    if canonical_json(original.get("spec")) != canonical_json(spec.to_payload()):
        raise GameLifecycleError("Catalog materialization roll specification drift.")
    if index < 1 or events[index - 1].event_type != "dice_rolled":
        raise GameLifecycleError("Catalog materialization missing physical die.")
    physical = events[index - 1].payload
    if not isinstance(physical, dict):
        raise GameLifecycleError("Catalog materialization invalid physical die.")
    face = physical.get("total")
    source = physical.get("source")
    roll_id = physical.get("roll_id")
    if (
        type(face) is not int
        or not 1 <= face <= 6
        or not isinstance(roll_id, str)
        or not roll_id.strip()
        or not _valid_source(source)
    ):
        raise GameLifecycleError("Catalog materialization invalid physical die.")
    # A physical roll consumes a counter slot even when the result was supplied.
    if (
        source == "rng"
        and roll_id != f"roll-{sum(e.event_type == 'dice_rolled' for e in events[:index]):06d}"
    ):
        raise GameLifecycleError("Catalog materialization physical roll identity drift.")
    if any(
        i != index - 1
        and event.event_type == "dice_rolled"
        and isinstance(event.payload, dict)
        and event.payload.get("roll_id") == roll_id
        for i, event in enumerate(events)
    ):
        raise GameLifecycleError("Catalog materialization reused physical roll.")
    expected = DiceRollResult(roll_id, spec, (face,), face, source)
    passed = payload.get("successful")
    total = raw.get("current_total")
    if passed is True and type(total) is int and total < threshold:
        raise GameLifecycleError("Catalog materialization successful roll result drift.")
    if (
        passed is not (face >= threshold)
        or canonical_json(physical) != canonical_json(expected.to_payload())
        or canonical_json(raw) != canonical_json(DiceRollState.from_result(expected).to_payload())
    ):
        raise GameLifecycleError("Catalog materialization physical roll drift.")
