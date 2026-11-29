"""Exercise enemy Dark Master Shadow through the native Battle-shock window."""

import pytest

from tests.factions.chaos_daemons.integration.test_disease_of_mirth import (
    BELAKOR,
    BILEPIPER,
    BLOODLETTERS,
    _formation,  # pyright: ignore[reportPrivateUsage]
    _models,  # pyright: ignore[reportPrivateUsage]
    _with_dark_master,  # pyright: ignore[reportPrivateUsage]
)
from tests.factions.chaos_daemons.integration.test_disease_of_mirth import (
    disease_definitions as disease_definitions,
)
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.battle_shock_batch04 import health
from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.catalog_fight_start_battle_shock import TARGETS_EVENT
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    army_rule,
    shadow_objective_authority,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.july_faction_packs_2026_07 import (  # noqa: E501
    sloppity_bilepiper_disease_of_mirth as mirth,
)


@pytest.mark.parametrize(
    ("belakor_xy", "overlap", "seed", "under_terror", "passes"),
    [
        pytest.param((23.4, 15.1), False, 1, True, False, id="dark-master-only"),
        pytest.param((12.5, 22.0), False, 1, False, False, id="outside-aura"),
        pytest.param((23.4, 15.1), True, 1, True, False, id="overlapping-terror"),
        pytest.param((23.4, 15.1), False, 3, True, True, id="pass-in-dark-master"),
    ],
)
def test_fight_dark_master_applies_terror_to_enemy(
    disease_definitions: Section02Definitions,
    belakor_xy: tuple[float, float],
    overlap: bool,
    seed: int,
    under_terror: bool,
    passes: bool,
) -> None:
    definitions = _with_dark_master(disease_definitions)
    target_id = "foe:target"
    battle = scene(
        definitions,
        (selection(definitions, BILEPIPER, "piper"), selection(definitions, BELAKOR, "bel")),
        (selection(definitions, BLOODLETTERS, "target"),),
        phase=BattlePhase.CHARGE,
        active="owner",
        seed="roll-review:dark-master",
        rng_seed_label=f"review:edge-seed:{seed}",
    )
    if overlap:
        assert battle.state.mission_setup is not None
        home = min(battle.state.mission_setup.objective_markers, key=lambda marker: marker.x_inches)
        x, y = home.x_inches, home.y_inches
        target_xy, piper_xy = (x + 1.7, y + 10), (x + 3.3, y + 8.15)
        belakor_xy = (x - 2.4, y + 12.1)
    else:
        target_xy, piper_xy = (27.5, 13.0), (27.5, 20.5)
    locate(battle, target_id, _formation(*target_xy))
    locate(battle, "own:bel", (Pose.at(*belakor_xy),))
    locate(battle, "own:piper", (Pose.at(*piper_xy),))
    anchor(battle)
    assert army_rule.shadow_regions_for_player(state=battle.state, player_id="owner") == (
        army_rule.ShadowRegion.OWN_DEPLOYMENT_ZONE,
    )

    assert (
        shadow_objective_authority.unit_intersects_deployment_zones(
            state=battle.state, unit_instance_id=target_id, player_id="owner", owner_zone=True
        )
        is overlap
    )
    (belakor,) = _models(battle, "own:bel")
    distance = min(
        shapely_backend.base_footprint_distance(belakor.base, belakor.pose, model.base, model.pose)
        for model in _models(battle, target_id)
    )
    assert (distance <= 6) is under_terror
    assert not army_rule.unit_within_shadow_of_chaos(
        state=battle.state, player_id="opponent", unit_instance_id=target_id
    )

    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    before = health(session, target_id)
    pending = begin(session)
    if pending.decision_type == "select_charging_unit":
        pending = choose(session, "complete_charge_phase", result_id="dark-master:charge")
    (targeting,) = events(session, TARGETS_EVENT)
    assert targeting["source_rule_id"] == mirth.SOURCE_ID
    assert targeting["targets"] == [target_id]
    (row,) = events(session, "battle_shock_test_resolved")
    outcome = row["battle_shock_result"]
    assert isinstance(outcome, dict)
    modified = outcome["modified_roll"]
    assert isinstance(modified, dict)
    modifiers = modified["modifiers"]
    assert isinstance(modifiers, list)
    assert len(modifiers) == int(under_terror)
    if under_terror:
        (modifier,) = modifiers
        assert isinstance(modifier, dict)
        assert modifier["source_id"] == army_rule.JULY_SOURCE_RULE_ID
        assert modifier["operand"] == -1
    assert (
        army_rule.unit_within_shadow_of_chaos(
            state=battle.state, player_id="owner", unit_instance_id=target_id
        )
        is under_terror
    )
    assert outcome["passed"] is passes

    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="enemy-dark-master"))
        .run()
        .reproduced_exactly
    )
    for current in (session, restored):
        request = pending
        if under_terror and not passes:
            assert request.decision_type == "select_mortal_wound_model"
            assert request.actor_id == "opponent"
            for index in range(3):
                if request.decision_type != "select_mortal_wound_model":
                    break
                request = choose(
                    current, request.options[0].option_id, result_id=f"dark-master:wound:{index}"
                )
            (applied,) = events(current, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
            assert applied["source_rule_id"] == army_rule.JULY_SOURCE_RULE_ID
            assert applied["player_id"] == "owner"
            assert applied["target_unit_instance_id"] == target_id
            d3 = applied["d3_result"]
            assert isinstance(d3, dict)
            amount = d3["value"]
            assert type(amount) is int
            assert 1 <= amount <= 3
            assert health(current, target_id) == before - amount
        else:
            assert events(current, "chaos_daemons_daemonic_terror_mortal_wounds_pending") == []
            assert events(current, "chaos_daemons_daemonic_terror_mortal_wounds_applied") == []
            assert health(current, target_id) == before
        assert request.decision_type == "submit_movement_proposal"
    assert restored.to_persistence_payload() == session.to_persistence_payload()
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="enemy-dark-master-resolved"))
        .run()
        .reproduced_exactly
    )
