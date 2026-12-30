"""An interrupted Daemonic Manifestation spends its D3 only once."""

from copy import deepcopy
from dataclasses import replace
from typing import cast

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import enrapturess_config, resume
from tests.order83_revival_helpers import revival_proposal
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_request import DecisionRequestPayload
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import army_rule
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.return_placement_legality import validate_model_placement_endpoints
from warhammer40k_core.engine.unit_coherency import assert_battlefield_rules_units_in_coherency
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize(("seed", "packets"), [("01", 1), ("02", 2)])
def test_manifestation_battleline_alternatives(seed: str, packets: int) -> None:
    cfg = epitome_daemonettes_config(attached=True)
    assert cfg.army_catalog is not None
    ours, theirs = cfg.army_muster_requests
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
            catalog=cfg.army_catalog, request=chosen
        ).roster_unit_point_values(),
        points_source_package_id=theirs.points_source_package_id,
    )
    cfg = replace(cfg, army_muster_requests=(ours, theirs), private_rng_seed=seed * 32)
    assert all(x.roster_legality_required for x in cfg.army_muster_requests)
    poses = {
        "epitome": (Pose.at(27.8, 55),),
        "daemonettes": tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
        "belakor": (Pose.at(22, 5.25),),
        "claws": tuple(Pose.at(30 + i * 1.30, y) for y in (53.3, 52) for i in range(5)),
    }
    life, u = formation_model_scene(
        config=cfg, poses=poses, battle_phase=BattlePhase.FIGHT, turn_player_id="player-b"
    )
    state = life.state
    assert state is not None
    scenario = battlefield_scenario_for_state(state=state)
    board = scenario.battlefield_state
    desc = state.ruleset_descriptor_for_runtime_policy()
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=desc,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="Shadow",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=desc)
    target = "attached-unit:" + u["daemonettes"].unit_instance_id
    (bearer,) = u["epitome"].own_model_ids()
    victim = u["daemonettes"].own_model_ids()[-1]
    placement = board.model_placement_by_id(victim)
    before = model_by_id(state=state, model_instance_id=bearer).initial_wounds - 1
    dice = DiceRollManager(state.private_rng_seed, event_log=life.decision_controller.event_log)
    # Swallow Energy prevents the first point on the successful Battle-shock branch.
    for i in range(packets):
        one_packet(
            life,
            target,
            bearer,
            initial=before + 1,
            lost=1,
            key="fixture:prior:" + bearer + str(i),
            dice=dice,
        )
    assert model_by_id(state=state, model_instance_id=bearer).current_wounds == before
    one_packet(
        life, target, victim, initial=1, lost=1, key="fixture:prior:" + victim + "0", dice=dice
    )
    assert len(events(life, "model_destroyed")) == 1
    assert_battlefield_rules_units_in_coherency(
        scenario=battlefield_scenario_for_state(state=state), ruleset_descriptor=desc
    )
    assert army_rule.unit_within_shadow_of_chaos(
        state=state, player_id="player-a", unit_instance_id=target
    )
    session = formation_session(life)
    req = begin(session)
    marker = "chaos_daemons_daemonic_manifestation_revival_pending"
    assert begin(resume(session)) == req
    if seed == "01":
        assert req.decision_type == "submit_movement_proposal"
        assert not events(life, marker)
        assert not events(life, "healing_resolved")
        return
    assert req.decision_type == "select_healing_model"
    (mark,) = events(life, marker)
    data = payload_object(mark.payload)
    assert payload_object(data["d3_result"])["value"] == 3
    assert data["player_id"] == req.actor_id == "player-a"
    assert data["decision_request_id"] == req.request_id
    assert data["eligible_destroyed_model_ids"] == [victim]
    opts = {payload_text(payload_object(o.payload)["selection_kind"]): o for o in req.options}
    assert len(req.options) == 3
    assert set(opts) == {"finish", "heal_wound", "revive_model"}
    assert payload_object(opts["heal_wound"].payload)["model_instance_id"] == bearer
    assert payload_object(opts["revive_model"].payload)["model_instance_id"] == victim
    (destroyed,) = events(life, "model_destroyed")
    assert payload_object(destroyed.payload)["destroyed_model_placement"] == placement.to_payload()
    assert placement.model_instance_id == victim
    for kind, opt in opts.items():
        branch = resume(session)
        nxt = choose(branch, opt.option_id, result_id="choose-" + kind)
        if kind == "revive_model":
            assert nxt.decision_type == "submit_healing_revival_placement"
            branch = resume(branch)
            old = branch.lifecycle.to_payload()
            bad = branch.submit_parameterized_payload(
                request_id=nxt.request_id,
                result_id="far",
                payload=revival_proposal(nxt, placement, Pose.at(1, 1)),
            )
            assert bad.status_kind is LifecycleStatusKind.INVALID
            assert branch.lifecycle.to_payload() == old
            result = branch.submit_parameterized_payload(
                request_id=nxt.request_id,
                result_id="return",
                payload=revival_proposal(nxt, placement, placement.pose),
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID
            nxt = begin(branch)
        assert nxt.decision_type != "select_healing_model"
        assert events(branch.lifecycle, marker) == (mark,)
        (completion,) = events(branch.lifecycle, "healing_resolved")
        steps = payload_object(payload_object(completion.payload)["effect"])["resolved_steps"]
        assert isinstance(steps, list)
        assert [payload_object(v)["step_kind"] for v in steps] == (
            [kind] if kind == "finish" else [kind, "no_effect", "no_effect"]
        )
        if kind == "heal_wound":
            check_healing_links(branch.lifecycle)
        restored = resume(branch)
        after = restored.lifecycle.state
        assert after is not None
        assert model_by_id(state=after, model_instance_id=bearer).current_wounds == before + int(
            kind == "heal_wound"
        )
        assert model_by_id(state=after, model_instance_id=victim).current_wounds == int(
            kind == "revive_model"
        )
        replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id=kind)).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == 1 + int(kind == "revive_model")
        # Leave the submitted option and result untouched. Mutate all copies of
        # the other option together so the ledger remains internally consistent.
        unchosen = opts["heal_wound" if kind == "finish" else "finish"]
        mutations = ["missing", "target", "boolean"]
        if kind == "heal_wound":
            mutations.append("inventory")
        for mutation in mutations:
            forged = deepcopy(branch.lifecycle.to_payload())
            decisions = forged["decisions"]
            copies = [
                r["request"]
                for r in decisions["records"]
                if r["request"]["request_id"] == req.request_id
            ]
            for row in decisions["event_log"]:
                if row["event_type"] == "decision_requested":
                    issued = payload_object(row["payload"])
                elif row["event_type"] == "decision_recorded":
                    issued = payload_object(payload_object(row["payload"])["request"])
                else:
                    continue
                if issued["request_id"] == req.request_id:
                    copies.append(cast(DecisionRequestPayload, issued))
            assert len(copies) == 3
            for recorded in copies:
                options = recorded["options"]
                (other,) = (o for o in options if o["option_id"] == unchosen.option_id)
                offer = payload_object(other["payload"])
                if mutation == "inventory":
                    alive = u["daemonettes"].own_model_ids()[-2]
                    payload_object(recorded["payload"])["legal_model_ids"] = [alive]
                    for candidate in options:
                        body = payload_object(candidate["payload"])
                        if body["selection_kind"] == "heal_wound":
                            continue
                        body["legal_model_ids"] = [alive]
                        if body["model_instance_id"] == victim:
                            candidate["option_id"] = candidate["option_id"].replace(victim, alive)
                            body["model_instance_id"] = alive
                elif mutation == "missing":
                    options.remove(other)
                elif mutation == "target":
                    offer["target_unit_instance_id"] = u["claws"].unit_instance_id
                else:
                    source = payload_object(offer["source_context"])
                    assert source["allow_revival_finish"] is True
                    source["allow_revival_finish"] = 1
            reason = (
                "Recorded revival inventory"
                if mutation == "inventory"
                else "Recorded healing options"
            )
            with pytest.raises(GameLifecycleError, match=reason):
                GameLifecycle.from_payload(forged)
        for event_type, field in ((marker, "player_id"), ("healing_resolved", "completed")):
            raw = deepcopy(branch.lifecycle.to_payload())
            (event,) = (e for e in raw["decisions"]["event_log"] if e["event_type"] == event_type)
            payload_object(event["payload"])[field] = "player-b" if field == "player_id" else False
            with pytest.raises(GameLifecycleError, match="Daemonic Manifestation"):
                GameLifecycle.from_payload(raw)


def one_packet(
    life: GameLifecycle,
    target: str,
    victim: str,
    *,
    initial: int,
    lost: int,
    key: str,
    dice: DiceRollManager,
) -> None:
    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplicationProgress,
        continue_mortal_wound_application,
        model_by_id,
    )
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )

    state = life.state
    assert state is not None
    assert state.current_battle_phase is not None
    assert model_by_id(state=state, model_instance_id=victim).current_wounds == initial
    prior = continue_mortal_wound_application(
        state=state,
        decisions=life.decision_controller,
        request_id=key,
        dice_manager=dice,
        progress=MortalWoundApplicationProgress.start(
            application_id=key,
            source_rule_id="fixture:prior-wounds",
            source_context={"source_kind": "fixture"},
            target_unit_instance_id=target,
            defender_player_id="player-a",
            mortal_wounds=lost,
            spill_over=False,
            priority_model_ids=(victim,),
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id="player-b",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=state.current_battle_phase,
                source_step="fixture",
            ),
        ),
    )
    assert prior.request is None
    assert prior.application is not None


def check_healing_links(life: GameLifecycle) -> None:
    from warhammer40k_core.engine.event_log import EventLog
    from warhammer40k_core.engine.healing_completion_history import validate_completed_healing

    records = life.decision_controller.records
    rows = deepcopy(life.to_payload()["decisions"]["event_log"])
    first = next(i for i, row in enumerate(rows) if row["event_type"] == "healing_step_resolved")
    end = next(i for i, row in enumerate(rows) if row["event_type"] == "healing_resolved")
    history = EventLog.from_payload(rows).records
    validate_completed_healing(history[: first + 1], records)
    with pytest.raises(GameLifecycleError, match="missing after terminal"):
        validate_completed_healing(history[:end], records)
    with pytest.raises(GameLifecycleError, match="lacks a current selection"):
        validate_completed_healing(history + history[first : end + 1], records)
    step = payload_object(payload_object(rows[first]["payload"])["step"])
    completed = payload_object(payload_object(rows[end]["payload"])["effect"])["resolved_steps"]
    assert isinstance(completed, list)
    for entry in (step, payload_object(completed[0])):
        entry.update(request_id=None, result_id=None)
    with pytest.raises(GameLifecycleError, match="lost its selection"):
        validate_completed_healing(EventLog.from_payload(rows).records, records)
