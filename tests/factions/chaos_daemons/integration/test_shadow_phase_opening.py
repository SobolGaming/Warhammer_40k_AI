"""The Shadow of Chaos holds its opening territory until the end of each phase."""

from copy import copy
from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.december_game import december_config, exact_restore
from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section11_fixtures import begin
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battle_shock import BattleShockTestReason
from warhammer40k_core.engine.battle_shock_historical_authority import (
    HistoricalBattleShockAuthorityContext,
    historical_battle_shock_authority_context,
)
from warhammer40k_core.engine.battle_shock_test_service import (
    BattleShockTestRuntime,
    materialize_battle_shock_test_request,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    shadow_objective_authority,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.army_rule import (
    ShadowRegion,
    shadow_regions_for_player,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlTiming,
    objective_control_record_id,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.primary_historical_events import (
    PRIMARY_TURN_START_EVIDENCE_RECORDED_EVENT,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.geometry.pose import Pose


def _config() -> GameConfig:
    c = december_config()
    a, b = c.army_muster_requests
    catalog = c.army_catalog
    assert catalog is not None
    assert c.mission_setup is not None

    def subset(req: ArmyMusterRequest, enemy: bool) -> ArmyMusterRequest:
        assert req.warlord_selection is not None
        picks = tuple(
            u
            for u in req.unit_selections
            if u.unit_selection_id in (("belakor",) if enemy else ("belakor", "skarbrand"))
        )
        if enemy:
            picks = (replace(picks[0], unit_selection_id="enemy"),)
        base = replace(
            req,
            unit_selections=picks,
            attachment_declarations=(),
            unit_points=(),
            enhancement_point_values=(),
            enhancement_assignments=(),
            detachment_selection=replace(req.detachment_selection, enhancement_ids=()),
            points_source_package_id=None,
            warlord_selection=replace(
                req.warlord_selection, unit_selection_id=picks[0].unit_selection_id
            ),
        )
        return replace(
            base,
            points_source_package_id=req.points_source_package_id,
            unit_points=calculate_mfm_army_points(
                catalog=catalog, request=base
            ).roster_unit_point_values(),
        )

    return replace(
        c,
        army_muster_requests=(subset(a, False), subset(b, True)),
        mission_setup=replace(
            c.mission_setup,
            battlefield_layout_id=None,
            terrain_layout_id="shadow-open",
            deployment_map_id="shadow-open",
            terrain_features=(),
            terrain_areas=(),
            objective_terrain_areas=(),
        ),
    )


def _check_historical_territory(
    life: GameLifecycle, target: str, expected: bool, *, anchored: bool = False
) -> None:
    """Query a real checkpoint's Battle-shock inputs without triggering or rolling a test."""
    state = life.state
    assert state is not None
    phase = state.current_battle_phase
    assert phase is not None
    assert phase in (BattlePhase.MOVEMENT, BattlePhase.SHOOTING, BattlePhase.CHARGE)
    assert state.active_player_id == "player-a"
    assert not state.battle_shocked_unit_ids
    assert not state.sticky_objective_control_states
    saved = life.to_payload()
    bundle = runtime_content_bundle(life)
    decisions = life.decision_controller
    request = materialize_battle_shock_test_request(
        runtime=BattleShockTestRuntime.from_runtime_content_bundle(bundle),
        state=state,
        decisions=decisions,
        request_id=f"shadow-query-{phase.value}",
        target_unit_instance_id=target,
        reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
        active_player_id="player-a",
        phase=phase,
        phase_start_battle_shocked_unit_ids=(),
    )
    assert life.to_payload() == saved
    history = decisions.event_log.records
    context = historical_battle_shock_authority_context(
        state=state,
        event_records=history,
        decision_records=decisions.records,
        boundary_event_index=len(history) - 1,
        request=request,
        active_player_id="player-a",
        phase=phase,
        phase_start_battle_shocked_unit_ids=(),
        historical_effect_sources=bundle,
    )
    models = context.geometry_models(target)
    assert len(models) == 1

    def control(at: HistoricalBattleShockAuthorityContext) -> bool | None:
        return shadow_objective_authority.historical_objective_shadow_control(
            context=at, player_id="player-a", models=models, sticky=()
        )

    assert control(context) is expected
    if anchored:
        # This scene started in Movement. Skarbrand has since walked off a marker.
        assert phase is BattlePhase.MOVEMENT
        assert expected
        assert not context.objective_control_records
        assert not state.objective_control_records
        (opening,) = state.primary_objective_turn_start_states
        anchor = opening.source_objective_control_record
        assert anchor.phase == "movement"
        assert anchor.timing is ObjectiveControlTiming.TURN_START
        markers = shadow_objective_authority.no_mans_land_objective_ids(state)
        assert len(set(opening.controlled_objective_ids).intersection(markers)) == 2
        (at,) = (
            i
            for i, event in enumerate(history)
            if event.event_type == PRIMARY_TURN_START_EVIDENCE_RECORDED_EVENT
        )
        assert at < context.boundary_event_index
        event = history[at]
        assert isinstance(event.payload, dict)
        assert event.payload["primary_objective_turn_start_state"] == opening.to_payload()
        assert shadow_objective_authority.live_regional_control(state) == anchor
        with pytest.raises(GameLifecycleError, match="one authenticated checkpoint"):
            control(replace(context, boundary_event_index=at))
        # A valid Command anchor is not evidence of territory at Movement start.
        wrong = replace(
            opening,
            source_objective_control_record=replace(
                anchor,
                phase="command",
                record_id=objective_control_record_id(
                    battle_round=1,
                    active_player_id="player-a",
                    phase="command",
                    timing=ObjectiveControlTiming.TURN_START,
                ),
            ),
        )
        wrong_event = replace(
            event,
            payload=validate_json_value(
                {**event.payload, "primary_objective_turn_start_state": wrong.to_payload()}
            ),
        )
        for anchors, events, diagnostic in (
            ([], (), "one authenticated checkpoint"),
            ([opening, opening], (event, event), "one authenticated checkpoint"),
            ([wrong], (wrong_event,), "lacks its preceding control boundary"),
        ):
            drift = copy(state)
            drift.primary_objective_turn_start_states = anchors
            with pytest.raises(GameLifecycleError, match=diagnostic):
                shadow_regions_for_player(state=drift, player_id="player-a")
            changed = (*history[:at], *events, *history[at + 1 :])
            with pytest.raises(GameLifecycleError, match=diagnostic):
                control(
                    replace(context, event_records=changed, boundary_event_index=len(changed) - 1)
                )
        assert life.to_payload() == saved
        return
    previous = {
        BattlePhase.MOVEMENT: "command",
        BattlePhase.SHOOTING: "movement",
        BattlePhase.CHARGE: "shooting",
    }[phase]
    (record,) = (
        row
        for row in context.objective_control_records
        if row.phase == previous and row.timing is ObjectiveControlTiming.PHASE_END
    )
    (index,) = (
        i
        for i, event in enumerate(history)
        if event.event_type == "end_boundary_objective_control_determined"
        and isinstance(event.payload, dict)
        and event.payload.get("record_ids") == [record.record_id]
    )
    assert 0 < index < context.boundary_event_index
    # Mutate only copies of the typed history. Even a genuine later marker cannot
    # authenticate control at or before its own index.
    for cutoff in (index - 1, index):
        with pytest.raises(GameLifecycleError, match="Shadow opening lacks a preceding"):
            control(replace(context, boundary_event_index=cutoff))
    missing = (*history[:index], *history[index + 1 :])
    with pytest.raises(GameLifecycleError, match="Shadow opening lacks a preceding"):
        control(replace(context, event_records=missing, boundary_event_index=len(missing) - 1))
    with pytest.raises(GameLifecycleError, match="exact boundary event"):
        control(replace(context, event_records=(*history, history[index])))
    others = tuple(row for row in context.objective_control_records if row != record)
    for rows in (
        (),
        (record, record),
        (replace(record, active_player_id="player-b"),),
        (replace(record, battle_round=2),),
        (replace(record, game_id="foreign"),),
        (replace(record, record_id="wrong-boundary"),),
    ):
        with pytest.raises(GameLifecycleError, match="Shadow opening"):
            control(replace(context, objective_control_records=(*others, *rows)))
    assert life.to_payload() == saved


def _check_charge(session: LocalGameSession, target: str, charger: str) -> None:
    """Decline optional windows and finish Shooting with a legal Charge still available."""
    finished_shooting = False
    for i in range(12):
        q = begin(session)
        state = session.lifecycle.state
        assert state is not None
        result_id = f"charge-boundary-{i}"
        if q.decision_type == "select_charging_unit":
            assert finished_shooting
            assert state.current_battle_phase is BattlePhase.CHARGE
            assert q.actor_id == "player-a"
            assert charger in {option.option_id for option in q.options}
            regions = shadow_regions_for_player(state=state, player_id="player-a")
            assert ShadowRegion.OWN_DEPLOYMENT_ZONE in regions
            assert ShadowRegion.NO_MANS_LAND in regions
            restored = exact_restore(session.lifecycle)
            assert restored.state is not None
            assert shadow_regions_for_player(state=restored.state, player_id="player-a") == regions
            _check_historical_territory(restored, target, True)
            return
        if q.decision_type == "submit_stratagem_target_proposal":
            result = session.submit_parameterized_payload(
                request_id=q.request_id, result_id=result_id, payload=stratagem_decline_payload()
            )
        else:
            option = {
                "use_stratagem": "decline_stratagem_window",
                "select_shooting_unit": "complete_shooting_phase",
                "resolve_reaction_window": "decline",
            }[q.decision_type]
            assert option in {row.option_id for row in q.options}
            if q.decision_type == "select_shooting_unit":
                assert state.current_battle_phase is BattlePhase.SHOOTING
                assert q.actor_id == "player-a"
                assert not finished_shooting
                finished_shooting = True
            result = session.submit_option(
                request_id=q.request_id, result_id=result_id, option_id=option
            )
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.payload
    pytest.fail("No issued Charge decision after Shooting")


@pytest.mark.parametrize(
    ("leaving", "through_charge", "movement_start"),
    [
        pytest.param(True, False, False, id="lose-half"),
        pytest.param(False, False, False, id="gain-half"),
        pytest.param(False, True, False, id="gain-half-through-charge"),
        pytest.param(True, False, True, id="lose-half-from-movement-checkpoint"),
    ],
)
def test_shadow_uses_opening_control_through_movement(
    leaving: bool, through_charge: bool, movement_start: bool
) -> None:
    # Genuine formation history, with a custom open board and prior positions
    # around two of four No Man's Land markers. Replay starts at Command or Movement.
    config = _config()
    life, units = formation_scene(
        config=config,
        origins={
            "belakor": Pose.at(38.8, 37.8),
            "skarbrand": Pose.at(10.8 if leaving else 16.8, 22.2),
            "enemy": Pose.at(38, 28 if through_charge or movement_start else 5),
        },
        battle_phase=BattlePhase.MOVEMENT if movement_start else BattlePhase.COMMAND,
        turn_player_id="player-a",
    )
    s = formation_session(life)
    target = units["skarbrand"].unit_instance_id
    moved = False
    observations: dict[str, bool] = {}
    for i in range(32):
        q = begin(s)
        st = life.state
        assert st is not None
        kind = q.decision_type
        ids = [o.option_id for o in q.options]
        if st.current_battle_phase in (BattlePhase.MOVEMENT, BattlePhase.SHOOTING):
            key = (
                "next"
                if st.current_battle_phase == BattlePhase.SHOOTING
                else ("after" if moved else "before")
            )
            if key not in observations:
                regions = shadow_regions_for_player(state=st, player_id="player-a")
                assert ShadowRegion.OWN_DEPLOYMENT_ZONE in regions
                assert len(shadow_objective_authority.no_mans_land_objective_ids(st)) == 4
                restored = exact_restore(life)
                assert restored.state is not None
                assert regions == shadow_regions_for_player(
                    state=restored.state, player_id="player-a"
                )
                observations[key] = ShadowRegion.NO_MANS_LAND in regions
                if key in ("after", "next"):
                    _check_historical_territory(
                        restored,
                        target,
                        leaving if key == "after" else not leaving,
                        anchored=movement_start and key == "after",
                    )
            if key == "next":
                if not movement_start:
                    break
                if kind == "select_shooting_unit":
                    assert q.actor_id == "player-a"
                    assert units["belakor"].unit_instance_id in ids
                    assert "complete_shooting_phase" in ids
                    break
                # Earlier genuine Shooting windows are handled by the submissions below.
        opt = None
        payload: JsonValue = None
        if kind == "select_movement_unit":
            opt = target if not moved else units["belakor"].unit_instance_id
        elif kind == "select_movement_action":
            opt = "normal_move" if not moved else "remain_stationary"
        elif kind == "submit_movement_proposal":
            m = MovementProposalRequest.from_decision_request_payload(q.payload)
            assert m.unit_instance_id == target
            path = straight_line_witness_for_unit(
                life, unit_instance_id=target, dx=6 if leaving else -6, dy=0
            )
            payload = validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=m.request_id,
                    proposal_kind=m.proposal_kind,
                    unit_instance_id=target,
                    movement_phase_action="normal_move",
                    movement_mode="normal",
                    witness=path,
                ).to_payload()
            )
            moved = True
        elif kind in (
            "resolve_sequencing_order",
            "select_tracked_target",
            "select_faction_rule_battle_round_option",
            "select_faction_rule_shooting_phase_start_option",
        ):
            opt = min(ids)
        elif kind == "resolve_reaction_window":
            opt = "decline"
        elif kind == "use_stratagem":
            opt = "decline_stratagem_window"
        elif kind == "submit_stratagem_target_proposal":
            payload = stratagem_decline_payload()
        else:
            raise AssertionError(kind)
        if opt is not None:
            assert opt in ids
            result = s.submit_option(option_id=opt, request_id=q.request_id, result_id=f"move-{i}")
        else:
            result = s.submit_parameterized_payload(
                payload=payload, request_id=q.request_id, result_id=f"move-{i}"
            )
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, str(result.payload)[
            :400
        ]
    else:
        pytest.fail("Did not reach Shooting")
    assert moved
    st = life.state
    assert st is not None
    markers = shadow_objective_authority.no_mans_land_objective_ids(st)
    counts = [
        sum(
            record.result_by_objective_id(marker).controlled_by_player_id == "player-a"
            for marker in markers
        )
        for record in st.objective_control_records
        if record.timing is ObjectiveControlTiming.PHASE_END
        and record.phase in ("command", "movement")
    ]
    if movement_start:
        assert leaving
        assert counts == [1]
    else:
        assert counts == ([2, 1] if leaving else [1, 2])
    assert observations["before"] == leaving
    assert observations["next"] != leaving
    # The restored Shooting query requires the actual Movement boundary,
    # including when the initial anchor was in Movement.
    (movement,) = (
        record
        for record in st.objective_control_records
        if record.phase == "movement" and record.timing is ObjectiveControlTiming.PHASE_END
    )
    prior = [r for r in st.objective_control_records if r != movement]
    for invalid in (
        [],
        [movement, movement],
        [replace(movement, game_id="other")],
        [replace(movement, active_player_id="player-b")],
        [replace(movement, record_id="unrelated")],
    ):
        drift = copy(st)
        drift.objective_control_records = [*prior, *invalid]
        with pytest.raises(GameLifecycleError, match="Shadow opening"):
            shadow_regions_for_player(state=drift, player_id="player-a")
    assert observations["after"] == leaving, observations
    if through_charge:
        assert not leaving
        _check_charge(s, target, units["belakor"].unit_instance_id)
    artifact = s.replay_artifact(artifact_id="shadow-phase")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    records = artifact["decision_records"]
    assert isinstance(records, list)
    assert replay.reproduced_decision_count == len(records) > 0


def _deploy(index: int, player: str, model: str) -> Pose:
    if model.startswith("mash:skarbrand:"):
        return Pose.at(9, 57)
    return {"player-a": Pose.at(3, 57), "player-b": Pose.at(41, 3)}[player]


def test_first_command_shadow_uses_recorded_opening() -> None:
    session = LocalGameSession()
    session.start(_config())
    for step in range(24):
        q = begin(session)
        st = session.lifecycle.state
        assert st is not None
        if st.current_battle_phase is BattlePhase.COMMAND:
            break
        result_id = f"deployment-{step}"
        if q.decision_type == "submit_deployment_placement":
            status = session.submit_parameterized_payload(
                request_id=q.request_id,
                result_id=result_id,
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=q, pose_factory=_deploy
                ),
            )
        else:
            if q.decision_type == "select_deployment_unit":
                option = next(o.option_id for o in q.options if o.option_id.startswith("deploy:"))
            else:
                option = {
                    "select_secondary_missions": "fixed:assassination:bring_it_down",
                    "select_reserve_declaration": "complete_reserve_declarations",
                    "select_prebattle_action": "complete_prebattle_actions",
                }[q.decision_type]
            status = session.submit_option(
                request_id=q.request_id, result_id=result_id, option_id=option
            )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
    else:
        pytest.fail("No first Command decision")
    state = session.lifecycle.state
    assert state is not None
    assert state.active_player_id == "player-a"
    assert state.battle_round == 1
    assert not state.objective_control_records
    (opening,) = state.primary_objective_turn_start_states
    assert opening.source_objective_control_record.timing is ObjectiveControlTiming.TURN_START
    assert opening.source_objective_control_record.phase == "command"
    for player in state.player_ids:
        assert shadow_regions_for_player(state=state, player_id=player) == (
            ShadowRegion.OWN_DEPLOYMENT_ZONE,
        )
    exact_restore(session.lifecycle)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="first-command"))
        .run()
        .reproduced_exactly
    )
