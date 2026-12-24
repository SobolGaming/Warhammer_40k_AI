"""Retained Legion of Excess shooting response on the flat component map."""

from dataclasses import replace

import pytest

from tests.support.cavalcade_detachment_fixtures import grant_cp
from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_rosters_2026_09 as rosters,
)


@pytest.mark.parametrize("accept", [True, False])
def test_overwhelming_excess_opposing_shooting_and_phase_exit(accept: bool) -> None:
    rule = source.OVERWHELMING_EXCESS
    package = rosters.catalog_package()
    catalog = package.army_catalog
    # Analytical component dispositions only. No roster or board admission.
    catalog = replace(
        catalog,
        detachments=tuple(
            replace(d, force_disposition_ids=("take-and-hold", "purge-the-foe"))
            if d.detachment_id == rule.detachment_id
            else d
            for d in catalog.detachments
        ),
    )
    d = Section02Definitions(replace(package, army_catalog=catalog), 0.0)
    battle = scene(
        d,
        (selection(d, "000001648", "target"),),
        (selection(d, "000001648", "enemy"),),
        phase=BattlePhase.SHOOTING,
        active="opponent",
        detachment_id_by_faction={"chaos-daemons": rule.detachment_id},
    )
    locate(battle, "own:target", (Pose.at(20, 10),))
    locate(battle, "foe:enemy", (Pose.at(10, 10),))
    grant_cp(battle.state, player_id="owner", amount=1)
    anchor(battle)
    session = battle.session
    assert begin(session).decision_type == "select_shooting_unit"
    choose(session, "foe:enemy", result_id="select")
    declaration = choose(session, "normal", result_id="normal")
    profile = "000001648:lash-of-slaanesh:standard"
    (row,) = (r for r in weapon_rows(declaration) if r["weapon_profile_id"] == profile)
    status = submit(session, [row], ["own:target"], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    request = begin(session)
    assert request.decision_type == "use_stratagem"
    assert request.actor_id == "owner"
    (choice,) = (o.option_id for o in request.options if rule.stratagem_id in o.option_id)
    assert "own:target" in choice
    assert not events(session, "attack_sequence_step")
    next_request = choose(
        session, choice if accept else "decline_stratagem_window", result_id="response"
    )
    snapshot = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(snapshot)
    assert session.to_persistence_payload() == snapshot
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(not accept)
    hits = [e["payload"] for e in events(session, "attack_sequence_step") if e["step"] == "hit"]
    assert len(hits) == 6
    for hit in hits:
        assert isinstance(hit, dict)
        assert hit["weapon_profile_id"] == profile
        assert hit["modifier"] == hit["capped_modifier"] == -int(accept)
        raw = hit["unmodified_roll"]
        assert isinstance(raw, int)
        assert hit["final_roll"] == max(1, raw - int(accept))
        assert hit["successful"] is (raw - int(accept) >= 2)
    if not accept:
        # The unspent CP permits a separate defensive Command Re-roll.
        assert state.current_battle_phase is BattlePhase.SHOOTING
        assert next_request.actor_id == "owner"
        assert next_request.decision_type == "use_stratagem"
        assert tuple(o.option_id for o in next_request.options) == (
            "decline_stratagem_window",
            "use-stratagem:command-reroll:target:own:target",
        )
        next_request = choose(session, "decline_stratagem_window", result_id="decline-reroll")
        assert state.command_point_total("owner") == 1
    assert next_request.decision_type == "select_charging_unit"
    assert state.current_battle_phase is BattlePhase.CHARGE
    source_id = rule.rule_ir("source target").source_id
    assert not any(
        e.source_rule_id == source_id for e in state.persisting_effects_for_unit("own:target")
    )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="excess-shooting")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() > 0
