"""Stock Thralls at constructed December Shooting and Fight checkpoints."""

from dataclasses import replace
from typing import Literal

from tests.factions.chaos_daemons.december_formation import formation_model_scene
from tests.factions.chaos_daemons.slimux import slimux_config
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import shooting_payload, weapon_rows
from tests.support.section11_fixtures import begin
from tests.support.section12_fixtures import declare, melee_payload, select_fight, submit_move
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.geometry.pose import Pose

LORD = "chaos-lord-in-terminator-armour"
SORCERER = "sorcerer-in-terminator-armour"
CHOSEN = "chosen"
SECOND_LORD = "second-lord"


def _scene(
    *, mode: Literal["shooting", "paired", "fists"] = "shooting"
) -> tuple[LocalGameSession, dict[str, UnitInstance]]:
    cfg = slimux_config(attached=False, opposed_casters=True)
    a, b = cfg.army_muster_requests
    [lord] = [u for u in b.unit_selections if u.unit_selection_id == "belakor"]
    team = [lord]
    melee = mode != "shooting"
    second = SECOND_LORD if mode == "fists" else SORCERER
    for key in (LORD, second, CHOSEN):
        slug = LORD if key == SECOND_LORD else key
        sid = "csm-v1008:" + slug
        sheet = cfg.army_catalog.datasheet_by_id(sid)
        profiles = tuple(
            ModelProfileSelection(c.model_profile_id, c.min_models) for c in sheet.composition
        )
        if mode == "fists":
            gear = {
                LORD: ("chainfist", "combi-weapon"),
                SECOND_LORD: ("power-fist",),
                CHOSEN: ("power-fist",),
            }[key]
        elif melee and slug != SORCERER:
            gear = ("paired-accursed-weapons",)
        else:
            gear = ("combi-weapon",)
        choices: list[WargearSelection] = []
        for gear_id in gear:
            gid = sid + ":" + gear_id
            [opt] = [
                o
                for o in sheet.wargear_options
                if gid in o.allowed_wargear_ids
                and (slug != CHOSEN or o.model_profile_id == sid + ":chosen-champion")
            ]
            choices.append(WargearSelection(opt.option_id, opt.model_profile_id, (gid,)))
        team.append(UnitMusterSelection(key, sid, profiles, wargear_selections=tuple(choices)))
    req = replace(b, unit_selections=tuple(team), points_source_package_id=None, unit_points=())
    points = calculate_mfm_army_points(catalog=cfg.army_catalog, request=req)
    req = replace(
        req,
        points_source_package_id=b.points_source_package_id,
        unit_points=points.roster_unit_point_values(),
    )
    life, units = formation_model_scene(
        config=replace(cfg, private_rng_seed="06" * 32, army_muster_requests=(a, req)),
        poses={
            "horticulous-slimux": (Pose.at(5, 55),),
            "beasts-of-nurgle": (Pose.at(9, 55),),
            "changecaster": (Pose.at(23, 57) if melee else Pose.at(15, 56),),
            "belakor": (Pose.at(34, 55),),
            LORD: (Pose.at(9, 52.6) if melee else Pose.at(21, 56),),
            second: (Pose.at(9, 57.4) if mode == "fists" else Pose.at(20, 53),),
            CHOSEN: tuple(
                Pose.at(11.35 + i * 1.65, 55) if melee else Pose.at(24 + i * 1.6, 57)
                for i in range(5)
            ),
        },
        battle_phase=BattlePhase.FIGHT if melee else BattlePhase.SHOOTING,
        turn_player_id="player-b",
        deep_strike_units=2,
    )
    return session_from_casualty_checkpoint(life), units


def _offer(session: LocalGameSession) -> DecisionRequest:
    for _ in range(12):
        request = begin(session)
        if request.decision_type != "select_core_ability_instance":
            return request
        assert {o.label for o in request.options} == {"Deep Strike", "core-deep-strike"}
        _take(session, request, min(o.option_id for o in request.options))
    raise AssertionError("Unexpected additional Deep Strike grant")


def _take(session: LocalGameSession, request: DecisionRequest, option: str) -> None:
    assert request.actor_id == "player-b" or request.decision_type == "use_stratagem"
    status = session.submit_option(
        request_id=request.request_id,
        result_id=f"combi-{session.decision_record_count()}",
        option_id=option,
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message


def test_owner_bound_thrall_shooting() -> None:
    session, units = _scene()
    initial = session.decision_record_count()
    request = _offer(session)
    assert request.decision_type == "select_faction_rule_shooting_phase_start_option"
    _take(session, request, "decline")
    target = units["changecaster"].unit_instance_id
    anti_triggered = False
    for slug in (LORD, SORCERER, CHOSEN):
        for kind, option in (
            ("select_shooting_unit", "cav:" + slug),
            ("select_shooting_unit_grant", "decline_shooting_unit_grant"),
            ("select_shooting_type", "normal"),
        ):
            request = _offer(session)
            assert request.decision_type == kind
            _take(session, request, option)
        req = _offer(session)
        assert req.decision_type == "submit_shooting_declaration"
        assert req.actor_id == "player-b"
        gid = "csm-v1008:" + slug + ":combi-weapon"
        [row] = [r for r in weapon_rows(req) if r["wargear_id"] == gid]
        [bearer] = [m.model_instance_id for m in units[slug].own_models if gid in m.wargear_ids]
        assert row["model_instance_id"] == bearer
        wrong = next(
            m.model_instance_id for m in units[CHOSEN].own_models if m.model_instance_id != bearer
        )
        before = session.lifecycle.to_payload()
        other = row.copy()
        other["model_instance_id"] = wrong
        bad = session.submit_parameterized_payload(
            request_id=req.request_id,
            result_id="wrong-" + slug,
            payload=shooting_payload(req, [other], [target]),
        )
        assert bad.status_kind is LifecycleStatusKind.INVALID
        issues = payload_object(payload_object(bad.payload)["proposal_validation"])["violations"]
        assert isinstance(issues, list)
        [issue] = issues
        assert payload_object(issue)["violation_code"] == "weapon_declaration_unavailable"
        assert session.lifecycle.to_payload() == before
        offset = len(session.lifecycle.decision_controller.event_log.records)
        r = session.submit_parameterized_payload(
            request_id=req.request_id,
            result_id="fire-" + slug,
            payload=shooting_payload(req, [row], [target]),
        )
        assert r.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, r.message
        for _ in range(12):
            current = _offer(session)
            if current.decision_type == "select_shooting_unit":
                break
            assert current.decision_type == "use_stratagem", current.decision_type
            _take(session, current, "decline_stratagem_window")
        else:
            raise AssertionError("Shooting did not complete")
        records = session.lifecycle.decision_controller.event_log.records[offset:]
        [accepted] = [
            payload_object(e.payload)
            for e in records
            if e.event_type == "shooting_declaration_accepted"
        ]
        pools = accepted["attack_pools"]
        assert isinstance(pools, list)
        [raw_pool] = pools
        pool = payload_object(raw_pool)
        assert pool["target_unit_instance_id"] == target
        assert pool["attacker_model_instance_id"] == bearer
        assert pool["weapon_instance_id"] == row["weapon_instance_id"]
        assert pool["weapon_profile_id"] == gid + ":standard"
        assert pool["attacks"] == 2
        rules = pool["targeting_rule_ids"]
        assert isinstance(rules, list)
        assert "weapon-ability:rapid-fire:1" in rules
        steps = [
            payload_object(e.payload) for e in records if e.event_type == "attack_sequence_step"
        ]
        hits = [payload_object(step["payload"]) for step in steps if step["step"] == "hit"]
        assert len(hits) == 2
        assert all(hit["target_number"] == (3 if slug == LORD else 4) for hit in hits)
        applied = [
            payload_object(event.payload)
            for event in records
            if event.event_type == "devastating_wounds_mortal_wounds_applied"
        ]
        expected_contexts = set[str]()
        for step in steps:
            if step["step"] != "wound":
                continue
            wound = payload_object(step["payload"])
            face = wound["unmodified_roll"]
            assert type(face) is int
            assert wound["critical"] is (face >= 4)
            assert wound["critical_threshold"] == 4
            assert wound["critical_is_threshold"] is True
            if wound["critical"]:
                assert wound["successful"] is True
                anti_triggered |= face in (4, 5)
                context = step["attack_context_id"]
                assert isinstance(context, str)
                expected_contexts.add(context)
                assert not any(
                    x["step"] == "save" and x["attack_context_id"] == step["attack_context_id"]
                    for x in steps
                )
        applied_contexts = list[str]()
        for event in applied:
            assert event["attacking_unit_instance_id"] == "cav:" + slug
            assert event["target_unit_instance_id"] == target
            ids = event["attack_context_ids"]
            assert isinstance(ids, list)
            assert event["mortal_wounds"] == len(ids)
            assert event["source_rule_id"] == "weapon-ability:devastating-wounds"
            application = payload_object(event["mortal_wound_application"])
            assert application["spill_over"] is False
            damage = application["applications"]
            assert isinstance(damage, list)
            assert len(damage) == len(ids)
            for entry in damage:
                loss = payload_object(entry)
                assert loss["model_instance_id"] == units["changecaster"].own_model_ids()[0]
                assert loss["damage_kind"] == "mortal"
                assert loss["wounds_lost"] == 1
            for item in ids:
                assert isinstance(item, str)
                applied_contexts.append(item)
        assert sorted(applied_contexts) == sorted(expected_contexts)
    assert anti_triggered
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="fire")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - initial > 0


def test_thrall_paired_melee() -> None:
    _fight_thralls("paired")


def test_thrall_fist_melee() -> None:
    _fight_thralls("fists")


def _fight_thralls(mode: Literal["paired", "fists"]) -> None:
    start, units = _scene(mode=mode)
    paired = mode == "paired"
    branches: tuple[tuple[str, str, int, int], ...] = (
        ((LORD, "paired-accursed-weapons", 7, 2), (CHOSEN, "paired-accursed-weapons", 5, 3))
        if paired
        else (
            (LORD, "chainfist", 5, 3),
            (SECOND_LORD, "power-fist", 5, 2),
            (CHOSEN, "power-fist", 4, 3),
        )
    )
    initial = start.decision_record_count()
    target = units["beasts-of-nurgle"].unit_instance_id
    for _ in range(len(branches) + 1):
        assert _offer(start).decision_type == "submit_movement_proposal"
        assert submit_move(start).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert _offer(start).decision_type == "select_fight_activation"
    for slug, weapon, attacks, skill in branches:
        session = start if slug == CHOSEN else start.fork()
        unit_id = units[slug].unit_instance_id
        grant = select_fight(session, unit_id)
        _take(session, grant, "decline_fight_unit_grant")
        req = _offer(session)
        if req.decision_type == "submit_stratagem_target_proposal":
            status = session.submit_parameterized_payload(
                request_id=req.request_id,
                result_id="pass-target",
                payload=stratagem_decline_payload(),
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            req = _offer(session)
        assert req.decision_type == "submit_melee_declaration"
        assert req.actor_id == "player-b"
        sid = "csm-v1008:" + (LORD if slug == SECOND_LORD else slug)
        gid = sid + ":" + weapon
        [bearer] = [m.model_instance_id for m in units[slug].own_models if gid in m.wargear_ids]
        if not paired:
            [model] = [m for m in units[slug].own_models if m.model_instance_id == bearer]
            gun = {LORD: "combi-weapon", SECOND_LORD: "combi-bolter", CHOSEN: "boltgun"}[slug]
            expected = {gid, sid + ":" + gun}
            if slug == CHOSEN:
                expected.add(sid + ":bolt-pistol")
            assert set(model.wargear_ids) == expected
        [row] = [r for r in weapon_rows(req) if r["engaged_target_unit_instance_ids"]]
        assert row["model_instance_id"] == bearer
        assert row["wargear_id"] == gid
        assert row["engaged_target_unit_instance_ids"] == [target]
        before = session.lifecycle.to_payload()
        invalid = payload_object(melee_payload(req))
        declarations = invalid["declarations"]
        assert isinstance(declarations, list)
        declarations[0] = {
            **payload_object(declarations[0]),
            "attacker_model_instance_id": units[CHOSEN].own_model_ids()[1],
        }
        bad = session.submit_parameterized_payload(
            request_id=req.request_id, result_id="wrong-melee", payload=invalid
        )
        assert bad.status_kind is LifecycleStatusKind.INVALID
        assert session.lifecycle.to_payload() == before
        offset = len(session.lifecycle.decision_controller.event_log.records)
        assert declare(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert session.lifecycle.state is not None
        fight = session.lifecycle.state.fight_phase_state
        assert fight is not None
        assert fight.attack_sequence is not None
        [pool] = fight.attack_sequence.attack_pools
        assert pool.attacks == attacks
        assert pool.weapon_profile_id == row["weapon_profile_id"]
        assert pool.weapon_profile_id == gid + ":standard"
        assert pool.weapon_instance_id == row["weapon_instance_id"]
        assert pool.attacker_model_instance_id == bearer
        assert pool.target_unit_instance_id == target
        if not paired:
            profile = pool.weapon_profile
            assert profile.strength.final == 8
            assert profile.armor_penetration.final == -2
            assert profile.damage_profile.fixed_damage == 2
            checkpoint = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(checkpoint)
            assert session.to_persistence_payload() == checkpoint
        rolls = set[str]()
        for _ in range(40):
            req = _offer(session)
            if req.decision_type == "select_fight_activation":
                break
            if req.decision_type == "use_stratagem":
                _take(session, req, "decline_stratagem_window")
                continue
            assert paired
            assert req.decision_type == "select_dice_reroll"
            body = payload_object(req.payload)
            assert body["roll_type"] == "attack_sequence.wound"
            assert body["source_rule_id"] == "weapon-ability:twin-linked"
            context = payload_object(body["attack_context"])
            assert context["unit_instance_id"] == unit_id
            assert context["target_unit_instance_id"] == target
            roll = body["roll_id"]
            assert isinstance(roll, str)
            assert roll not in rolls
            if not rolls:
                checkpoint = session.to_persistence_payload()
                session = LocalGameSession.from_persistence_payload(checkpoint)
                assert session.to_persistence_payload() == checkpoint
            _take(session, req, "decline" if rolls else "reroll:0")
            rolls.add(roll)
        else:
            raise AssertionError("Fight activation did not resolve")
        assert req.actor_id == "player-a"
        records = session.lifecycle.decision_controller.event_log.records[offset:]
        steps = [
            payload_object(e.payload) for e in records if e.event_type == "attack_sequence_step"
        ]
        hits = [payload_object(x["payload"]) for x in steps if x["step"] == "hit"]
        assert len(hits) == attacks
        assert all(h["target_number"] == skill for h in hits)
        wounds = [payload_object(x["payload"]) for x in steps if x["step"] == "wound"]
        if paired:
            assert len(rolls) == len(wounds) > 1
        else:
            assert len(wounds) == sum(h["successful"] is True for h in hits) > 0
            for wound in wounds:
                assert (wound["strength"], wound["toughness"], wound["target_number"]) == (8, 9, 5)
                assert wound["critical_threshold"] == 6
                assert wound["critical_is_threshold"] is False
        replay = ReplayRunner.from_payload(
            session.replay_artifact(artifact_id="fight-" + slug)
        ).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == session.decision_record_count() - initial > 0
