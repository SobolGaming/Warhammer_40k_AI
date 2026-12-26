"""A zero-cost Pageant and an ordinary payment retain different choice histories."""

import pytest

from tests.shared.category_migration.ws14_generic_ir_lifecycle_court import (
    _court_battle_lifecycle,
    _court_stratagem_decision_result,
)
from tests.support.section02_consumers import payload_object
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.court_of_the_phoenician import (  # noqa: E501
    rule,
    stratagems,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind


@pytest.mark.parametrize("discount", [False, True])
def test_pageant_use_requires_the_original_discount_choice(discount: bool) -> None:
    life = _court_battle_lifecycle()
    action = _court_stratagem_decision_result(
        life,
        stratagem_id=stratagems.SINUOUS_BREACH_ID,
        target_unit_id="army-alpha:fulgrim-1",
        phase=BattlePhase.MOVEMENT,
        command_points=1,
        active_player_id="player-a",
        trigger_kind=TimingTriggerKind.START_PHASE,
        trigger_payload=None,
    )
    pending = life.submit_decision(action).decision_request
    assert pending is not None
    modifier = rule.MASTER_OF_THE_PAGEANT_COST_MODIFIER_ID
    source = rule.COURT_OF_THE_PHOENICIAN_RULE_SOURCE_ID
    assert (
        payload_object(pending.payload)["hook_id"] == rule.MASTER_OF_THE_PAGEANT_COST_CHOICE_HOOK_ID
    )
    assert modifier != rule.MASTER_OF_THE_PAGEANT_COST_CHOICE_HOOK_ID
    LocalGameSession(life).submit_option(
        request_id=pending.request_id,
        result_id="cost",
        option_id="use_discount" if discount else "decline_discount",
    )
    from copy import deepcopy

    changed = deepcopy(life.to_payload())
    assert GameLifecycle.from_payload(changed).to_payload() == changed
    assert changed["state"] is not None
    (use,) = changed["state"]["stratagem_use_records"]
    (event,) = (
        payload_object(row["payload"])
        for row in changed["decisions"]["event_log"]
        if row["event_type"] == "stratagem_used"
    )
    assert use == event
    assert "command_point_modifier_ids" in use
    assert "command_point_modifier_source_ids" in use
    assert use["command_point_cost"] == int(not discount)
    assert use["command_point_modifier_ids"] == ([modifier] if discount else [])
    assert use["command_point_modifier_source_ids"] == ([source] if discount else [])
    use["command_point_modifier_ids"] = [] if discount else [modifier]
    use["command_point_modifier_source_ids"] = [] if discount else [source]
    event["command_point_modifier_ids"] = list(use["command_point_modifier_ids"])
    event["command_point_modifier_source_ids"] = list(use["command_point_modifier_source_ids"])
    with pytest.raises(
        GameLifecycleError, match="Optional discount choice and applied modifier disagree"
    ):
        GameLifecycle.from_payload(changed)
    if discount:
        # The accepted choice still belongs to this activation even when both
        # the use and its event are relabelled after the discount is erased.
        use["request_id"] = pending.request_id
        event["request_id"] = pending.request_id
        with pytest.raises(GameLifecycleError, match="Optional discount choice authority drift"):
            GameLifecycle.from_payload(changed)
        use["request_id"] = action.request_id
        event["request_id"] = action.request_id
        (entry,) = (
            item
            for item in changed["decisions"]["records"]
            if item["request"]["request_id"] == pending.request_id
        )
        request = entry["request"]
        request["payload"] = {**payload_object(request["payload"]), "hook_id": "unbound-choice"}
        with pytest.raises(GameLifecycleError, match="Optional discount choice authority drift"):
            GameLifecycle.from_payload(changed)
