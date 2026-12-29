"""A retained Hellflayer cannot expose a partial Terror report during replay."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import assert_replay, enrapturess_config, resume
from tests.factions.chaos_daemons.hellflayers import leave_one_wound
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import choose
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.return_placement_legality import validate_model_placement_endpoints
from warhammer40k_core.engine.unit_coherency import assert_battlefield_rules_units_in_coherency
from warhammer40k_core.geometry.pose import Pose


def test_terror_replay_after_retaining_only_the_hellflayer() -> None:
    from copy import deepcopy

    from tests.factions.chaos_daemons.december_formation import formation_model_scene
    from tests.factions.chaos_daemons.hellflayers import attached_hellflayers_config
    from tests.support.section11_fixtures import begin
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.phase import GameLifecycleError

    config = attached_hellflayers_config(1)
    ours, theirs = config.army_muster_requests
    catalog = config.army_catalog
    assert catalog is not None
    dancers = enrapturess_config(attached=False, seed="01").army_muster_requests[0]
    (guard,) = (u for u in dancers.unit_selections if u.unit_selection_id == "claws")
    chosen = replace(
        theirs,
        unit_selections=(*theirs.unit_selections, guard),
        unit_points=(),
        points_source_package_id=None,
    )
    theirs = replace(
        chosen,
        unit_points=calculate_mfm_army_points(
            catalog=catalog, request=chosen
        ).roster_unit_point_values(),
        points_source_package_id=theirs.points_source_package_id,
    )
    life, units = formation_model_scene(
        config=replace(config, army_muster_requests=(ours, theirs), private_rng_seed="04" * 32),
        poses={
            "harp": (Pose.at(5, 55),),
            "other": (Pose.at(10, 55),),
            "leader": (Pose.at(28.2, 1.95),),
            "guard": (Pose.at(28.2, 5.75),),
            "belakor": (Pose.at(36, 55),),
            "claws": tuple(Pose.at(x, 2.0 + i * 1.30) for x in (31.4, 32.7) for i in range(5)),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    assert life.state is not None
    scenario = battlefield_scenario_for_state(state=life.state)
    descriptor = life.state.ruleset_descriptor_for_runtime_policy()
    board = scenario.battlefield_state
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=descriptor,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="Frenzy",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=descriptor)
    assert ours.roster_legality_required
    assert theirs.roster_legality_required
    group = "attached-unit:" + units["guard"].unit_instance_id
    (bearer,) = units["leader"].own_model_ids()
    (victim,) = units["guard"].own_model_ids()
    for mid, initial in ((victim, 7), (bearer, 12)):
        leave_one_wound(life, group, mid, initial=initial, key="fixture:prior:" + mid)
    session = formation_session(life)
    offer = begin(session)
    (resolved,) = events(life, "battle_shock_test_resolved")
    assert "000001142:horrifying-beauty" in str(payload_object(resolved.payload)["batch_id"])
    assert (
        payload_object(payload_object(resolved.payload)["battle_shock_result"])["passed"] is False
    )
    assert offer.actor_id == "player-a"
    assert offer.decision_type == "select_destruction_reaction"
    (marker,) = events(life, "chaos_daemons_daemonic_terror_mortal_wounds_pending")
    assert payload_object(marker.payload)["decision_request_id"] == offer.request_id
    assert payload_object(payload_object(marker.payload)["d3_result"])["value"] == 1
    (use,) = (o for o in offer.options if o.option_id != DECLINE_DESTRUCTION_REACTION_OPTION_ID)
    session = resume(session)
    pending = choose(session, use.option_id, result_id="response-0")
    game = session.lifecycle
    (retained,) = events(game, "fight_on_death_retention_selected")
    assert payload_object(retained.payload)["model_instance_id"] == victim
    assert payload_object(retained.payload)["selected_action"] == "fight"
    assert not events(game, "model_destroyed")
    report = "chaos_daemons_daemonic_terror_mortal_wounds_applied"
    (end,) = events(game, "rule_mortal_wound_destructions_completed")
    (applied,) = events(game, report)
    history = game.decision_controller.event_log.records
    assert history[history.index(end) + 1] == applied
    assert (
        payload_object(applied.payload)["d3_result"] == payload_object(marker.payload)["d3_result"]
    )
    assert begin(resume(session)) == pending
    assert_replay(session)
    forged = deepcopy(game.to_payload())
    (receipt,) = (row for row in forged["decisions"]["event_log"] if row["event_type"] == report)
    payload_object(receipt["payload"])["player_id"] = "player-a"
    with pytest.raises(
        GameLifecycleError, match="Daemonic Terror completed damage authority drifted"
    ):
        GameLifecycle.from_payload(forged)
