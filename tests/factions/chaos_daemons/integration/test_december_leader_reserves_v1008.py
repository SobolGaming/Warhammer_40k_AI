"""December Deep Strike is one hidden choice for the entire led formation."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
from tests.factions.chaos_daemons.hellflayers import attached_hellflayers_config
from tests.support.deep_strike_receipts import assert_deep_strike_receipt
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.reserves import ReserveKind, ReserveStatus, ReserveUnitPointValue
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id


def _reserve_prices(config: GameConfig) -> tuple[ReserveUnitPointValue, ...]:
    return tuple(
        ReserveUnitPointValue(f"{a.army_id}:{v.unit_selection_id}", v.points, v.source_id)
        for a in config.army_muster_requests
        for v in a.unit_points
    )


@pytest.mark.parametrize("chariots", [True, False], ids=["tormentbringer", "epitome"])
def test_deep_strike_binds_both_approved_components_and_no_bystander(chariots: bool) -> None:
    if chariots:
        config = attached_hellflayers_config(2)
        leader, guard = "army-alpha:leader", "army-alpha:guard"
        expected = {"000004100": 1, "000001144": 2}
    else:
        config = epitome_daemonettes_config(attached=True)
        leader, guard = "mash:epitome", "mash:daemonettes"
        expected = {"000001647": 1, "000001142": 10}

    session = LocalGameSession()
    costs = _reserve_prices(config)
    # Partial point evidence must never be attributed to an entire formation.
    quoted = costs if chariots else tuple(c for c in costs if c.unit_instance_id != leader)
    session.start(replace(config, reserve_unit_points=quoted))
    for index in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"mission-{index}")
    session = resume(session)
    request = begin(session)
    assert request.decision_type == "select_reserve_declaration"
    assert request.actor_id == "player-a"
    other = session.view(viewer_player_id="player-b")["pending_decision"]
    assert other is not None
    assert other["decision_type"] == "hidden_decision"
    assert other["options"] == []
    state = session.lifecycle.state
    assert state is not None
    group = rules_unit_view_by_id(state=state, unit_instance_id=leader)
    assert group.is_attached_rules_unit
    assert group.unit_instance_id == "attached-unit:" + guard
    units = [c.unit for c in group.components]
    assert {unit.datasheet_id: len(unit.own_models) for unit in units} == expected
    ids = {mid for unit in units for mid in unit.own_model_ids()}
    assert not state.unarrived_reserve_model_ids()
    group_choice = "declare_deep_strike:" + group.unit_instance_id
    (option,) = (o for o in request.options if o.option_id == group_choice)
    declaration = payload_object(option.payload)
    sources = declaration["source_ids"]
    assert isinstance(sources, list)
    sheet_ids = {s for unit in units for s in unit.datasheet_source_ids}
    price_ids = {c.source_id for c in costs if c.unit_instance_id in {leader, guard}}
    assert sources == sorted(sheet_ids | price_ids if chariots else sheet_ids)
    assert declaration["points_contribution"] == 0
    before = session.to_persistence_payload()
    for component in (leader, guard):
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=request.request_id,
                option_id="declare_deep_strike:" + component,
                result_id="partial",
            )
        assert session.to_persistence_payload() == before
    choose(session, group_choice, result_id="whole-group")
    session = resume(session)
    state = session.lifecycle.state
    assert state is not None
    assert set(state.unarrived_reserve_model_ids()) == ids
    reserved = state.reserve_state_for_unit(group.unit_instance_id)
    assert reserved is not None
    assert reserved.reserve_kind is ReserveKind.DEEP_STRIKE
    assert reserved.status is ReserveStatus.IN_RESERVES
    assert reserved.source_rule_ids == ("deep_strike",)
    assert group_choice not in {o.option_id for o in begin(session).options}
    assert_replay(session)
    assert_deep_strike_receipt(session, group.unit_instance_id)


def test_strategic_reserves_exclude_infiltrating_fortification_but_keep_slimux_group() -> None:
    from tests.factions.chaos_daemons.slimux import slimux_config
    from tests.support.faction_batch01 import events
    from warhammer40k_core.engine.reserve_declarations import reserve_legality_context_for_player
    from warhammer40k_core.engine.unit_abilities import unit_has_infiltrators

    config = slimux_config(attached=True, gnarlmaw=True)
    costs = _reserve_prices(config)
    leader, guard = "mash:horticulous-slimux", "mash:beasts-of-nurgle"
    fort = "mash:feculent-gnarlmaw"
    assert {
        c.unit_instance_id: c.points for c in costs if c.unit_instance_id.startswith("mash:")
    } == {
        leader: 120,
        guard: 80,
        fort: 100,
    }
    session = LocalGameSession()
    session.start(replace(config, reserve_unit_points=costs))
    for index in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"mission-{index}")
    session = resume(session)
    request = begin(session)
    assert request.decision_type == "select_reserve_declaration"
    assert request.actor_id == "player-a"
    hidden = session.view(viewer_player_id="player-b")["pending_decision"]
    assert hidden is not None
    assert hidden["decision_type"] == "hidden_decision"
    assert hidden["options"] == []
    state = session.lifecycle.state
    assert state is not None
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    group = rules_unit_view_by_id(state=state, unit_instance_id=leader)
    assert set(group.component_unit_instance_ids) == {leader, guard}
    models = {mid for c in group.components for mid in c.unit.own_model_ids()}
    (obstacle,) = rules_unit_view_by_id(state=state, unit_instance_id=fort).components
    assert "FORTIFICATION" in obstacle.unit.keywords
    assert unit_has_infiltrators(obstacle.unit)
    strategic = "declare_strategic_reserves:"
    deep = "declare_deep_strike:"
    options = {o.option_id: payload_object(o.payload) for o in request.options}
    assert set(options) == {
        "complete_reserve_declarations",
        strategic + group.unit_instance_id,
        deep + group.unit_instance_id,
    }
    paid = options[strategic + group.unit_instance_id]
    assert paid["strategic_reserves_points_limit"] == 1000
    assert paid["current_strategic_reserves_points"] == 0
    assert paid["points_contribution"] == 200
    assert paid["source_ids"] == sorted(
        c.source_id for c in costs if c.unit_instance_id in {leader, guard}
    )
    assert options[deep + group.unit_instance_id]["points_contribution"] == 0

    before = session.to_persistence_payload()
    for invalid in (strategic + fort, deep + fort, strategic + leader, strategic + guard):
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=request.request_id, option_id=invalid, result_id="invalid"
            )
        assert session.to_persistence_payload() == before
        assert begin(session) == request

    choose(session, strategic + group.unit_instance_id, result_id="whole-group")
    session = resume(session)
    follow = begin(session)
    # Only the ineligible fortification remains, so the next secret request is the opponent's.
    assert follow.decision_type == "select_reserve_declaration"
    assert follow.actor_id == "player-b"
    assert session.view(viewer_player_id="player-a")["pending_decision"] == hidden
    state = session.lifecycle.state
    assert state is not None
    budget = reserve_legality_context_for_player(
        state=state, config=session.lifecycle.config, player_id="player-a"
    )
    assert budget.current_strategic_reserves_points == 200
    assert budget.points_for_unit(fort) == next(c for c in costs if c.unit_instance_id == fort)
    assert state.reserve_state_for_unit(fort) is None
    assert set(state.unarrived_reserve_model_ids()) == models
    reserved = state.reserve_state_for_unit(group.unit_instance_id)
    assert reserved is not None
    assert reserved.reserve_kind is ReserveKind.STRATEGIC_RESERVES
    assert reserved.status is ReserveStatus.IN_RESERVES
    assert reserved.source_rule_ids == ("strategic_reserves",)
    (declared,) = events(session, "reserve_unit_declared")
    assert declared["component_unit_instance_ids"] == list(group.component_unit_instance_ids)
    assert declared["reserve_state"] == reserved.to_payload()
    assert_replay(session)
