"""24.06 Cleave on real Fight commitments and physical attack pools."""

import pytest

from tests.random_melee_helpers import (
    melee_boundary,
    random_melee_session,
    single_target_commitment_payload,
)
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import body, choose, pending
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.melee_weapon_commitment import COMMITMENT_KEY, budgets_from_commitment
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.weapon_abilities import cleave_rule_id


@pytest.mark.parametrize("random_attacks", [False, True])
@pytest.mark.parametrize("split", [False, True])
def test_cleave_belongs_to_whole_weapon(random_attacks: bool, split: bool) -> None:
    game = random_melee_session(
        game_id="order92-cleave-name-3",
        random=random_attacks,
        cleave=True,
        target_attached=not split,
        fixed_attacks=None if random_attacks else 3,
        pause_at_first_hit=True,
    )
    request = melee_boundary(game)
    if request.decision_type == "select_melee_weapon":
        (weapon,) = request.options
        choose(game, request, weapon.option_id)
        request = pending(game)
    assert request.decision_type == "submit_melee_declaration"
    payload = single_target_commitment_payload(request)
    declarations = payload["declarations"]
    assert isinstance(declarations, list)
    (raw,) = declarations
    declaration = payload_object(raw)
    weapon_id = declaration["weapon_instance_id"]
    assert isinstance(weapon_id, str)
    if random_attacks:
        (budget,) = budgets_from_commitment(body(request)[COMMITMENT_KEY]).values()
        assert budget.weapon_instance_id == weapon_id
        assert budget.roll is not None
        attacks = budget.base_attacks
        assert 1 <= attacks <= 6
    else:
        assert COMMITMENT_KEY not in body(request)
        attacks = 3
    state = game.lifecycle.state
    assert state is not None
    primary = rules_unit_view_by_id(state=state, unit_instance_id="army-beta:target-a")
    assert len(primary.alive_models()) == 5
    assert primary.is_attached_rules_unit is (not split)
    first = primary.unit_instance_id
    if split:
        second = "army-beta:target-b"
        assert attacks >= 2
        declaration["target_allocations"] = [
            {"target_unit_instance_id": first, "attacks": attacks + 1},
            {"target_unit_instance_id": second, "attacks": 1},
        ]
        before = game.lifecycle.to_payload()
        invalid = game.submit_parameterized_payload(
            request_id=request.request_id, result_id="overspend", payload=payload
        )
        assert invalid.status_kind is LifecycleStatusKind.INVALID
        details = payload_object(payload_object(invalid.payload)["proposal_validation"])
        problems = details["violations"]
        assert isinstance(problems, list)
        (problem,) = problems
        assert payload_object(problem)["violation_code"] == "split_melee_attack_count_drift"
        assert game.lifecycle.to_payload() == before
        assert pending(game) == request
        declaration["target_allocations"] = [
            {"target_unit_instance_id": first, "attacks": attacks - 1},
            {"target_unit_instance_id": second, "attacks": 1},
        ]
        expected = {first: attacks - 1, second: 1}
    else:
        expected = {first: attacks + 2}
    result = game.submit_parameterized_payload(
        request_id=request.request_id, result_id="legal", payload=payload
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
    snapshot = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(snapshot)
    assert restored.to_persistence_payload() == snapshot
    for current in (game, game.fork(), restored):
        live = current.lifecycle.state
        assert live is not None
        fight = live.fight_phase_state
        assert fight is not None
        assert fight.attack_sequence is not None
        pools = fight.attack_sequence.attack_pools
        assert len(pools) == len(expected)
        assert {pool.target_unit_instance_id: pool.attacks for pool in pools} == expected
        assert all(pool.weapon_instance_id == weapon_id for pool in pools)
        assert all((cleave_rule_id(2) in pool.targeting_rule_ids) is (not split) for pool in pools)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="cleave")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == restored.decision_record_count() > 0
