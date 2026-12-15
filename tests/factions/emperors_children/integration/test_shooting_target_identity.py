"""Public shooting declarations must name a current rules unit."""

from dataclasses import replace

from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import (
    finish_attacks,
    shooting_payload,
    shooting_request,
    weapon_rows,
)
from tests.support.section12_fixtures import begin
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08 as court,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


def _attached_enemy_session() -> LocalGameSession:
    catalog, geometry = prices.roster_catalog("court-of-slaughter")
    # Match the scene fixture's two fixed mission dispositions.
    catalog = replace(
        catalog,
        detachments=tuple(
            replace(d, force_disposition_ids=("take-and-hold", "purge-the-foe"))
            if d.detachment_id == "court-of-the-phoenician"
            else d
            for d in catalog.detachments
        ),
    )
    defs = Section02Definitions(
        replace(court.catalog_package(), army_catalog=catalog, model_geometries=geometry), 0.0
    )
    battle = scene(
        defs,
        (selection(defs, "000004086", "prince"),),
        (
            selection(defs, "000004083", "lucius"),
            selection(defs, "000004086", "spare"),
            selection(defs, "000004089", "escorts"),
        ),
        phase=BattlePhase.SHOOTING,
        seed="ec-operative",
        enemy_attachments=(AttachmentDeclaration("lucius", "escorts"),),
        detachment_id_by_faction={"emperors-children": "court-of-the-phoenician"},
    )
    locate(battle, "own:prince", (Pose.at(10, 10),))
    locate(battle, "foe:lucius", (Pose.at(26, 10),))
    locate(battle, "foe:spare", (Pose.at(10, 26),))
    locate(battle, "foe:escorts", tuple(Pose.at(28, 8 + i * 2) for i in range(3)))
    anchor(battle)
    return battle.session


def test_component_and_unknown_targets_leave_canonical_retry_intact() -> None:
    session = _attached_enemy_session()
    assert begin(session).decision_type == "select_shooting_unit"
    step = shooting_request(session, "own:prince")
    rows = weapon_rows(step)
    (row,) = rows
    assert row["weapon_profile_id"] == "000004086:infernal-cannon:standard"
    players = ("owner", "opponent")
    views = [session.view(viewer_player_id=p) for p in players]
    before = session.to_persistence_payload()
    assert isinstance(before, dict)
    for target, code in (
        ("foe:lucius", "target_not_canonical_rules_unit"),
        ("foe:escorts", "target_not_canonical_rules_unit"),
        ("foe:missing", "unknown_target_unit"),
        ("own:prince", "target_not_enemy_unit"),
    ):
        rejected = session.submit_parameterized_payload(
            request_id=step.request_id,
            result_id="shoot",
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
        assert violation["violation_code"] == code
        assert violation["field"] == "declarations"
        assert session.lifecycle.pending_decision_request() == step
        after = session.to_persistence_payload()
        assert isinstance(after, dict)
        assert after["rng_state"] == before["rng_state"]
        assert after == before
        assert [session.view(viewer_player_id=p) for p in players] == views

    session = LocalGameSession.from_persistence_payload(before)
    assert session.lifecycle.pending_decision_request() == step
    assert [session.view(viewer_player_id=p) for p in players] == views
    accepted = session.submit_parameterized_payload(
        request_id=step.request_id,
        result_id="shoot",
        payload=shooting_payload(step, rows, ["attached-unit:foe:escorts"]),
    )
    assert accepted.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    finish_attacks(session)
    assert len([e for e in events(session, "attack_sequence_step") if e["step"] == "hit"]) == 3
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for player in players:
        assert restored.view(viewer_player_id=player) == session.view(viewer_player_id=player)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="target-identity")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == saved["event_log_hash"]
