"""Private reserve declarations bind the acting player, current prices and formation."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
from tests.factions.chaos_daemons.horror_leaders import BLUE, FLUX, horror_roster
from tests.support.reserve_offer_authority import assert_reserve_offer_bound
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.reserves import ReserveUnitPointValue
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id


def _formations(config: GameConfig) -> LocalGameSession:
    session = LocalGameSession()
    session.start(config)
    for index in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"mission-{index}")
    return resume(session)


def test_hidden_blue_formation_offer_binds_leader_and_bodyguard() -> None:
    session = _formations(horror_roster(FLUX, BLUE, attached=True))
    request = begin(session)
    assert request.actor_id == "player-a"
    state = session.lifecycle.state
    assert state is not None
    group = rules_unit_view_by_id(state=state, unit_instance_id="army-alpha:leader")
    assert group.unit_instance_id == "attached-unit:army-alpha:guard"
    assert {c.unit.datasheet_id: len(c.unit.own_models) for c in group.components} == {
        FLUX: 1,
        BLUE: 10,
    }
    option = "declare_deep_strike:" + group.unit_instance_id
    assert {o.option_id for o in request.options} == {option, "complete_reserve_declarations"}
    assert_reserve_offer_bound(session, option)
    choose(session, option, result_id="formation")
    session = resume(session)
    # With no further eligible units the pool passes directly to the other player.
    assert {o.option_id for o in begin(session).options} == {
        "complete_reserve_declarations",
        "declare_deep_strike:army-beta:belakor",
    }
    state = session.lifecycle.state
    assert state is not None
    assert set(state.unarrived_reserve_model_ids()) == {
        m for component in group.components for m in component.unit.own_model_ids()
    }
    assert begin(session).actor_id == "player-b"
    hidden = session.view(viewer_player_id="player-a")["pending_decision"]
    assert hidden is not None
    assert hidden["decision_type"] == "hidden_decision"
    assert hidden["options"] == []
    assert_replay(session)


def test_second_offer_cannot_restore_the_pre_declaration_price() -> None:
    config = epitome_daemonettes_config(attached=False)
    costs = tuple(
        ReserveUnitPointValue(f"{a.army_id}:{v.unit_selection_id}", v.points, v.source_id)
        for a in config.army_muster_requests
        for v in a.unit_points
    )
    session = _formations(replace(config, reserve_unit_points=costs))
    leader = "declare_strategic_reserves:mash:epitome"
    guard = "declare_strategic_reserves:mash:daemonettes"
    first = begin(session)
    assert first.actor_id == "player-a"
    before = payload_object(first.option_by_id(leader).payload)
    assert before["current_strategic_reserves_points"] == 0
    assert before["points_after_declaration"] == 100
    choose(session, guard, result_id="daemonettes")
    session = resume(session)
    request = begin(session)
    assert request.actor_id == first.actor_id
    assert {o.option_id for o in request.options} == {
        "complete_reserve_declarations",
        leader,
        "declare_deep_strike:mash:epitome",
    }
    now = payload_object(request.option_by_id(leader).payload)
    assert now["current_strategic_reserves_points"] == 90
    assert now["points_after_declaration"] == 190
    assert before["source_ids"] == now["source_ids"]
    assert_reserve_offer_bound(session, leader, prior=first)
    choose(session, "complete_reserve_declarations", result_id="decline-epitome")
    assert begin(session).actor_id == "player-b"
    state = session.lifecycle.state
    assert state is not None
    assert state.reserve_state_for_unit("mash:epitome") is None
    assert state.reserve_state_for_unit("mash:daemonettes") is not None
    assert_replay(session)
