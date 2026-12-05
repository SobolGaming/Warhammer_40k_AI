"""Native v995 Berzerker Warband Blessings reroll controls."""

from __future__ import annotations

import json

import pytest
from tests.factions.world_eaters.unit.favoured_of_khorne_scenarios import (
    NO_BLESSING,
    build_development_catalog,
    exercise_favoured_native_blessings_roll,
    favoured_session,
    reach_player_a_blessings,
    submit_blessings_choice,
)
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.dice import DiceRollState
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.sequencing import SEQUENCING_DECISION_TYPE
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_favoured_of_khorne_v995 as source,
)

_ANGRON_SOURCE = pack.WRATHFUL_PRESENCE_MODES[pack.BLOOD_GODS_FAVOUR_MODE].source_id


@pytest.fixture(scope="module")
def development_catalog() -> CanonicalCatalogPackage:
    return build_development_catalog()


@pytest.mark.parametrize("off_board", [False, True], ids=["deployed", "strategic-reserves"])
def test_favoured_native_blessings_roll(
    development_catalog: CanonicalCatalogPackage, off_board: bool
) -> None:
    exercise_favoured_native_blessings_roll(development_catalog, off_board)


def _start_angron_mode(session: LocalGameSession) -> DecisionRequest:
    request = reach_player_a_blessings(session, off_board=False)
    assert pack.BLOOD_GODS_FAVOUR_MODE in {option.option_id for option in request.options}
    status = submit_blessings_choice(session, request, pack.BLOOD_GODS_FAVOUR_MODE)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    return pending_request(session)


@pytest.fixture(scope="module")
def combined_session(development_catalog: CanonicalCatalogPackage) -> LocalGameSession:
    session = favoured_session(development_catalog, include_angron=True)
    assert _start_angron_mode(session).decision_type == SEQUENCING_DECISION_TYPE
    return session


def _select_indices(
    session: LocalGameSession,
    *,
    reroll_source: str,
    cap: int,
    expected_values: DiceRollState,
    selected: tuple[int, ...],
) -> DecisionRequest:
    request = pending_request(session)
    roll_id = expected_values.original_result.roll_id
    assert isinstance(request.payload, dict)
    assert request.payload["source_rule_id"] == reroll_source
    assert request.payload["maximum_reroll_dice"] == cap
    assert request.payload["roll_id"] == roll_id
    assert request.payload["current_values"] == list(expected_values.current_values)
    assert request.payload["selected_indices"] == []
    assert {option.option_id for option in request.options} == {
        "finish",
        *(
            f"add-die-{index}"
            for index in range(len(expected_values.current_values))
            if index not in expected_values.rerolled_indices()
        ),
    }
    for index in selected:
        status = submit_blessings_choice(session, request, f"add-die-{index}")
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = pending_request(session)
        assert f"add-die-{index}" not in {option.option_id for option in request.options}
    eligible_dice = len(expected_values.current_values) - len(expected_values.rerolled_indices())
    if len(selected) == min(cap, eligible_dice):
        assert tuple(option.option_id for option in request.options) == ("finish",)
    if not selected:
        assert request.option_by_id("finish").label == "Keep all dice"
    assert (
        latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
        == expected_values
    )
    status = submit_blessings_choice(session, request, "finish")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    return pending_request(session)


@pytest.mark.parametrize(
    ("first_source", "first_cap", "first_picks", "second_source", "second_cap", "second_picks"),
    [
        (_ANGRON_SOURCE, 6, (0, 1, 2, 3, 4, 5), source.SOURCE_ID, 2, (6, 7)),
        (source.SOURCE_ID, 2, (6, 7), _ANGRON_SOURCE, 6, (0, 1, 2, 3, 4, 5)),
        (source.SOURCE_ID, 2, (), _ANGRON_SOURCE, 6, (2,)),
    ],
    ids=["angron-first", "favoured-first", "decline-favoured"],
)
def test_combined_blessings_rerolls_share_one_native_roll(
    combined_session: LocalGameSession,
    first_source: str,
    first_cap: int,
    first_picks: tuple[int, ...],
    second_source: str,
    second_cap: int,
    second_picks: tuple[int, ...],
) -> None:
    session = combined_session.fork()
    order = pending_request(session)
    assert order.decision_type == SEQUENCING_DECISION_TYPE
    assert order.actor_id == "player-a"
    assert {option.label for option in order.options} == {
        "Favoured of Khorne",
        "The Blood God's Favour",
    }
    (choice_index,) = (
        index
        for index, option in enumerate(order.options, 1)
        if option.option_id.endswith(f":{first_source}")
    )
    status = submit_blessings_choice(session, order, str(choice_index))
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    first = pending_request(session)
    assert isinstance(first.payload, dict)
    roll_id = first.payload["roll_id"]
    assert isinstance(roll_id, str)
    original = latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
    assert original.rerolls == ()
    second = _select_indices(
        session,
        reroll_source=first_source,
        cap=first_cap,
        expected_values=original,
        selected=first_picks,
    )
    first_result = latest_roll_state(
        decisions=session.lifecycle.decision_controller, roll_id=roll_id
    )
    assert first_result.rerolled_indices() == first_picks
    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    session = LocalGameSession.from_persistence_payload(checkpoint)
    assert pending_request(session) == second

    final_request = _select_indices(
        session,
        reroll_source=second_source,
        cap=second_cap,
        expected_values=first_result,
        selected=second_picks,
    )
    final = latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
    assert final.original_result == original.original_result
    assert tuple(row.selected_indices for row in final.rerolls) == tuple(
        picks for picks in (first_picks, second_picks) if picks
    )
    assert isinstance(final_request.payload, dict)
    assert final_request.payload["roll_state"] == final.to_payload()
    assert final_request.payload["dice_values"] == list(final.current_values)
    status = submit_blessings_choice(session, final_request, NO_BLESSING)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    artifact = ReplayArtifact.from_payload(
        session.replay_artifact(artifact_id=f"combined:{first_source}")
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def test_angron_only_keeps_native_six_die_selection(
    development_catalog: CanonicalCatalogPackage,
) -> None:
    session = favoured_session(development_catalog, include_angron=True, include_favoured=False)
    request = _start_angron_mode(session)
    assert request.decision_type == "select_faction_rule_battle_round_option"
    assert isinstance(request.payload, dict)
    roll_id = request.payload["roll_id"]
    assert isinstance(roll_id, str)
    original = latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
    final = _select_indices(
        session,
        reroll_source=_ANGRON_SOURCE,
        cap=6,
        expected_values=original,
        selected=(0, 1, 2, 3, 4, 5),
    )
    assert isinstance(final.payload, dict)
    assert final.payload["effect_kind"] == army_rule.BLESSINGS_OF_KHORNE_EFFECT_KIND
