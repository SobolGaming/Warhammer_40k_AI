"""Live Cult of Blood payments on the December Priority Assets board."""

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay, play_cult
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    reactions,
    rule,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)


def test_brazen_idol_native_payment_and_public_views() -> None:
    session = play_cult(stop_after_first_choice=True, forward=True)
    request = pending_request(session)
    assert request.actor_id == "player-a"
    assert request.decision_type == "use_stratagem"
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-a") == 2
    assert rule.active(state, "cult-a:jakhals", cult.RAGE)
    assert not rule.active(state, "cult-a:goremongers", cult.RAGE)
    choices = [o.option_id for o in request.options if cult.BRAZEN.stratagem_id in o.option_id]
    assert len(choices) == 3
    (selected,) = (key for key in choices if key.endswith(cult.BLOOD))
    checkpoint = session.to_persistence_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        session.submit_option(
            request_id=request.request_id,
            result_id="cult:invalid-target",
            option_id=selected.replace("cult-a:angron", "cult-b:angron"),
        )
    assert session.to_persistence_payload() == checkpoint
    status = session.submit_option(
        request_id=request.request_id, result_id="cult:override", option_id=selected
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert state.command_point_total("player-a") == 0
    assert state.command_point_total("player-b") == 2
    assert rule.active(state, "cult-a:jakhals", cult.BLOOD)
    assert not rule.active(state, "cult-a:jakhals", cult.RAGE)
    assert not rule.active(state, "cult-a:goremongers", cult.BLOOD)
    (use,) = state.stratagem_use_records
    assert use.source_id == cult.BRAZEN.source_id
    assert use.effects_resolved
    assert use.targeted_unit_instance_ids == ("cult-a:angron",)
    assert use.command_point_transaction_id
    assert use.command_point_cost == 2
    for player in ("player-a", "player-b"):
        view = session.view(viewer_player_id=player)
        assert view["viewer_player_id"] == player
        (record,) = view["public_stratagem_use_records"]
        assert isinstance(record, dict)
        assert record["stratagem_id"] == cult.BRAZEN.stratagem_id
        assert record["command_point_cost"] == 2
    assert_exact_replay(session)


def test_titanic_idol_and_printed_distances_on_opposite_sides_of_nine_inches() -> None:
    session = play_cult(stop_after_first_choice=True, titanic=True)
    state = session.lifecycle.state
    assert state is not None
    assert rule.active(state, "cult-a:jakhals", cult.RAGE)
    assert reactions.near_idol(state, "cult-a:jakhals")
    assert not rule.active(state, "cult-a:goremongers", cult.RAGE)
    assert not reactions.near_idol(state, "cult-a:goremongers")
    assert_exact_replay(session)
