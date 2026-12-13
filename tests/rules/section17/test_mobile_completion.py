"""24.35. Real decision and movement completion with a constructed Walker catalog."""

import pytest

from tests.action_battle_shock_helpers import walker_movement_session
from warhammer40k_core.engine.lifecycle import GameLifecycle


@pytest.mark.parametrize("selected", [False, True])
def test_optional_mobile_completion(selected: bool) -> None:
    session, _ = walker_movement_session(selected=selected, game_id="order110-walker-0")
    state = session.lifecycle.state
    assert state is not None
    assert not state.battle_shocked_unit_ids
    records = session.lifecycle.decision_controller.event_log.records
    rolled = [
        e.payload for e in records if e.event_type == "unit_move_completed_mortal_wounds_rolled"
    ]
    assert len(rolled) == int(selected)
    if selected:
        assert any(e.event_type == "unit_move_completed_mortal_wounds_ignored" for e in records)
    assert not any(e.event_type == "unit_move_completed_mortal_wounds_pending" for e in records)
    snapshot = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(snapshot).to_payload() == snapshot


@pytest.mark.parametrize(("fixture", "damage"), [(55, 1), (8, 2)])
def test_mobile_one_allocates_d3_once_across_resume(fixture: int, damage: int) -> None:
    import json

    from warhammer40k_core.adapters.local_session import LocalGameSession
    from warhammer40k_core.engine.move_keyword_completion import validate_move_keyword_history
    from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    original, unit_id = walker_movement_session(selected=True, game_id=f"order110-walker-{fixture}")
    pending = original.to_persistence_payload()
    assert isinstance(pending, dict)
    session = LocalGameSession.from_persistence_payload(pending)
    request = session.lifecycle.pending_decision_request()
    assert request is not None
    assert request.decision_type == "select_mortal_wound_model"
    assert isinstance(request.payload, dict)
    assert request.payload["target_unit_instance_id"] == unit_id
    assert request.payload["remaining_mortal_wounds"] == damage
    model_id = request.options[0].option_id
    state = session.lifecycle.state
    assert state is not None
    before = {
        m.model_instance_id: m.current_wounds
        for m in rules_unit_view_by_id(state=state, unit_instance_id=unit_id).own_models
    }
    assert before[model_id] == 2
    status = session.submit_option(
        request_id=request.request_id, option_id=model_id, result_id="allocate:walker"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    assert session.lifecycle.state is state
    assert not state.battle_shocked_unit_ids
    after = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    assert {m.model_instance_id: m.current_wounds for m in after.own_models} == {
        **before,
        model_id: 2 - damage,
    }
    assert (model_id in {m.model_instance_id for m in after.alive_models()}) is (damage == 1)
    assert state.battlefield_state is not None
    assert (model_id in state.battlefield_state.placed_model_ids()) is (damage == 1)
    records = session.lifecycle.decision_controller.event_log.records
    dice = [e.payload for e in records if e.event_type == "dice_rolled"]
    assert len(dice) == 2
    for payload, total, sides in zip(dice, (1, damage), (6, 3), strict=True):
        assert isinstance(payload, dict)
        assert payload["total"] == total
        spec = payload["spec"]
        assert isinstance(spec, dict)
        assert spec["expression"] == {"quantity": 1, "sides": sides, "modifier": 0}
    assert sum(e.event_type == "mortal_wound_model_allocated" for e in records) == damage
    assert sum(
        e.event_type == "rule_mortal_wound_model_destruction_completed" for e in records
    ) == int(damage == 2)
    # One trigger, one allocation decision, one completed application.
    effects = [e for e in records if e.event_type.startswith("unit_move_completed_mortal_wounds_")]
    assert [e.event_type for e in effects] == [
        f"unit_move_completed_mortal_wounds_{name}" for name in ("rolled", "pending", "resolved")
    ]
    rolled, issued, resolved = effects
    assert isinstance(rolled.payload, dict)
    assert isinstance(issued.payload, dict)
    assert isinstance(resolved.payload, dict)
    assert (
        rolled.payload["effect_key"]
        == issued.payload["effect_key"]
        == resolved.payload["effect_key"]
    )
    assert resolved.payload["mortal_wounds"] == damage
    final = session.to_persistence_payload()
    assert isinstance(final, dict)
    # Submission extends the hashed event history but consumes no more dice.
    prior_rng = pending["rng_state"]
    current_rng = final["rng_state"]
    assert isinstance(prior_rng, dict)
    assert isinstance(current_rng, dict)
    assert prior_rng["draw_count"] == current_rng["draw_count"] == 2
    assert current_rng["history"] != prior_rng["history"]
    assert final["replay_artifact"] is not None
    replayed = LocalGameSession.from_persistence_payload(final)
    assert replayed.lifecycle.to_payload() == session.lifecycle.to_payload()
    assert replayed.lifecycle.decision_controller.event_log.records == records
    from warhammer40k_core.engine.dice import DiceRollManager

    replay_log = replayed.lifecycle.decision_controller.event_log
    assert (
        DiceRollManager(state.private_rng_seed, event_log=replay_log).rng.to_payload()
        == current_rng
    )
    assert replayed.to_persistence_payload() == final
    for viewer in state.player_ids:
        view = session.view(viewer_player_id=viewer)
        assert view == replayed.view(viewer_player_id=viewer)
        assert view["model_display_by_id"][model_id]["wounds_remaining"] == 2 - damage
        projection = json.dumps(view)
        assert state.private_rng_seed not in projection
        assert "rng_state" not in projection
        assert "private_rng_seed" not in projection
        assert "replay_artifact" not in projection
    issued.payload["mortal_wounds"] = 3
    with pytest.raises(GameLifecycleError, match="mortal wounds drift"):
        validate_move_keyword_history(state=state, decisions=session.lifecycle.decision_controller)


def test_december_errata_reject_source_drift() -> None:
    from warhammer40k_core.rules.source_packages.artifact_loader import (
        SourcePackageArtifactError,
        package_artifact_bytes,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        core_december_errata_2026 as source,
    )

    assert source.__package__ is not None
    raw = package_artifact_bytes(source.__package__, "core_december_errata_2026.json")
    assert source.validate_errata(raw).version == "1.7"
    with pytest.raises(SourcePackageArtifactError, match="reviewed pin"):
        source.validate_errata(
            raw.replace(b'"mortal_wound_trigger": 1', b'"mortal_wound_trigger": 2')
        )
