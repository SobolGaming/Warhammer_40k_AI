from copy import deepcopy
from dataclasses import replace
from typing import cast

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import resume
from tests.factions.chaos_daemons.slimux import slimux_config
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase11c_command_phase_helpers import (
    destroy_models_with_recorded_mortal_wounds,
)
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.return_placement_legality import (
    validate_model_placement_endpoints,
)
from warhammer40k_core.engine.unit_coherency import (
    assert_battlefield_rules_units_in_coherency,
)
from warhammer40k_core.geometry.pose import Pose


def test_regenerate_surviving_sibling() -> None:
    cfg = slimux_config(attached=True)
    a, b = cfg.army_muster_requests
    leader_pick, beast_pick = a.unit_selections
    assert cfg.army_catalog is not None
    from warhammer40k_core.engine.wargear_selections import ModelProfileSelection

    two = replace(
        beast_pick,
        model_profile_selections=(ModelProfileSelection("000001134:beasts-of-nurgle", 2),),
    )
    tmp = replace(
        a, points_source_package_id=None, unit_points=(), unit_selections=(leader_pick, two)
    )
    cost = calculate_mfm_army_points(catalog=cfg.army_catalog, request=tmp)
    assert [(r.datasheet_id, r.total_points) for r in cost.unit_lines] == [
        ("000001466", 120),
        ("000001134", 150),
    ]
    a = replace(
        tmp,
        points_source_package_id=a.points_source_package_id,
        unit_points=cost.roster_unit_point_values(),
    )
    cfg = replace(cfg, army_muster_requests=(a, b), private_rng_seed="01" * 32)
    assert not cfg.allow_legacy_non_strict_rosters
    assert a.roster_legality_required
    assert b.roster_legality_required
    life, u = formation_model_scene(
        config=cfg,
        poses={
            "horticulous-slimux": (Pose.at(29.5, 55),),
            "beasts-of-nurgle": (Pose.at(33, 55), Pose.at(33, 52.5)),
            "belakor": (Pose.at(38.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    st = life.state
    assert st is not None
    board = st.battlefield_state
    assert board is not None
    scenario = battlefield_scenario_for_state(state=st)
    rules = st.ruleset_descriptor_for_runtime_policy()
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=rules,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="Aura",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=rules)

    beast = u["beasts-of-nurgle"]
    survivor, fallen = beast.own_model_ids()
    (leader,) = u["horticulous-slimux"].own_model_ids()
    group = "attached-unit:" + beast.unit_instance_id
    destroy_models_with_recorded_mortal_wounds(
        state=st,
        decisions=life.decision_controller,
        unit_instance_id=group,
        model_instance_ids=(fallen,),
        application_id="lost-sibling",
        destroying_player_id="player-b",
    )
    prior_damage(life, group, survivor, initial=7, lost=3, key="wounded-sibling")
    pending = life.advance_until_decision_or_terminal().decision_request
    assert pending is not None
    assert pending.decision_type == "select_shooting_unit"
    s = resume(session_from_casualty_checkpoint(life))
    assert not events(s.lifecycle, "healing_resolved")
    q = begin(s)
    assert q.decision_type == "select_shooting_unit"
    q = choose(s, "complete_shooting_phase", result_id="end")
    assert q.decision_type == "select_charging_unit"
    (heal,) = events(s.lifecycle, "healing_resolved")
    effect = payload_object(payload_object(heal.payload)["effect"])
    assert (
        effect["source_rule_id"]
        == "40k-app:v1008:chaos-daemons:beasts-of-nurgle:000001134:grotesque-regeneration"
    )
    assert effect["target_unit_instance_id"] == group
    assert payload_object(effect["source_context"])["healing_model_instance_id"] == survivor
    raw_steps = effect["resolved_steps"]
    assert isinstance(raw_steps, list)
    steps = [payload_object(row) for row in raw_steps]
    assert len(steps) == 3
    assert all(
        step["model_instance_id"] == survivor and step["step_kind"] == "heal_wound"
        for step in steps
    )
    s = resume(s)
    state = s.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert model_by_id(state=state, model_instance_id=survivor).current_wounds == 7
    assert state.battlefield_state.model_placement_or_none(fallen) is None
    assert state.battlefield_state.model_placement_or_none(leader) is not None

    from warhammer40k_core.adapters.local_session import (
        LocalGameSession,
        LocalGameSessionPersistenceError,
    )
    from warhammer40k_core.engine.healing import HealingEffect, HealingEffectPayload

    original = payload_object(s.to_persistence_payload())
    assert s.lifecycle.to_payload() == original["lifecycle"]
    assert (
        GameLifecycle.from_payload(deepcopy(s.lifecycle.to_payload())).to_payload()
        == original["lifecycle"]
    )
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(original)).to_persistence_payload()
        == original
    )
    assert [(i["starting_wounds_remaining"], i["final_wounds_remaining"]) for i in steps] == [
        (4, 5),
        (5, 6),
        (6, 7),
    ]
    assert HealingEffect.from_payload(cast(HealingEffectPayload, effect)).to_payload() == effect
    for mid in (fallen, leader):
        altered = deepcopy(original)
        saved = cast(GameLifecyclePayload, payload_object(altered["lifecycle"]))
        (event,) = [
            e for e in saved["decisions"]["event_log"] if e["event_type"] == "healing_resolved"
        ]
        changed = cast(
            HealingEffectPayload, payload_object(payload_object(event["payload"])["effect"])
        )
        changed["resolved_steps"][1]["model_instance_id"] = mid
        with pytest.raises(GameLifecycleError, match="Single-model healing choice drifted"):
            HealingEffect.from_payload(changed)
        with pytest.raises(LocalGameSessionPersistenceError, match="content hash"):
            LocalGameSession.from_persistence_payload(altered)
        with pytest.raises(GameLifecycleError, match=r"(?i)heal"):
            GameLifecycle.from_payload(saved)


def prior_damage(
    life: GameLifecycle, target: str, victim: str, *, initial: int, lost: int, key: str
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
    assert model_by_id(state=state, model_instance_id=victim).current_wounds == initial - lost
    assert len(events(life, "model_destroyed")) == 1
