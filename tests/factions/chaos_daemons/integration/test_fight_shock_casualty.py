"""Fight-start eligibility uses opening status, even after later casualties."""

from copy import deepcopy
from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene
from tests.factions.chaos_daemons.december_game import (
    december_config_with_cavalry,
    events,
    exact_restore,
)
from tests.factions.chaos_daemons.hellflayers import leave_one_wound
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.psychic_modifier_helpers import submit_fixture_request
from tests.support.sorcerer_native import native_choice
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.catalog_fight_start_battle_shock import (
    TARGETS_EVENT,
    phase_start_shock_ids,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.return_placement_legality import (
    validate_model_placement_endpoints,
)
from warhammer40k_core.engine.unit_coherency import assert_battlefield_rules_units_in_coherency
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose


def _unit(config: GameConfig, slug: str, points: int) -> PlayerArmyListUnit:
    sheet = config.army_catalog.datasheet_by_id("csm-v1008:" + slug)
    return PlayerArmyListUnit(
        declared_points=points,
        selection=UnitMusterSelection(
            unit_selection_id=slug,
            datasheet_id=sheet.datasheet_id,
            model_profile_selections=tuple(
                ModelProfileSelection(c.model_profile_id, c.min_models) for c in sheet.composition
            ),
        ),
    )


def _injured_thralls() -> GameLifecycle:

    config, roster = december_config_with_cavalry()
    assert roster.warlord_selection is not None
    (belakor,) = (u for u in roster.units if u.selection.unit_selection_id == "belakor")
    lord = replace(belakor, selection=replace(belakor.selection, unit_selection_id="alpha-lord"))
    damaged = ("cultist-firebrand", "chaos-lord", "master-of-possession")
    allies = tuple(
        _unit(config, k, v)
        for k, v in zip((*damaged, "dark-apostle"), (45, 95, 65, 70), strict=True)
    )
    opponent = replace(
        roster,
        army_list_id="flame-opponent",
        provenance=replace(roster.provenance, source_format="test-variant-of-december-cavalcade"),
        detachment_selection=replace(roster.detachment_selection, enhancement_ids=()),
        units=(lord, *allies),
        declared_total_points=lord.declared_points + sum(a.declared_points for a in allies),
        warlord_selection=replace(
            roster.warlord_selection,
            unit_selection_id="alpha-lord",
            source_id="player-army-list:flame-opponent:warlord",
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    alpha = army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=opponent, army_id="alpha", player_id="player-a"
    )
    raptors = _unit(config, "raptors", 105)
    legion = replace(
        roster,
        army_list_id="legion-stock-references",
        provenance=replace(roster.provenance, source_format="test-variant-of-december-cavalcade"),
        units=(belakor, raptors),
        declared_total_points=belakor.declared_points + raptors.declared_points,
        detachment_selection=replace(roster.detachment_selection, enhancement_ids=()),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    beta = army_muster_request_from_player_army_list(
        catalog=config.army_catalog, army_list=legion, army_id="cav", player_id="player-b"
    )
    assert alpha.roster_legality_required
    assert beta.roster_legality_required
    layout = "purge-the-foe-vs-purge-the-foe-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{layout}",
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        attacker_force_disposition_id=alpha.force_disposition_id,
        defender_player_id="player-b",
        defender_force_disposition_id=beta.force_disposition_id,
    )

    # Only the Master of Possession is in engagement range of the Raptors.
    positions = tuple(19.7 + 1.7 * i for i in range(3))
    life, units = formation_model_scene(
        config=replace(config, army_muster_requests=(alpha, beta), mission_setup=mission),
        poses={
            "raptors": tuple(Pose.at(2 + i * 1.6, 1.0) for i in range(5)),
            "alpha-lord": (Pose.at(40, 3),),
            **{k: (Pose.at(16 - i * 2.1, 1.0),) for i, k in enumerate(damaged)},
            "belakor": (Pose.at(40, 57),),
            "dark-apostle": tuple(Pose.at(x, 1.0) for x in positions),
        },
        deep_strike_units=1,
        battle_phase=BattlePhase.COMMAND,
        turn_player_id="player-a",
    )

    assert life.state is not None
    scenario = battlefield_scenario_for_state(state=life.state)
    descriptor = life.state.ruleset_descriptor_for_runtime_policy()
    board = scenario.battlefield_state
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=descriptor,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="Demagogue",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=descriptor)
    for k in damaged:
        unit = units[k]
        (m,) = unit.own_models
        leave_one_wound(
            life,
            unit.unit_instance_id,
            m.model_instance_id,
            initial=m.current_wounds,
            key="fixture:prior-damage-" + k,
        )
    return life


def test_fight_start_shock_survives_sacrificial_dagger_casualty() -> None:
    life = _injured_thralls()
    assert life.state is not None
    s = session_from_casualty_checkpoint(life)
    prefix = s.decision_record_count()
    for _ in range(100):
        q = s.advance_until_decision_or_terminal().decision_request
        assert q is not None
        options = {o.option_id for o in q.options}
        if q.decision_type == "submit_movement_proposal":
            submit_fixture_request(s, q)
            continue
        dagger = "csm-v1008:master-of-possession:sacrificial-dagger"
        if dagger in options:
            assert q.decision_type == "select_fight_unit_grant"
            assert exact_restore(life).pending_decision_request() == q
            paid = len(events(life, "mortal_wound_model_allocated"))
            native_choice(s, option_id=dagger)
            assert len(events(life, "mortal_wound_model_allocated")) == paid + 1
            break
        order = ("master-of-possession", "chaos-lord", "cultist-firebrand")
        ordered = ["next:command-battle-shock-test:alpha:" + slug for slug in order]
        ordered.extend(
            o.option_id
            for o in q.options
            if o.option_id.endswith(":decline") or o.option_id == "decline_fight_unit_grant"
        )
        native_choice(s, option_id=next((key for key in ordered if key in options), None))
    else:
        raise AssertionError("Missing Sacrificial Dagger choice")
    failed = {"alpha:chaos-lord", "alpha:cultist-firebrand"}

    (dead,) = events(life, "model_destroyed")
    assert isinstance(dead.payload, dict)
    assert dead.payload["model_instance_id"] == (
        "alpha:master-of-possession:csm-v1008:master-of-possession:master-of-possession:001"
    )
    dc = life.decision_controller
    rows = dc.event_log.records
    (ix,) = [i for i, e in enumerate(rows) if e.event_type == TARGETS_EVENT]
    batch = rows[ix].payload
    assert isinstance(batch, dict)
    assert batch["source_rule_id"] == "40k-app:v1008:chaos-space-marines:raptors:terrifying-assault"
    assert batch["targets"] == ["alpha:master-of-possession"]
    window = batch["timing_window_id"]
    assert isinstance(window, str)
    (start,) = [
        i
        for i, e in enumerate(rows)
        if e.event_type == "timing_window_opened"
        and isinstance(e.payload, dict)
        and isinstance(opening := e.payload["timing_window"], dict)
        and opening["window_id"] == window
    ]
    assert (
        set(phase_start_shock_ids(life.state, rows, dc.records, window, opening_before=ix))
        == failed
    )
    with pytest.raises(GameLifecycleError, match="unique timing window"):
        phase_start_shock_ids(life.state, rows, dc.records, window, opening_before=start)
    broken = deepcopy(life.to_payload())
    changed = broken["decisions"]["event_log"][ix]["payload"]
    assert isinstance(changed, dict)
    changed["targets"] = ["alpha:chaos-lord"]
    with pytest.raises(GameLifecycleError, match="target order or count"):
        GameLifecycle.from_payload(broken)
    exact_restore(life)
    stats = ReplayRunner.from_payload(s.replay_artifact(artifact_id="apostle")).run()
    assert stats.reproduced_exactly
    assert stats.reproduced_decision_count + prefix == s.decision_record_count()
    saved = s.to_persistence_payload()
    assert isinstance(saved, dict)
    assert stats.final_event_log_hash == saved["event_log_hash"]
