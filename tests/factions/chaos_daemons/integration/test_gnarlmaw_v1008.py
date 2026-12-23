"""December Fortification engagement targeting with real Psychic choices."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import (
    formation_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import events, exact_restore
from tests.factions.chaos_daemons.slimux import slimux_config
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("mixed", [False, True])
def test_gnarlmaw_engaged_enemy(mixed: bool) -> None:
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import finish_attacks, shooting_request, weapon_rows
    from tests.support.section10_fixtures import accepted_pools, submit
    from warhammer40k_core.engine.shooting_targets import FORTIFICATION_ENGAGEMENT_RULE_ID

    # The stock Gnarlmaw uses the disclosed nominal footprint in the December catalog.
    life, units = formation_scene(
        config=replace(
            slimux_config(attached=False, gnarlmaw=True, opposed_casters=True),
            private_rng_seed="01" * 32,
        ),
        origins={
            "horticulous-slimux": Pose.at(5, 55),
            "beasts-of-nurgle": Pose.at(30, 52) if mixed else Pose.at(9, 55),
            "feculent-gnarlmaw": Pose.at(34, 55),
            "changecaster": Pose.at(18, 55),
            "enemy": Pose.at(30, 55),
            "belakor": Pose.at(25, 49),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    fort = units["feculent-gnarlmaw"]
    assert any(
        a.source_id == "40k-app:v1008:chaos-daemons:feculent-gnarlmaw:000001470:fortification"
        for a in fort.datasheet_abilities
    )
    session = formation_session(life)
    start = begin(session)
    assert start.decision_type == "select_shooting_unit", start.decision_type
    req = shooting_request(session, units["changecaster"].unit_instance_id)
    (row,) = (
        i for i in weapon_rows(req) if i["weapon_profile_id"] == "000001462:arcane-fireball:1"
    )
    target = units["enemy"].unit_instance_id
    assert life.state is not None
    engaged = set(
        current_physically_engaged_enemy_rules_unit_ids(state=life.state, unit_instance_id=target)
    )
    expected_ids = {fort.unit_instance_id}
    if mixed:
        expected_ids.add(units["beasts-of-nurgle"].unit_instance_id)
    assert engaged == expected_ids
    before = life.to_payload()
    result = submit(session, [row], [target], "normal")
    if mixed:
        assert result.status_kind is LifecycleStatusKind.INVALID, result.message
        assert life.to_payload() == before
        target = units["belakor"].unit_instance_id
        result = submit(session, [row], [target], "normal", result_id="alternative")
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    (pool,) = accepted_pools(session)
    assert pool["target_unit_instance_id"] == target
    assert pool["hit_roll_modifier"] == (0 if mixed else -1)
    if not mixed:
        exact_restore(life)
        for index in range(3):
            decision = begin(session)
            assert decision.decision_type == "select_psychic_attack_modifier_ignores"
            assert decision.actor_id == "player-a"
            payload = payload_object(decision.payload)
            assert payload["target_unit_instance_id"] == target
            assert payload["attacker_model_instance_id"] == row["model_instance_id"]
            assert payload["hit_roll_modifier"] == -1
            choice = "ignore-detrimental-modifiers" if index == 1 else "keep-all-modifiers"
            choose(session, choice, result_id=f"fortification-{index}")
    finish_attacks(session)
    hits = [
        payload_object(step["payload"])
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "hit"
    ]
    assert len(hits) == 3
    expected = [0, 0, 0] if mixed else [-1, 0, -1]
    assert [hit["capped_modifier"] for hit in hits] == expected
    if not mixed:
        for hit, value in zip(hits, expected, strict=True):
            selection = payload_object(hit["psychic_modifier_selection"])
            assert selection["effective_hit_roll_modifier"] == value
            modifiers = selection["modifiers"]
            assert isinstance(modifiers, list)
            (modifier,) = modifiers
            provenance = payload_object(payload_object(modifier)["modifier"])
            assert provenance["source_id"] == FORTIFICATION_ENGAGEMENT_RULE_ID
            assert provenance["operand"] == -1
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="gnarlmaw-engagement"))
        .run()
        .reproduced_exactly
    )
