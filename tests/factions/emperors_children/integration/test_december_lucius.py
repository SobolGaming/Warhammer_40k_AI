"""December Lucius as a solo fighter and attached leader."""

from dataclasses import replace

import pytest

from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import weapon_rows
from tests.support.section12_fixtures import begin, finite_default, melee_payload, move_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08 as court,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


def _definitions() -> Section02Definitions:
    catalog, geometry = prices.roster_catalog("court-of-slaughter")
    # The isolated Fight harness uses a fixed pair of mission dispositions.
    catalog = replace(
        catalog,
        detachments=tuple(
            replace(d, force_disposition_ids=("take-and-hold", "purge-the-foe"))
            if d.detachment_id == "court-of-the-phoenician"
            else d
            for d in catalog.detachments
        ),
    )
    return Section02Definitions(
        replace(court.catalog_package(), army_catalog=catalog, model_geometries=geometry), 0.0
    )


def test_lucius_lash_against_monster() -> None:
    defs = _definitions()
    battle = scene(
        defs,
        (selection(defs, "000004083", "lucius"),),
        (selection(defs, "000004086", "ground"),),
        phase=BattlePhase.FIGHT,
        seed="ec-lucius-melee",
        detachment_id_by_faction={"emperors-children": "court-of-the-phoenician"},
    )
    locate(battle, "own:lucius", (Pose.at(10, 10),))
    locate(battle, "foe:ground", (Pose.at(12.8, 10),))
    anchor(battle)
    session = battle.session
    lash = "000004083:lash-of-torment:standard"
    rerolls = 0
    activated = False
    step = begin(session)
    for index in range(100):
        if step.decision_type == "select_fight_activation":
            assert step.actor_id == "owner"
            (choice,) = step.options
            assert choice.option_id == "fight:normal:own:lucius"
            assert isinstance(choice.payload, dict)
            assert choice.payload["ordering_band"] == "fights_first"
            activated = True
        if step.decision_type == "select_dice_reroll":
            assert step.actor_id == "owner"
            assert [o.option_id for o in step.options] == ["decline", "reroll:0"]
            if not rerolls:
                session = LocalGameSession.from_persistence_payload(
                    session.to_persistence_payload()
                )
                assert session.lifecycle.pending_decision_request() == step
            rerolls += 1
        if step.decision_type in ("submit_movement_proposal", "submit_melee_declaration"):
            if step.decision_type == "submit_melee_declaration":
                assert step.actor_id == "owner"
                rows = weapon_rows(step)
                assert activated
                assert sorted(str(r["weapon_profile_id"]) for r in rows) == [
                    "000004083:blade-of-the-laer:standard",
                    lash,
                ]
                row = next(r for r in rows if r["weapon_profile_id"] == lash)
                payload = melee_payload(step)
                assert isinstance(payload, dict)
                entries = payload["declarations"]
                assert isinstance(entries, list)
                entry = entries[0]
                assert isinstance(entry, dict)
                for field in ("weapon_instance_id", "wargear_id", "weapon_profile_id"):
                    entry[field] = row[field]
            else:
                payload = move_payload(step)
            result = session.submit_parameterized_payload(
                request_id=step.request_id, result_id=f"lucius:{index}", payload=payload
            )
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
        else:
            finite_default(session)
        if events(session, "attack_sequence_completed"):
            break
        pending = session.lifecycle.pending_decision_request()
        assert pending is not None
        step = pending
    else:
        raise AssertionError("Fight did not resolve")
    hits = successes = criticals = wounds = 0
    for event in events(session, "attack_sequence_step"):
        data = event["payload"]
        assert isinstance(data, dict)
        if event["step"] == "hit":
            assert data["weapon_profile_id"] == lash
            assert data["target_number"] == 2
            hits += 1
            successes += int(data["successful"] is True)
        elif event["step"] == "critical_hit":
            criticals += 1
        elif event["step"] == "wound":
            wounds += 1
            assert data["strength"] == 4
            assert data["toughness"] == 10
    # Sustained Hits 1 adds a wound roll per critical, with no new hit roll.
    assert hits == 10
    assert criticals == 1
    assert wounds == successes + criticals == 9
    # A Challenge Worthy of Skill permits both hit and wound rerolls.
    assert rerolls == hits + wounds
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ec-lucius")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == saved["event_log_hash"]


@pytest.mark.parametrize(
    ("attached", "distance"),
    [(False, 16), (False, 12), (True, 16)],
    ids=["solo-far", "solo-near", "led-far"],
)
def test_lucius_lone_operative_in_shooting(attached: bool, distance: int) -> None:
    from tests.support.section04_fixtures import finish_attacks, shooting_payload, shooting_request
    from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection

    defs = _definitions()
    (source,) = (
        o
        for o in prices.source_audit().observations
        if o.source_id == "faction-app:emperors-children:datasheet:lucius-the-eternal"
    )
    assert source.app_version == "1008"
    assert "Leads\nFLAWLESS BLADES\n" in source.operative_text
    assert "\nLONE OPERATIVE\n" in source.operative_text
    rule = (
        prices.source_package()
        .faction_by_id("emperors-children")
        .unit_by_record_id("units-lucius-the-eternal")
        .leader_allowance
    )
    assert rule is not None
    assert set(rule.allowed_bodyguard_unit_ids) == {"flawless-blades"}
    foe: tuple[UnitMusterSelection, ...] = (
        selection(defs, "000004083", "lucius"),
        selection(defs, "000004086", "spare"),
    )
    if attached:
        foe += (selection(defs, "000004089", "escorts"),)
    battle = scene(
        defs,
        (selection(defs, "000004086", "prince"),),
        foe,
        phase=BattlePhase.SHOOTING,
        seed="ec-operative",
        enemy_attachments=(AttachmentDeclaration("lucius", "escorts"),) if attached else (),
        detachment_id_by_faction={"emperors-children": "court-of-the-phoenician"},
    )
    # Core 1.7 section 24.24. At 16 inches centre-to-centre even the nearest
    # edges of the Prince and Lucius bases are more than 12 inches apart.
    locate(battle, "own:prince", (Pose.at(10, 10),))
    locate(battle, "foe:lucius", (Pose.at(10 + distance, 10),))
    locate(battle, "foe:spare", (Pose.at(10, 26),))
    if attached:
        locate(battle, "foe:escorts", tuple(Pose.at(28, 8 + i * 2) for i in range(3)))
    anchor(battle)
    session = battle.session
    assert begin(session).decision_type == "select_shooting_unit"
    step = shooting_request(session, "own:prince")
    rows = weapon_rows(step)
    (row,) = rows
    assert row["weapon_profile_id"] == "000004086:infernal-cannon:standard"
    target = "attached-unit:foe:escorts" if attached else "foe:lucius"
    if not attached and distance == 16:
        before = session.lifecycle.to_payload()
        rejected = session.submit_parameterized_payload(
            request_id=step.request_id,
            result_id="reject",
            payload=shooting_payload(step, rows, [target]),
        )
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        assert isinstance(rejected.payload, dict)
        validation = rejected.payload["proposal_validation"]
        assert isinstance(validation, dict)
        violations = validation["violations"]
        assert isinstance(violations, list)
        (violation,) = violations
        assert isinstance(violation, dict)
        assert violation["violation_code"] == "target_lone_operative"
        assert session.lifecycle.to_payload() == before
        target = "foe:spare"
    session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    assert session.lifecycle.pending_decision_request() == step
    accepted = session.submit_parameterized_payload(
        request_id=step.request_id,
        result_id="shoot",
        payload=shooting_payload(step, rows, [target]),
    )
    assert accepted.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, accepted.message
    finish_attacks(session)
    hits = [e for e in events(session, "attack_sequence_step") if e["step"] == "hit"]
    assert len(hits) == 3
    for hit in hits:
        data = hit["payload"]
        assert isinstance(data, dict)
        assert data["weapon_profile_id"] == row["weapon_profile_id"]
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ec-operative")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == saved["event_log_hash"]


def test_lucius_infantry_protects_only_nearby_prince() -> None:
    from tests.support.section04_fixtures import finish_attacks, shooting_payload, shooting_request

    defs = _definitions()
    (source,) = (
        o
        for o in prices.source_audit().observations
        if o.source_id == "faction-app:emperors-children:datasheet:daemon-prince-of-slaanesh"
    )
    assert source.app_version == "1008"
    assert (
        'While this model is within 3" of one or more friendly SLAANESH INFANTRY units, '
        "this model has the Lone Operative ability."
    ) in source.operative_text
    battle = scene(
        defs,
        (selection(defs, "000004086", "shooter"),),
        (
            selection(defs, "000004086", "near"),
            selection(defs, "000004086", "far"),
            selection(defs, "000004083", "lucius"),
        ),
        phase=BattlePhase.SHOOTING,
        seed="ec-excess",
        detachment_id_by_faction={"emperors-children": "court-of-the-phoenician"},
    )
    # 50 mm Lucius and 60 mm Princes. Five and six inches centre to centre
    # straddle the 3" edge distance. Both Princes are beyond 12" from the shooter.
    locate(battle, "own:shooter", (Pose.at(10, 15),))
    locate(battle, "foe:near", (Pose.at(26, 10),))
    locate(battle, "foe:lucius", (Pose.at(26, 15),))
    locate(battle, "foe:far", (Pose.at(26, 21),))
    anchor(battle)
    session = battle.session
    assert begin(session).decision_type == "select_shooting_unit"
    step = shooting_request(session, "own:shooter")
    rows = weapon_rows(step)
    saved = session.to_persistence_payload()
    result = session.submit_parameterized_payload(
        request_id=step.request_id,
        result_id="shoot",
        payload=shooting_payload(step, rows, ["foe:near"]),
    )
    assert result.status_kind is LifecycleStatusKind.INVALID, result
    assert isinstance(result.payload, dict)
    validation = result.payload["proposal_validation"]
    assert isinstance(validation, dict)
    violations = validation["violations"]
    assert isinstance(violations, list)
    (violation,) = violations
    assert isinstance(violation, dict)
    assert violation["violation_code"] == "target_runtime_target_restriction", violation
    assert "Lone Operative" in str(violation["message"])
    assert session.to_persistence_payload() == saved
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.lifecycle.pending_decision_request() == step
    accepted = session.submit_parameterized_payload(
        request_id=step.request_id,
        result_id="shoot",
        payload=shooting_payload(step, rows, ["foe:far"]),
    )
    assert accepted.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    finish_attacks(session)
    assert len([e for e in events(session, "attack_sequence_step") if e["step"] == "hit"]) == 3
    final = session.to_persistence_payload()
    assert isinstance(final, dict)
    restored = LocalGameSession.from_persistence_payload(final)
    for player in ("owner", "opponent"):
        assert restored.view(viewer_player_id=player) == session.view(viewer_player_id=player)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ec-excess")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == final["event_log_hash"]
