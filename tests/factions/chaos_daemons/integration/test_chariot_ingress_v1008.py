"""Stock Tormentbringer and two Hellflayers from formation through reserve disposition."""

from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.enrapturess import resume
from tests.factions.chaos_daemons.hellflayers import attached_hellflayers_config
from tests.phase15c_fight_order_helpers import unit_placement_at
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.engine.primary_destruction_evidence import (
    PrimaryUnattributedDestructionCause,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.reserves import ReserveStatus
from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike, unit_has_leader
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.pose import Pose

LEADER = "army-alpha:leader"
GUARD = "army-alpha:guard"
ROOT = "attached-unit:" + GUARD
ENEMY = "army-beta:belakor"
HARP = "army-alpha:harp"
OTHER = "army-alpha:other"
KIND = BattlefieldPlacementKind.DEEP_STRIKE

AURA = "40k-app:v1008:chaos-daemons:tormentbringer:000004100:tormentbringer"
ARRIVAL = "reinforcement_unit_arrived"
DECLINE = "decline_stratagem_window"


def _advance(s: LocalGameSession, *, deadline: bool = False) -> None:
    opts = {
        "select_secondary_missions": "fixed:assassination:bring_it_down",
        "select_reserve_declaration": "complete_reserve_declarations",
        "select_shooting_unit": "complete_shooting_phase",
        "select_charging_unit": "complete_charge_phase",
        "use_stratagem": DECLINE,
        "select_movement_action": "remain_stationary",
    }
    declared = False
    for i in range(50):
        req = begin(s)
        st = s.lifecycle.state
        assert st
        ids = [o.option_id for o in req.options]
        k = req.decision_type
        rid = f"wait-{i}" if deadline else f"setup-{i}"
        if deadline and st.battle_round == 4:
            return
        if k == "select_reserve_declaration" and req.actor_id == "player-a":
            group = "declare_deep_strike:" + ROOT
            assert (group in ids) is not declared
            assert "declare_deep_strike:" + OTHER in ids
            assert all("declare_deep_strike:" + u not in ids for u in (GUARD, LEADER))
            opt = opts[k] if declared else group
            declared = True
        elif k == "select_deployment_unit":
            opt = next("deploy:" + uid for uid in (ENEMY, HARP, OTHER) if "deploy:" + uid in ids)
        elif k in ("submit_deployment_placement", "submit_stratagem_target_proposal"):
            payload = (
                deployment_placement_payload_for_request(
                    s.lifecycle,
                    request=req,
                    pose_factory=lambda _i, p, m: (
                        Pose.at(40.8, 2.4)
                        if p == "player-b"
                        else Pose.at(2.7 if m.startswith(OTHER + ":") else 8, 57)
                    ),
                )
                if k == "submit_deployment_placement"
                else stratagem_decline_payload()
            )
            status = s.submit_parameterized_payload(
                request_id=req.request_id, result_id=rid, payload=payload
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
            continue
        elif k == "select_movement_unit":
            opt = next(uid for uid in (HARP, OTHER, ROOT, ENEMY) if uid in ids)
            if opt == ROOT and st.battle_round >= 2:
                assert ids == [ROOT]
                assert len(st.unarrived_reserve_model_ids()) == 3
                if not deadline:
                    assert st.battle_round == 2
                    return
        elif k in ("select_faction_rule_battle_round_option", "resolve_sequencing_order"):
            opt = min(ids)
        else:
            opt = opts[k]
        choose(s, opt, result_id=rid)
    raise AssertionError("Missing chariot movement or reserve deadline")


def _profiles(s: LocalGameSession, cfg: GameConfig, *, arrived: bool) -> None:
    st = s.lifecycle.state
    assert st
    assert cfg.army_catalog
    army = st.army_definition_for_player("player-a")
    assert army
    leader = army.source_unit_by_id(LEADER)
    (bearer,) = leader.own_model_ids()
    reserve = st.reserve_state_for_unit(ROOT)
    assert reserve
    active = active_ability_model_ids_for_unit(state=st, unit=leader)
    assert active == (() if reserve.status is ReserveStatus.DESTROYED else (bearer,))
    registry = runtime_content_bundle(s.lifecycle).runtime_modifier_registry
    instances: set[str] = set()
    for uid in (LEADER, GUARD, OTHER) if arrived else (OTHER,):
        unit = army.source_unit_by_id(uid)
        attacker = rules_unit_view_by_id(state=st, unit_instance_id=uid)
        assert attacker.unit_instance_id == (OTHER if uid == OTHER else ROOT)
        for model in unit.own_models:
            key = unit.datasheet_id + ":lashes-of-torment"
            modes = {
                e.weapon_profile.profile_id: e
                for e in equipped_weapon_profile_instances_for_model(
                    model=model, army_catalog=cfg.army_catalog
                )
                if e.wargear_id == key
            }
            ranged, melee = modes[key + ":1"], modes[key + ":2"]
            assert ranged.weapon_instance_id == melee.weapon_instance_id
            instances.add(melee.weapon_instance_id)
            for gear, phase in ((ranged, BattlePhase.SHOOTING), (melee, BattlePhase.FIGHT)):
                assert gear.model_instance_id == model.model_instance_id
                profile = gear.weapon_profile
                assert profile.attack_profile.fixed_attacks == (6 if uid == LEADER else 3)
                result = registry.modified_weapon_profile(
                    WeaponProfileModifierContext(
                        state=st,
                        source_phase=phase,
                        attacking_unit_instance_id=attacker.unit_instance_id,
                        attacker_model_instance_id=model.model_instance_id,
                        target_unit_instance_id=ENEMY,
                        weapon_profile=profile,
                    )
                )
                grants = [
                    a.source_instance_id for a in result.ability_sources if a.source_id == AURA
                ]
                expected = uid != OTHER and gear is melee
                assert grants == ([bearer] if expected else [])
                assert result.abilities.count(AbilityDescriptor.sustained_hits(1)) == int(expected)
    assert len(instances) == (4 if arrived else 1)


def _submit(s: LocalGameSession, p: PlacementProposalPayload, rid: str) -> LifecycleStatus:
    return s.submit_parameterized_payload(
        request_id=p.proposal_request_id, result_id=rid, payload=validate_json_value(p.to_payload())
    )


def _arrive(s: LocalGameSession) -> RulesUnitPlacement:
    st = s.lifecycle.state
    assert st
    army = st.army_definition_for_player("player-a")
    assert army
    leader = army.source_unit_by_id(LEADER)
    guard = army.source_unit_by_id(GUARD)
    other = army.source_unit_by_id(OTHER)
    assert other.datasheet_id == guard.datasheet_id
    (blocker,) = rules_unit_view_by_id(state=st, unit_instance_id=ENEMY).own_models
    assert unit_has_leader(leader)
    assert (leader.datasheet_id, guard.datasheet_id) == ("000004100", "000001144")
    assert all(unit_has_deep_strike(u) for u in (leader, guard))
    ids = (*leader.own_model_ids(), *guard.own_model_ids())
    assert len(set(ids)) == 3
    reserved = st.reserve_state_for_unit(ROOT)
    start = st.battlefield_state
    assert reserved
    assert start
    assert reserved.source_rule_ids == ("deep_strike",)
    assert reserved.status is ReserveStatus.IN_RESERVES
    requests: set[str] = set()
    for i, offender in enumerate((*ids, None)):
        assert set(st.unarrived_reserve_model_ids()) == set(ids)
        choose(s, ROOT, result_id=f"move-{i}")
        choose(s, "ingress", result_id=f"ingress-{i}")
        req = choose(s, DECLINE, result_id=f"decline-{i}")
        assert req.actor_id == "player-a"
        assert req.decision_type == "submit_placement_proposal"
        assert req.request_id not in requests
        requests.add(req.request_id)
        ctx = MovementProposalRequest.from_decision_request_payload(req.payload)
        assert ctx.unit_instance_id == ROOT
        assert ctx.placement_kinds == (KIND,)
        assert ctx.context
        assert ctx.context["model_instance_ids"] == sorted(ids)
        assert ctx.context["component_unit_instance_ids"] == [GUARD, LEADER]
        # Use stock oval bases and the catalog's provisional heights. Rotate the closest model.
        xs = [28.3, 23.25, 18.2]
        if offender:
            xs[0] = 28.9
            xs[0], xs[i] = xs[i], xs[0]
        front = unit_placement_at(
            leader, army_id=army.army_id, player_id=army.player_id, poses=(Pose.at(xs[0], 2.4),)
        )
        rear = unit_placement_at(
            guard,
            army_id=army.army_id,
            player_id=army.player_id,
            poses=tuple(Pose.at(x, 2.4) for x in xs[1:]),
        )
        placement = RulesUnitPlacement(ROOT, (front, rear))
        proposal = PlacementProposalPayload(
            req.request_id, ctx.proposal_kind, ROOT, KIND, attempted_rules_unit_placement=placement
        )
        if i == 0:
            first, second = rear.model_placements
            short = rear.with_model_placements((second,))
            substitute = unit_placement_at(
                other, army_id=army.army_id, player_id=army.player_id, poses=(first.pose,)
            )
            # A matching model count and datasheet cannot change the formation.
            for components, code in (
                ((front, short, substitute), "proposal_component_unit_drift"),
                ((front, short), "proposal_model_set_drift"),
            ):
                forged = replace(
                    proposal, attempted_rules_unit_placement=RulesUnitPlacement(ROOT, components)
                )
                before = s.lifecycle.to_payload()
                status = _submit(s, forged, code)
                assert status.status_kind is LifecycleStatusKind.INVALID
                violations = payload_object(payload_object(status.payload)["proposal_validation"])[
                    "violations"
                ]
                assert isinstance(violations, list)
                (fault,) = violations
                assert payload_object(fault)["violation_code"] == code
                assert s.lifecycle.to_payload() == before
        result = _submit(s, proposal, f"place-{i}")
        data = payload_object(result.payload)
        if offender:
            assert result.status_kind is LifecycleStatusKind.INVALID
            assert payload_object(data["coherency_result"])["status"] == "coherent"
            errors = data["violations"]
            assert isinstance(errors, list)
            (error,) = errors
            row = payload_object(error)
            assert row["violation_code"] == "reserve_enemy_distance"
            assert row["model_instance_id"] == offender
            assert row["blocker_id"] == blocker.model_instance_id
            assert st.reserve_state_for_unit(ROOT) == reserved
            assert st.battlefield_state == start
            assert not events(s, ARRIVAL)
            continue
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert data["phase_body_status"] == "fire_overwatch_reaction_pending"
        (event,) = events(s, ARRIVAL)
        assert event["request_id"] == req.request_id
        assert event["unit_instance_id"] == ROOT
        assert event["component_unit_instance_ids"] == [GUARD, LEADER]
        assert event["rules_unit_placement"] == placement.to_payload()
        restrictions = payload_object(event["ingress_placement_restrictions"])
        assert restrictions["enemy_distance_inches"] == 8
        assert restrictions["distance_grant_source_ids"] == []
        return placement
    raise AssertionError("Missing chariot arrival")


def _replay(s: LocalGameSession) -> None:
    replay = ReplayRunner.from_payload(s.replay_artifact(artifact_id="chariots")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == s.decision_record_count()
    assert (
        replay.final_event_log_hash == payload_object(s.to_persistence_payload())["event_log_hash"]
    )


def test_chariot_deep_strike_keeps_both_guard_models_and_one_aura_bearer() -> None:
    cfg = attached_hellflayers_config(2)
    s = LocalGameSession()
    s.start(cfg)
    _advance(s)
    st = s.lifecycle.state
    assert st
    assert st.battlefield_state
    assert all(a.roster_legality_report.is_legal for a in st.army_definitions)
    other = st.battlefield_state.unit_placement_by_id(OTHER)
    _profiles(s, cfg, arrived=False)
    placement = _arrive(s)
    restored = resume(s)
    for fork in (s, restored):
        state = fork.lifecycle.state
        assert state
        assert state.battlefield_state
        assert not state.unarrived_reserve_model_ids()
        reserve = state.reserve_state_for_unit(ROOT)
        assert reserve
        assert reserve.status is ReserveStatus.ARRIVED
        assert reserve.arrived_battle_round == 2
        assert reserve.arrived_phase == BattlePhase.MOVEMENT.value
        assert state.battlefield_state.unit_placement_by_id(OTHER) == other
        view = rules_unit_view_by_id(state=state, unit_instance_id=ROOT)
        assert (
            RulesUnitPlacement.from_battlefield(
                view=view, battlefield_state=state.battlefield_state
            )
            == placement
        )
        _profiles(fork, cfg, arrived=True)
        req = begin(fork)
        assert req.actor_id == "player-b"
        assert req.decision_type == "submit_stratagem_target_proposal"
        result = fork.submit_parameterized_payload(
            request_id=req.request_id, result_id="no-overwatch", payload=stratagem_decline_payload()
        )
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        shoot = choose(fork, DECLINE, result_id="no-rift")
        assert shoot.decision_type == "select_shooting_unit"
        assert {o.option_id for o in shoot.options} == {
            ROOT,
            HARP,
            OTHER,
            "complete_shooting_phase",
        }
        assert len(events(fork, ARRIVAL)) == 1
    assert s.lifecycle.to_payload() == restored.lifecycle.to_payload()
    _replay(restored)


def test_unarrived_chariots_expire_together_without_destruction_reactions() -> None:
    cfg = attached_hellflayers_config(2)
    s = LocalGameSession()
    s.start(cfg)
    _advance(s)
    st = s.lifecycle.state
    assert st
    assert st.battlefield_state
    reserve = st.reserve_state_for_unit(ROOT)
    assert reserve
    assert reserve.destruction_deadline_policy
    assert reserve.destruction_deadline_policy.battle_round == 3
    ids = set(st.unarrived_reserve_model_ids())
    view = rules_unit_view_by_id(state=st, unit_instance_id=ROOT)
    assert ids == {m.model_instance_id for m in view.alive_models()}
    assert len(ids) == 3
    before = st.battlefield_state
    health = {
        mid: model_by_id(state=st, model_instance_id=mid).current_wounds
        for mid in before.placed_model_ids()
    }
    _advance(s, deadline=True)
    restored = resume(s)
    for fork in (s, restored):
        state = fork.lifecycle.state
        assert state
        assert state.battlefield_state
        assert state.battle_round == 4
        assert not state.unarrived_reserve_model_ids()
        expired = state.reserve_state_for_unit(ROOT)
        assert expired
        assert expired.status is ReserveStatus.DESTROYED
        assert expired.destroyed_battle_round == 3
        assert not expired.destroyed_at_end_of_battle
        assert set(state.battlefield_state.removed_model_ids) == ids
        assert all(not model_by_id(state=state, model_instance_id=mid).is_alive for mid in ids)
        assert state.battlefield_state.placed_model_ids() == before.placed_model_ids()
        for mid, wounds in health.items():
            assert model_by_id(state=state, model_instance_id=mid).current_wounds == wounds
        for uid in (OTHER, HARP, ENEMY):
            assert state.battlefield_state.unit_placement_by_id(uid) == before.unit_placement_by_id(
                uid
            )
        (loss,) = state.primary_unit_destruction_states
        assert loss.destroyed_unit_instance_id == ROOT
        assert loss.battle_round == 3
        assert loss.unattributed_cause is PrimaryUnattributedDestructionCause.RESERVE_DEADLINE
        assert loss.destroying_player_id is None
        assert not loss.source_battlefield_departure_ids
        assert not events(fork, ARRIVAL)
        assert not events(fork, "fight_on_death_retention_trigger_resolved")
        assert not events(fork, "fight_on_death_retention_opened")
        _profiles(fork, cfg, arrived=False)
    _replay(restored)


@pytest.mark.parametrize("split", [False, True], ids=["outside-engagement", "both-engaged"])
def test_attached_chariot_lashes_require_an_engaged_target(split: bool) -> None:
    from tests.factions.chaos_daemons.december_formation import (
        FORMATION_DECISIONS,
        formation_model_scene,
        formation_session,
    )
    from tests.factions.chaos_daemons.hellflayers import assert_lash_distances, lash_config
    from tests.support.section04_fixtures import finish_attacks, weapon_rows
    from tests.support.section10_fixtures import accepted_pools, submit
    from warhammer40k_core.engine.physical_engagement import (
        current_physically_engaged_enemy_rules_unit_ids,
    )

    # Both enemies are visible and in range. Only the rear target moves between cases.
    life, units = formation_model_scene(
        config=lash_config(guard_count=2, second_target=True),
        poses={
            "leader": (Pose.at(14.25, 57.5),),
            "guard": (Pose.at(19.1, 57.5), Pose.at(24, 57.5)),
            "harp": (Pose.at(28, 57.5),),
            "outside": (Pose.at(9.55 if split else 8.6, 57.5),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    (leader,) = units["leader"].own_model_ids()
    middle, front = units["guard"].own_model_ids()
    near = units["harp"].unit_instance_id
    rear = units["outside"].unit_instance_id
    (victim,) = units["harp"].own_model_ids()
    (second,) = units["outside"].own_model_ids()
    assert_lash_distances(state, group=ROOT, target=near, engaged_model=front)
    assert_lash_distances(state, group=ROOT, target=rear, engaged_model=leader if split else None)
    engaged = current_physically_engaged_enemy_rules_unit_ids(state=state, unit_instance_id=ROOT)
    assert engaged == ((near, rear) if split else (near,))

    game = formation_session(life)
    assert begin(game).decision_type == "select_shooting_unit"
    selection = choose(game, ROOT, result_id="activate")
    assert [o.option_id for o in selection.options] == ["close_quarters"]
    kind = "close_quarters"
    declaration = choose(game, kind, result_id=kind)
    assert declaration.decision_type == "submit_shooting_declaration"
    rows = weapon_rows(declaration)
    assert [r["model_instance_id"] for r in rows] == [middle, front, leader]
    assert len({payload_text(r["weapon_instance_id"]) for r in rows}) == 3
    if not split:
        before = game.to_persistence_payload()
        rejected = submit(game, rows, [near, near, rear], kind, result_id="invalid-split")
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        validation = payload_object(payload_object(rejected.payload)["proposal_validation"])
        violations = validation["violations"]
        assert isinstance(violations, list)
        (violation,) = violations
        assert payload_object(violation)["violation_code"] == "target_locked_in_combat"
        assert game.to_persistence_payload() == before
    targets = [near, near, rear if split else near]
    accepted = submit(game, rows, targets, kind)
    assert accepted.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert begin(game).decision_type == (
        "select_resolve_target_unit" if split else "select_attack_weapon_group"
    )
    game = resume(game)
    pools = accepted_pools(game)
    for pool, row, target, count in zip(pools, rows, targets, (3, 3, 6), strict=True):
        assert pool["attacker_model_instance_id"] == row["model_instance_id"]
        assert pool["weapon_instance_id"] == row["weapon_instance_id"]
        assert pool["weapon_profile_id"] == row["weapon_profile_id"]
        assert pool["attacks"] == count
        assert pool["shooting_type"] == kind
        assert pool["hit_roll_modifier"] == 0
        assert pool["target_unit_instance_id"] == target
        expected = [victim if target == near else second]
        assert pool["target_visible_model_ids"] == pool["target_in_range_model_ids"] == expected

    finish_attacks(game)
    # Both Hellflayers contribute to one six-shot group. The front guard kills
    # the near enemy only in the single-target case. Splitting changes roll history.
    hits = [
        payload_object(e["payload"])
        for e in events(game, "attack_sequence_step")
        if e["step"] == "hit"
    ]
    assert [h["target_number"] for h in hits] == [3] * 6 + ([2] * 6 if split else [])
    assert all(h["generated_hits"] == 1 for h in hits)
    (death,) = events(game, "model_destroyed")
    killer, casualty = (leader, second) if split else (front, victim)
    assert death["source_model_instance_id"] == killer
    assert death["model_instance_id"] == casualty
    if split:
        (saved,) = (
            payload_object(e["payload"])
            for e in events(game, "attack_sequence_step")
            if e["step"] == "damage" and e["pool_index"] == 0
        )
        save = payload_object(saved["saving_throw"])
        assert save["save_kind"] == "invulnerable"
        assert save["unmodified_roll"] == 6
        assert save["target_number"] == 5
        assert save["successful"] is True
        assert saved["damage_application"] is None
    records = game.lifecycle.decision_controller.records
    (combined,) = (
        gathered
        for record in records
        if record.request.decision_type == "select_attack_weapon_group"
        for option in record.request.options
        if option.option_id == record.result.selected_option_id
        for gathered in (payload_object(payload_object(option.payload)["gathered_group"]),)
        if gathered["target_unit_instance_id"] == near
    )
    contributions = combined["contributions"]
    assert isinstance(contributions, list)
    assert [
        (payload_object(c)["attacker_model_instance_id"], payload_object(c)["attacks"])
        for c in contributions
    ] == [(middle, 3), (front, 3)]
    replacements = [
        r.request for r in records if r.request.decision_type == "select_target_replacement"
    ]
    if split:
        assert not replacements
    else:
        (replacement,) = replacements
        assert [o.option_id for o in replacement.options] == ["decline_target_replacement"]
    restored = resume(game)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="chariot-lashes")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert (
        replay.reproduced_decision_count == restored.decision_record_count() - FORMATION_DECISIONS
    )
    assert (
        replay.final_event_log_hash
        == payload_object(restored.to_persistence_payload())["event_log_hash"]
    )


@pytest.mark.parametrize("attached", [True, False])
def test_sharp_quills_apply_anti_to_the_target_unit_before_allocation(attached: bool) -> None:
    from tests.factions.chaos_daemons.december_formation import (
        FORMATION_DECISIONS,
        formation_model_scene,
        formation_session,
    )
    from tests.factions.chaos_daemons.december_game import exact_restore
    from tests.factions.chaos_daemons.enrapturess import opposed_heralds_config
    from tests.factions.chaos_daemons.hellflayers import lash_config
    from tests.support.section04_fixtures import finish_attacks, weapon_rows
    from tests.support.section12_fixtures import decline_moves, melee_payload, select_fight
    from warhammer40k_core.engine.army_points import calculate_mfm_army_points
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.unit_coherency import rules_unit_coherency_result

    config = lash_config()
    original, enemy = config.army_muster_requests
    assert original.warlord_selection
    (caster,) = (
        s
        for s in opposed_heralds_config().army_muster_requests[0].unit_selections
        if s.unit_selection_id == "scribes"
    )
    our = replace(
        original,
        unit_selections=(caster,),
        attachment_declarations=(),
        unit_points=(),
        points_source_package_id=None,
        warlord_selection=replace(
            original.warlord_selection,
            unit_selection_id=caster.unit_selection_id,
            model_profile_id=caster.model_profile_selections[0].model_profile_id,
        ),
    )
    foe = replace(
        enemy,
        unit_selections=original.unit_selections,
        attachment_declarations=original.attachment_declarations if attached else (),
        unit_points=(),
        points_source_package_id=None,
        warlord_selection=original.warlord_selection,
    )
    paid = tuple(
        replace(
            r,
            unit_points=calculate_mfm_army_points(
                catalog=config.army_catalog, request=r
            ).roster_unit_point_values(),
            points_source_package_id=original.points_source_package_id,
        )
        for r in (our, foe)
    )
    # Keep the original seed per formation and the same fixed positions.
    config = replace(
        config, army_muster_requests=paid, private_rng_seed=("03" if attached else "01") * 32
    )
    life, units = formation_model_scene(
        config=config,
        poses={
            "scribes": (Pose.at(20, 55),),
            "guard": (Pose.at(24, 55),),
            "leader": (Pose.at(29, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    source = units["scribes"].unit_instance_id
    (attacker,) = units["scribes"].own_model_ids()
    guard = units["guard"].unit_instance_id
    (recipient,) = units["guard"].own_models
    (leader,) = units["leader"].own_models
    assert "PSYKER" not in recipient.keywords
    assert "PSYKER" in leader.keywords
    target = "attached-unit:" + guard if attached else guard
    group = rules_unit_view_by_id(state=state, unit_instance_id=target)
    assert group.is_attached_rules_unit is attached
    assert ("PSYKER" in group.keywords) is attached
    scenario = battlefield_scenario_for_state(state=state)
    assert rules_unit_coherency_result(
        scenario=scenario, ruleset_descriptor=config.ruleset_descriptor, rules_unit=group
    ).is_coherent
    models = {m.model_id: m for m in scenario.placed_geometry_models()}
    assert 0 < models[attacker].range_to(models[recipient.model_instance_id]) < 1
    assert models[attacker].range_to(models[leader.model_instance_id]) > 5

    game = formation_session(life)
    pick = decline_moves(game)
    assert pick.decision_type == "select_fight_activation"
    assert pick.actor_id == "player-a"
    req = select_fight(game, source)
    assert req.decision_type == "submit_melee_declaration"
    (row,) = weapon_rows(req)
    assert row["model_instance_id"] == attacker
    assert row["weapon_profile_id"] == "000001119:sharp-quills:1"
    assert row["engaged_target_unit_instance_ids"] == [target]
    profile = payload_object(row["weapon_profile"])
    assert profile["source_ids"] == ["40k-app:v1008:chaos-daemons:the-blue-scribes"]
    assert profile["abilities"] == [AbilityDescriptor.anti_keyword("PSYKER", 2).to_payload()]
    game = resume(game)
    status = game.submit_parameterized_payload(
        request_id=req.request_id, result_id="quills", payload=melee_payload(req)
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    finish_attacks(game)
    steps = events(game, "attack_sequence_step")
    hits = [payload_object(s["payload"]) for s in steps if s["step"] == "hit"]
    assert len(hits) == 4
    assert all(h["target_number"] == 5 for h in hits)
    wounds = [payload_object(s["payload"]) for s in steps if s["step"] == "wound"]
    assert len(wounds) == sum(h["successful"] is True for h in hits)
    for w in wounds:
        assert w["weapon_profile_id"] == row["weapon_profile_id"]
        assert w["is_psychic_attack"] is False
        assert (w["strength"], w["toughness"], w["target_number"]) == (2, 6, 6)
        assert w["critical_threshold"] == (2 if attached else 6)
        assert w["critical_is_threshold"] is attached
    # Anti applies before allocation. The attached guard takes both wounds,
    # including the critical 5, while a 4 fails against the detached guard.
    assert [h["unmodified_roll"] for h in hits] == ([5, 6, 5, 5] if attached else [1, 1, 1, 6])
    assert [w["unmodified_roll"] for w in wounds] == ([1, 1, 5, 6] if attached else [4])
    expected = [False, False, True, True] if attached else [False]
    for wound, success in zip(wounds, expected, strict=True):
        assert wound["successful"] is success
        assert wound["critical"] is success
    assert sum(s["step"] == "critical_wound" for s in steps) == (2 if attached else 0)
    saves = [payload_object(s["payload"]) for s in steps if s["step"] == "save"]
    if attached:
        assert len(saves) == 2
        for save, face in zip(saves, (1, 3), strict=True):
            assert save["allocated_model_id"] == recipient.model_instance_id
            assert (save["unmodified_roll"], save["target_number"]) == (face, 5)
            assert save["successful"] is False
    else:
        assert not saves
    damage = [
        payload_object(payload_object(s["payload"])["damage_application"])
        for s in steps
        if s["step"] == "damage"
    ]
    assert len(damage) == (2 if attached else 0)
    for item, before in zip(damage, (7, 6) if attached else (), strict=True):
        assert item["model_instance_id"] == recipient.model_instance_id
        assert item["damage_kind"] == "normal"
        assert item["requested_damage"] == item["wounds_lost"] == 1
        assert item["starting_wounds_remaining"] == before
        assert item["final_wounds_remaining"] == before - 1
        assert item["excess_damage_lost"] == 0
        assert item["destroyed"] is False
    final_state = game.lifecycle.state
    assert final_state is not None
    guard_model = model_by_id(state=final_state, model_instance_id=recipient.model_instance_id)
    assert guard_model.current_wounds == (5 if attached else 7)
    assert not events(game, "mortal_wound_model_allocated")
    assert not events(game, "model_destroyed")
    exact_restore(game.lifecycle)
    replay = ReplayRunner.from_payload(game.replay_artifact(artifact_id="quills-chariots")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == game.decision_record_count() - FORMATION_DECISIONS
    assert (
        replay.final_event_log_hash
        == payload_object(game.to_persistence_payload())["event_log_hash"]
    )


def _mirrored_chariots() -> GameConfig:
    from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
    from warhammer40k_core.engine.army_points import calculate_mfm_army_points
    from warhammer40k_core.engine.list_validation import AttachmentDeclaration

    cfg = attached_hellflayers_config(1)
    assert cfg.army_catalog
    own, other = cfg.army_muster_requests
    assert own.warlord_selection
    stock = {u.unit_selection_id: u for u in own.unit_selections}

    armies: list[ArmyMusterRequest] = []
    for army, keys in ((own, ("a", "c")), (other, ("b", "d"))):
        draft = replace(
            own,
            army_id=army.army_id,
            player_id=army.player_id,
            warlord_selection=replace(
                own.warlord_selection,
                unit_selection_id=keys[0],
                model_profile_id="000004100:tormentbringer",
            ),
            attachment_declarations=tuple(AttachmentDeclaration(k, k + "-guard") for k in keys),
            unit_selections=tuple(
                replace(stock[role], unit_selection_id=k + suffix)
                for k in keys
                for role, suffix in (("leader", ""), ("guard", "-guard"))
            ),
            unit_points=(),
            points_source_package_id=None,
        )
        points = calculate_mfm_army_points(
            catalog=cfg.army_catalog, request=draft
        ).roster_unit_point_values()
        assert {p.unit_selection_id: p.points for p in points} == {
            k + suffix: cost for k in keys for suffix, cost in (("", 135), ("-guard", 80))
        }
        armies.append(
            replace(
                draft, unit_points=points, points_source_package_id=own.points_source_package_id
            )
        )
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.engine.tournament import current_tournament_muster

    layout = "take-and-hold-vs-take-and-hold-layout-1"
    mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
    return replace(
        cfg,
        army_muster_requests=tuple(armies),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=mash.mission_pack,
            mission_pool_entry_id="mission-" + layout,
            terrain_layout_id=layout,
            attacker_player_id=own.player_id,
            attacker_force_disposition_id=own.force_disposition_id,
            defender_player_id=other.player_id,
            defender_force_disposition_id=armies[1].force_disposition_id,
        ),
    )


def test_mirrored_aura_rebind() -> None:
    from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section12_fixtures import decline_moves, select_fight
    from warhammer40k_core.engine.ability_instance_selection import WeaponInstanceSelectionError
    from warhammer40k_core.engine.attack_weapon_inventory import melee_weapon_selection_context
    from warhammer40k_core.engine.retained_attack_grants import unit_retention_grants
    from warhammer40k_core.engine.weapon_selection_context import (
        WeaponSelectionContext,
        rebind_selection_targets,
    )

    cfg = _mirrored_chariots()
    assert cfg.army_catalog
    keys = ("a", "a-guard", "b", "b-guard", "c-guard", "c", "d-guard", "d")
    life, units = formation_scene(
        config=cfg,
        origins={k: Pose.at(5 + 5 * i, 57.5) for i, k in enumerate(keys)},
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    st = life.state
    assert st
    from itertools import combinations

    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.geometry.physical_visibility import physical_model_visibility_prisms
    from warhammer40k_core.geometry.visibility_certificates import corridors_clear_by_enclosure
    from warhammer40k_core.geometry.visibility_shapes import terrain_visibility_prism

    scenario = battlefield_scenario_for_state(state=st)
    models = scenario.placed_geometry_models()
    assert len(models) == 8
    physical = [
        terrain_visibility_prism(v)
        for f in scenario.battlefield_state.terrain_features
        for v in f.terrain_volumes()
    ]
    for figure in models:
        blocked = [
            i
            for i, t in enumerate(physical)
            if any(
                not corridors_clear_by_enclosure(b, b, (t,))
                for b in physical_model_visibility_prisms(figure)
            )
        ]
        assert not blocked
    for a, b in combinations(models, 2):
        assert not a.base_overlaps(b)
    reg = runtime_content_bundle(life).runtime_modifier_registry
    bearers = {k: units[k].own_model_ids()[0] for k in ("a", "b", "c", "d")}
    groups = {
        k: rules_unit_view_by_id(
            state=st, unit_instance_id=units[k].unit_instance_id
        ).unit_instance_id
        for k in bearers
    }
    assert bearers == {
        k: f"army-{team}:{k}:000004100:tormentbringer:001"
        for team, pair in (("alpha", "ac"), ("beta", "bd"))
        for k in pair
    }
    assert groups == {k: "attached-unit:" + units[k + "-guard"].unit_instance_id for k in bearers}
    assert len(set(bearers.values())) == len(set(groups.values())) == 4
    for key, enemy in (("a", "b"), ("b", "a"), ("c", "d"), ("d", "c")):
        aliases = (units[enemy].unit_instance_id, units[enemy + "-guard"].unit_instance_id)
        mapping = dict.fromkeys(aliases, groups[enemy])
        witness = units[key]
        assert active_ability_model_ids_for_unit(state=st, unit=witness) == (bearers[key],)
        for uid in (key, key + "-guard"):
            source = units[uid]
            (model,) = source.own_models
            mid = model.model_instance_id
            (grant,) = unit_retention_grants(st.destruction_reaction_sources_by_model_id[mid])
            assert payload_object(grant.payload)["bearer_model_instance_id"] == bearers[key]
            (gear,) = (
                r
                for r in equipped_weapon_profile_instances_for_model(
                    model=model, army_catalog=cfg.army_catalog
                )
                if r.weapon_profile.profile_id == source.datasheet_id + ":slashing-claws:1"
            )
            ctx = melee_weapon_selection_context(
                state=st,
                runtime_modifier_registry=reg,
                attacking_unit_instance_id=groups[key],
                attacker_model_instance_id=mid,
                weapon_instance_id=gear.weapon_instance_id,
                source_request_id="probe:aliases",
                target_unit_instance_ids=aliases,
                profile=gear.weapon_profile,
            )
            bound = rebind_selection_targets(ctx, mapping)
            assert WeaponSelectionContext.from_payload(bound.to_payload()) == bound
            ((target, profile),) = bound.target_profiles
            assert target == groups[enemy]
            (aura,) = (s for s in profile.ability_sources if s.source_id == AURA)
            assert aura.source_instance_id == bearers[key]
            assert profile.abilities.count(AbilityDescriptor.sustained_hits(1)) == 1
            wrong = replace(
                profile,
                ability_sources=tuple(
                    replace(s, source_instance_id=bearers[enemy]) if s == aura else s
                    for s in profile.ability_sources
                ),
            )
            mismatch = replace(ctx, target_profiles=((aliases[0], profile), (aliases[1], wrong)))
            with pytest.raises(WeaponInstanceSelectionError, match="inventories disagree"):
                rebind_selection_targets(mismatch, mapping)
    session = formation_session(life)
    req = decline_moves(session)
    assert req.actor_id == "player-a"
    req = select_fight(session, groups["a"])
    if req.decision_type == "select_fight_unit_grant":
        req = choose(session, "decline_fight_unit_grant", result_id="no-grant")
    from tests.epic_challenge_helpers import submit_all_melee
    from tests.factions.chaos_daemons.december_formation import FORMATION_DECISIONS
    from tests.support.section04_fixtures import finish_attacks

    assert req.actor_id == "player-a"
    assert req.decision_type == "submit_melee_declaration"
    from typing import cast

    from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
    from warhammer40k_core.engine.weapon_selection_context import WeaponSelectionContextPayload

    # Only the forward Hellflayer can attack. Its declaration shows the joined target
    # while the unresolved selection still names the opposing physical leader.
    issued: dict[str, WeaponSelectionContext] = {}
    (guard_id,) = units["a-guard"].own_model_ids()
    alias = units["b"].unit_instance_id
    for row in weapon_rows(req):
        if row["model_instance_id"] == bearers["a"]:
            assert not row["engaged_target_unit_instance_ids"]
            continue
        assert row["model_instance_id"] == guard_id
        assert row["engaged_target_unit_instance_ids"] == [groups["b"]]
        raw = WeaponSelectionContext.from_payload(
            cast(WeaponSelectionContextPayload, row["weapon_ability_selection_context"])
        )
        assert raw.weapon_instance_id == row["weapon_instance_id"]
        assert [target for target, _ in raw.target_profiles] == [alias]
        issued[raw.weapon_instance_id] = raw
    assert len(issued) == 3
    session = resume(session)
    submit_all_melee(session, req)
    assert begin(session).decision_type == "select_attack_weapon_group"
    session = resume(session)
    finish_attacks(session)
    assert begin(session).decision_type == "select_fight_activation"
    (completed,) = events(session, "attack_sequence_completed")
    sequence = completed_attack_sequence(
        event_records=session.lifecycle.decision_controller.event_log.records,
        sequence_id=payload_text(completed["sequence_id"]),
    )
    assert len(sequence.attack_pools) == len(issued)
    assert {pool.weapon_instance_id for pool in sequence.attack_pools} == issued.keys()
    for pool in sequence.attack_pools:
        assert pool.attacker_model_instance_id == guard_id
        assert pool.target_unit_instance_id == groups["b"]
        original = issued[pool.weapon_instance_id]
        expected = replace(
            original, target_profiles=((groups["b"], original.raw_profile_for_target(alias)),)
        )
        assert rebind_selection_targets(original, {alias: groups["b"]}) == expected
        # Single-source profiles are resolved directly. Only a choice between
        # duplicate instances retains the selection context on a fixed pool.
        assert not original.selection_requests(actor_id=req.actor_id)
        assert not pool.selected_weapon_ability_ids
        assert pool.weapon_selection_context is None
        assert pool.weapon_profile == original.selected_profile(alias, ())
        assert pool.weapon_profile == expected.raw_profile_for_target(groups["b"])
        assert [
            g.source_instance_id for g in pool.weapon_profile.ability_sources if g.source_id == AURA
        ] == [bearers["a"]]
    hits = [
        payload_object(e["payload"])
        for e in events(session, "attack_sequence_step")
        if e["step"] == "hit"
    ]
    assert len(hits) == sum(pool.attacks for pool in sequence.attack_pools) == 15
    assert sum(hit["critical"] is True for hit in hits) == 1
    for hit in hits:
        assert hit["generated_hits"] == (2 if hit["critical"] else 1)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="mirrored")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count + FORMATION_DECISIONS == session.decision_record_count()
    assert (
        replay.final_event_log_hash
        == payload_object(session.to_persistence_payload())["event_log_hash"]
    )
