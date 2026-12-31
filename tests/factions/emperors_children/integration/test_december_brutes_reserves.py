"""Cacophonic Accompaniment grants the Lord Deep Strike, never his bodyguard."""

from dataclasses import replace

import pytest

from tests.factions.emperors_children.december_muster import muster_config
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.reserves import ReserveKind


@pytest.mark.parametrize("guard", ["terminators-1", "noise-marines-1"])
def test_kakophonist_deep_strike_follows_eligible_components(guard: str) -> None:
    config = muster_config()
    catalog = config.army_catalog
    assert catalog is not None
    first, second = config.army_muster_requests
    lord = "lord-kakophonist-1"
    links = tuple(
        replace(a, bodyguard_unit_selection_id=guard) if a.source_unit_selection_id == lord else a
        for a in first.attachment_declarations
    )
    army = replace(first, attachment_declarations=links)
    assert army.points_source_package_id == "gw-11e-mfm-2026-12"
    prices = calculate_mfm_army_points(catalog=catalog, request=army)
    assert prices.total_points == 2000
    assert {e.enhancement_id: e.points for e in prices.enhancement_lines} == {
        "cacophonic-accompaniment": 20,
        "frenzied-ferocity": 15,
    }
    session = LocalGameSession()
    session.start(replace(config, army_muster_requests=(army, second)))
    for i in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"fixed-{i}")
    request = begin(session)
    assert request.actor_id == army.player_id
    prefix = "declare_deep_strike:"
    attached = f"attached-unit:ec-a:{guard}"
    led = guard == "terminators-1"
    first_squad = attached if led else "ec-a:terminators-1"
    other_squad = "ec-a:terminators-2"
    assert {
        o.option_id.removeprefix(prefix) for o in request.options if o.option_id.startswith(prefix)
    } == {first_squad, other_squad, "ec-a:fulgrim"}
    saved = session.to_persistence_payload()
    # No component may leave separately, and the paid Lord cannot bring Noise Marines.
    for uid in ("ec-a:" + lord, "ec-a:" + guard, "ec-a:noise-marines-1" if led else attached):
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=request.request_id, result_id="deny-" + uid, option_id=prefix + uid
            )
        assert session.to_persistence_payload() == saved
    choose(session, prefix + first_squad, result_id="reserve-first")
    pending = begin(session)
    session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    assert begin(session) == pending
    assert prefix + first_squad not in {o.option_id for o in pending.options}
    choose(session, prefix + other_squad, result_id="reserve-second")
    choose(session, "complete_reserve_declarations", result_id="finish-a")
    choose(session, "complete_reserve_declarations", result_id="finish-b")
    assert begin(session).decision_type == "select_deployment_unit"
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    state = restored.lifecycle.state
    assert state is not None
    roster = state.army_definition_for_player(army.player_id)
    assert roster is not None
    roster.roster_legality_report.assert_legal()
    for uid in (first_squad, other_squad):
        route = state.reserve_state_for_unit(uid)
        assert route is not None
        assert route.reserve_kind == ReserveKind.DEEP_STRIKE
        assert route.points_contribution == 0
    expected = {
        mid
        for n in ("terminators-1", "terminators-2")
        for mid in roster.source_unit_by_id("ec-a:" + n).own_model_ids()
    }
    assert len(expected) == 10
    (bearer,) = roster.source_unit_by_id("ec-a:" + lord).own_model_ids()
    if led:
        expected.add(bearer)
    else:
        assert state.reserve_state_for_unit(attached) is None
    assert set(state.unarrived_reserve_model_ids()) == expected
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="brutes-reserves")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == 6
    assert isinstance(checkpoint, dict)
    assert replay.final_event_log_hash == checkpoint["event_log_hash"]
