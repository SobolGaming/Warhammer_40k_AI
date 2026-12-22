"""Restore each event history independently and retain caller-owned RNG behavior."""

from typing import cast

import pytest

from warhammer40k_core.core.rng import RandomSource
from warhammer40k_core.engine import decision as decision_module
from warhammer40k_core.engine.decision import DecisionError, DiceRollManager
from warhammer40k_core.engine.event_log import EventLog, EventLogError, JsonValue


def test_restored_history_follows_nested_mutation_and_equal_length_replacement() -> None:
    log = EventLog()
    live = DiceRollManager(31, event_log=log)
    live.roll_d3(reason="first", roll_type="damage")
    log.append("model_logical_death_recorded", {"source_rule_id": "control"})
    event = log.append("control", {"nested": [1]})
    original = DiceRollManager(31, event_log=log)
    restored = EventLog.from_payload(log.to_payload())
    assert restored.records[-1] is not event
    assert isinstance(event.payload, dict)
    nested = event.payload["nested"]
    assert isinstance(nested, list)
    nested[0] = 2
    assert log.owns_record_at(len(log.records) - 1, event)
    changed = DiceRollManager(31, event_log=log)
    assert original.rng.history != changed.rng.history
    assert original.history_counters == changed.history_counters
    assert changed.rng.draw_count == 1
    assert DiceRollManager(31, event_log=restored).rng.history == original.rng.history
    log.replace_records(restored.records)
    assert DiceRollManager(31, event_log=log).rng.history == original.rng.history
    for source in (log, restored):
        direct = DiceRollManager(
            RandomSource(31), event_log=EventLog.from_payload(source.to_payload())
        )
        rebuilt = DiceRollManager(31, event_log=source)
        assert rebuilt.history_counters == direct.history_counters
        assert rebuilt.rng.to_payload() == direct.rng.to_payload()
        assert rebuilt.roll_d3(reason="next", roll_type="damage") == direct.roll_d3(
            reason="next", roll_type="damage"
        )


def test_history_failure_preserves_caller_prefix_and_error_order() -> None:
    log = EventLog()
    DiceRollManager(31, event_log=log).roll_d3(reason="first", roll_type="damage")
    log.append("dice_rolled", {})
    rng = RandomSource(31, ("prefix",), 3)
    old = rng.history
    for source in (31, rng):
        with pytest.raises(DecisionError, match="missing required key: roll_id"):
            DiceRollManager(source, event_log=log)
    assert old == ("prefix",)
    assert rng.history == (*old, *(e.history_token() for e in log.records))
    assert rng.draw_count == 4

    class RejectSecond(RandomSource):
        def append_history(self, token: str) -> None:
            if self.history:
                raise ValueError("caller rejected second token")
            super().append_history(token)

    rejecting = RejectSecond(31)
    with pytest.raises(ValueError, match="caller rejected second token"):
        DiceRollManager(rejecting, event_log=log)
    assert rejecting.draw_count == 1


def test_nonsequential_decision_preserves_only_the_valid_prefix() -> None:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
    from warhammer40k_core.engine.decision_result import DecisionResult

    controller = DecisionController()
    request = DecisionRequest(
        "decision-request-000001",
        "select_unit",
        "player-a",
        {"phase": "movement"},
        (DecisionOption("unit-a", "Unit A"),),
    )
    controller.request_decision(request)
    controller.submit_result(
        DecisionResult.for_request(request=request, result_id="first", selected_option_id="unit-a")
    )
    log = controller.event_log
    valid = DiceRollManager(31, event_log=log)
    assert valid.decision_records == controller.records
    assert valid.rng.history == DiceRollManager(RandomSource(31), event_log=log).rng.history
    record = log.records[-1]
    assert record.event_type == "decision_recorded"
    log.append(record.event_type, record.payload)
    rng = RandomSource(31)
    for source in (31, rng):
        with pytest.raises(DecisionError, match="Decision records must be sequential"):
            DiceRollManager(source, event_log=log)
    assert rng.history == valid.rng.history


def test_rng_repeated_keys_still_validate_every_value_and_each_fresh_payload() -> None:
    rows: list[JsonValue] = [{"roll": 2}, {"roll": 5}]
    project = decision_module._validated_rng_history_projection
    original = project(rows)
    rows[1] = {"roll": 6}
    assert project(rows) != original
    assert project(rows) == [{"roll": 2}, {"roll": 6}]
    invalid = "<Thing object at 0x123abc>"

    class CollidingKey(str):
        def __hash__(self) -> int:
            return hash("roll")

        def __eq__(self, other: object) -> bool:
            return other == "roll"

    for bad in ({"roll": invalid}, {invalid: "roll"}, {CollidingKey(invalid): 1}):
        rows[1] = cast(JsonValue, bad)
        with pytest.raises(EventLogError, match="Python object reprs"):
            project(rows)
