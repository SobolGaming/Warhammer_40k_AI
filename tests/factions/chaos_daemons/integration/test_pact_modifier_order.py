"""Native unit-grant consumer ordering. No roster or full history is asserted by this fixture."""

from dataclasses import replace
from typing import cast

import pytest

from tests.generic_modifier_helpers import generic_effect
from tests.order93_modifier_helpers import modifier_session
from warhammer40k_core.core.dice import (
    DiceRollResult,
    DiceRollResultPayload,
    DiceRollState,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.engine import unit_grant_preparation as prep
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatus
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext


@pytest.mark.parametrize(("answer", "delta"), [("keep-remaining", -1), ("ignore-remaining", 0)])
def test_optional_consumer(answer: str, delta: int) -> None:
    # A typed generic modifier fixture. No rule granted to the stock Firebrand.
    state = modifier_session().lifecycle.state
    assert state is not None
    uid = "army-alpha:intercessor-1"
    player = "player-a"
    controller = DecisionController()
    ledger = controller.event_log
    effect = generic_effect(
        effect_id="test:leadership-penalty",
        owner_player_id="player-b",
        target_unit_instance_ids=(uid,),
        target_kind="selected_unit",
        effect_kind="modify_dice_roll",
        parameters={"target_scope": "selected_unit", "roll_type": "leadership", "delta": -1},
    )
    assert isinstance(effect.effect_payload, dict)
    state.record_persisting_effect(
        replace(
            effect,
            effect_payload={
                **effect.effect_payload,
                "catalog_selected_target": {"fixture": "optional-roll"},
            },
        )
    )
    draft = prep.UnitGrantPreparation(
        "test:preparation",
        "Fixture",
        "test:leadership",
        "test:wounds",
        "test:ability",
        "test:resolved",
        "test:pending",
    )
    permission = RerollPermission(
        source_id="test:whole",
        timing_window=draft.leadership_roll_type,
        owning_player_id=player,
        eligible_roll_type=draft.leadership_roll_type,
        component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
    )
    source = SourceBackedRerollPermissionContext(
        permission=permission, source_payload={"source_id": "test:whole"}
    )
    prep.commitment_request(
        state=state,
        decisions=controller,
        decision_type="select_shooting_unit_grant",
        actor_id=player,
        phase=BattlePhase.SHOOTING,
        unit_id=uid,
        selection_request_id="test:selection",
        selection_result_id="test:selected",
        preparation=draft,
        decline_option_id="decline",
    )

    def choose(opt: str, rid: str) -> DecisionResult:
        (q,) = controller.queue.pending_requests
        assert q.actor_id == player
        r = DecisionResult.for_request(request=q, selected_option_id=opt, result_id=rid)
        controller.submit_result(r)
        return r

    commit = choose(draft.option_id, "test:commit")

    def resolve(cont: tuple[DiceRollState, DecisionResult] | None = None) -> LifecycleStatus | None:
        return prep.resolve_commitment(
            state=state,
            decisions=controller,
            runtime_modifier_registry=RuntimeModifierRegistry.empty(),
            result=commit,
            phase=BattlePhase.SHOOTING,
            leadership_permissions=(source,),
            continuation=cont,
        )

    window = resolve()
    assert window is not None
    assert window.decision_request is not None
    pending = window.decision_request
    assert pending.decision_type == "select_modifier_ignores"
    assert isinstance(pending.payload, dict)
    assert isinstance(pending.payload["source_context"], dict)
    assert pending.payload["source_context"][prep.COMMITMENT_RESULT_KEY] == commit.result_id
    assert not any(e.event_type == "dice_rolled" for e in ledger.records)
    choose(answer, "test:modifier")
    status = resolve()
    assert status is not None
    assert status.decision_request is not None
    offer = status.decision_request
    assert offer.decision_type == "select_dice_reroll"
    assert [o.option_id for o in offer.options] == ["decline", "reroll:0,1"]
    event = ledger.records[-2]
    assert event.event_type == "dice_rolled"
    assert isinstance(event.payload, dict)
    first = DiceRollResult.from_payload(cast(DiceRollResultPayload, event.payload))
    assert first.to_payload() == event.payload
    roll = DiceRollState(first, first.values, first.total)
    response = choose("reroll:0,1", "test:reroll")
    resolve((roll, response))
    rows = [
        e.payload
        for e in ledger.records
        if e.event_type in {draft.resolved_event_type, draft.pending_event_type}
    ]
    row = rows[0]
    assert isinstance(row, dict)
    rerolled = row["leadership_roll"]
    modified = row["leadership_modified_roll"]
    assert isinstance(rerolled, dict)
    assert isinstance(modified, dict)
    assert isinstance(rerolled["rerolls"], list)
    assert len(rerolled["rerolls"]) == 1

    def face(value: JsonValue) -> int:
        assert type(value) is int
        return value

    def operand(item: JsonValue) -> JsonValue:
        assert isinstance(item, dict)
        return item["operand"]

    assert isinstance(rerolled["current_values"], list)
    assert isinstance(modified["modifiers"], list)
    assert modified["final_value"] == sum(face(v) for v in rerolled["current_values"]) + delta
    assert [operand(m) for m in modified["modifiers"]] == ([-1] if delta else [])
    types = [r.request.decision_type for r in controller.records]
    assert types == ["select_shooting_unit_grant", "select_modifier_ignores", "select_dice_reroll"]
    print(answer, types, first.values, rerolled["current_values"], modified["final_value"])
