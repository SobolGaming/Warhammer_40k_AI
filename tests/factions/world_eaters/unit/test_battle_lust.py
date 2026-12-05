"""Native Charge choices and roll evidence for the v995 Battle-lust enhancement."""

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.factions.world_eaters.gameplay_helpers import events
from tests.factions.world_eaters.unit.battle_lust_scenarios import (
    ATTACHED,
    _charge_session,
    _grant_persisting_charge_reroll,
    _reach_charge,
    _resolved_roll,
    _select_charger,
    exercise_battle_lust_attached_charge_whole_roll_choice_and_replay,
    exercise_battle_lust_requires_a_living_assigned_bearer_in_the_charging_unit,
    exercise_native_catalog_battle_lust_cost_and_bearer_eligibility,
)
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.phase import GameLifecycleError


def test_native_catalog_battle_lust_cost_and_bearer_eligibility(
    development_session: LocalGameSession,
) -> None:
    exercise_native_catalog_battle_lust_cost_and_bearer_eligibility(development_session)


@pytest.mark.parametrize(
    ("blessing_active", "accept", "competing_permission"),
    [
        (True, True, "explicit-selection"),
        (True, False, "explicit-selection"),
        (True, True, "same-component-catalog"),
        (True, False, "same-component-catalog"),
        (True, True, "conditional-leaders"),
        (False, True, None),
    ],
    ids=(
        "explicit-selection-reroll",
        "explicit-selection-decline",
        "same-component-catalog-reroll",
        "same-component-catalog-decline",
        "conditional-leaders-reroll",
        "inactive-reroll",
    ),
)
def test_battle_lust_attached_charge_whole_roll_choice_and_replay(
    development_session: LocalGameSession,
    blessing_active: bool,
    accept: bool,
    competing_permission: str | None,
) -> None:
    exercise_battle_lust_attached_charge_whole_roll_choice_and_replay(
        development_session, blessing_active, accept, competing_permission
    )


def test_native_charge_preserves_standalone_one_die_reroll(
    development_session: LocalGameSession,
) -> None:
    session = _charge_session(development_session, equipped=False)
    _grant_persisting_charge_reroll(session, selections=((1,),))
    _reach_charge(session, blessing_active=False)
    _select_charger(session, ATTACHED)
    request = pending_request(session)
    assert request.decision_type == "select_dice_reroll"
    assert tuple(option.option_id for option in request.options) == ("decline", "reroll:1")
    session.submit_option(
        request_id=request.request_id, result_id="battle-lust:standalone", option_id="reroll:1"
    )
    roll = _resolved_roll(session).roll_state
    (reroll,) = roll.rerolls
    assert reroll.selected_indices == (1,)
    assert reroll.replacement_result.spec.expression.quantity == 1
    assert roll.current_values[0] == roll.original_result.values[0]
    state = session.lifecycle.state
    assert state is not None
    assert not state.stratagem_use_records


def test_native_charge_rejects_conflicting_persisting_grants(
    development_session: LocalGameSession,
) -> None:
    session = _charge_session(development_session)
    _grant_persisting_charge_reroll(
        session, selections=None, source_id="fixture:whole-charge-reroll"
    )
    _grant_persisting_charge_reroll(session, selections=((1,),))
    _reach_charge(session, blessing_active=False)
    with pytest.raises(
        GameLifecycleError, match="Charge reroll permissions must offer the same dice choices"
    ):
        _select_charger(session, ATTACHED)
    assert not events(session, "charge_roll_started")


@pytest.mark.parametrize("scope", ["unassigned", "dead-bearer", "solo"])
def test_battle_lust_requires_a_living_assigned_bearer_in_the_charging_unit(
    development_session: LocalGameSession, scope: str
) -> None:
    exercise_battle_lust_requires_a_living_assigned_bearer_in_the_charging_unit(
        development_session, scope
    )
