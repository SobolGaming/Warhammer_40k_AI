"""Lord Kakophonist leading December bodyguards in native Shooting."""

from dataclasses import replace

import pytest

from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import (
    declare_shooting,
    finish_attacks,
    pending,
    shooting_payload,
    shooting_request,
    weapon_rows,
)
from tests.support.section12_fixtures import begin
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08 as court,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

TERMINATORS = "000004081"
NOISE = "000004088"
KAKOPHONIST = "000004084"


@pytest.mark.parametrize(
    ("sheet", "attached"),
    [(TERMINATORS, True), (NOISE, True), (NOISE, False)],
    ids=["terminators", "noise", "unled"],
)
def test_obsessive_annunciation(sheet: str, attached: bool) -> None:
    catalog, geometry = prices.roster_catalog("court-of-slaughter")
    # The isolated Shooting harness uses a fixed pair of mission dispositions.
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

    lord = catalog.datasheet_by_id(KAKOPHONIST)
    (grant,) = (
        a for a in lord.abilities if a.ability_id == f"{KAKOPHONIST}:obsessive-annunciation"
    )
    # The December roster preserves the bridge text. MFM confirms the two leader targets.
    assert grant.effect_description == (
        "While this model is leading a unit, ranged weapons equipped by models in that "
        "unit have the [SUSTAINED HITS 1] ability."
    )
    rule = (
        prices.source_package()
        .faction_by_id("emperors-children")
        .unit_by_record_id("units-lord-kakophonist")
        .leader_allowance
    )
    assert rule is not None
    assert set(rule.allowed_bodyguard_unit_ids) == {"chaos-terminators", "noise-marines"}
    assert {
        target.bodyguard_datasheet_id
        for eligibility in lord.attachment_eligibilities
        for target in eligibility.targets
    } == {TERMINATORS, NOISE}
    n = 5 if sheet == TERMINATORS else 6
    own: tuple[UnitMusterSelection, ...] = (selection(defs, sheet, "body"),)
    if attached:
        own += (selection(defs, KAKOPHONIST, "leader"),)
    battle = scene(
        defs,
        own,
        (selection(defs, "000004086", "target"),),
        phase=BattlePhase.SHOOTING,
        seed="ec-kako",
        attachments=(AttachmentDeclaration("leader", "body"),) if attached else (),
        detachment_id_by_faction={"emperors-children": "court-of-the-phoenician"},
    )
    locate(battle, "own:body", tuple(Pose.at(10, 10 + i * 1.65) for i in range(n)))
    if attached:
        locate(battle, "own:leader", (Pose.at(8.3, 13),))
    locate(battle, "foe:target", (Pose.at(18, 13),))
    anchor(battle)
    session = battle.session
    assert begin(session).decision_type == "select_shooting_unit"
    step = shooting_request(session, "attached-unit:own:body" if attached else "own:body")
    rows = weapon_rows(step)
    profile_id = (
        f"{sheet}:combi-bolter:standard"
        if sheet == TERMINATORS
        else f"{sheet}:sonic-blaster:standard"
    )
    targets = ["foe:target" if r["weapon_profile_id"] == profile_id else None for r in rows]
    assert targets.count("foe:target") == n
    if attached:
        # The leader cannot fire a bodyguard's weapon.
        leader = next(
            i
            for i, r in enumerate(rows)
            if r["weapon_profile_id"] == f"{KAKOPHONIST}:screamer-pistol:standard"
        )
        forged = list(rows)
        forged[leader] = {**rows[leader], "weapon_profile_id": profile_id}
        before = session.lifecycle.to_payload()
        bad = session.submit_parameterized_payload(
            request_id=step.request_id,
            result_id="cross-card",
            payload=shooting_payload(step, forged, ["foe:target"] * len(rows)),
        )
        assert bad.status_kind is LifecycleStatusKind.INVALID
        assert session.lifecycle.to_payload() == before
    declare_shooting(session, step, rows, targets)
    finish_attacks(session)
    hits = success = crits = wounds = 0
    for event in events(session, "attack_sequence_step"):
        result = event["payload"]
        assert isinstance(result, dict)
        if event["step"] == "hit":
            assert result["weapon_profile_id"] == profile_id
            hits += 1
            success += int(result["successful"] is True)
            critical = result["critical"] is True
            crits += int(critical)
            assert result["generated_hits"] == 1 + int(critical and attached)
        elif event["step"] == "wound":
            wounds += 1
    assert hits == (20 if sheet == TERMINATORS else 18)
    assert crits > 0
    assert wounds == success + (crits if attached else 0)
    # The Prince is not Infantry. Only the bodyguard's own post-shot rule applies.
    post = pending(session)
    assert post.decision_type == "select_catalog_post_shoot_hit_target_effect"
    assert post.actor_id == "owner"
    assert isinstance(post.payload, dict)
    assert post.payload["available_target_unit_instance_ids"] == ["foe:target"]
    assert post.payload["ability_name"] == (
        "Lethal Obsession" if sheet == TERMINATORS else "Terrifying Crescendo"
    )
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert pending(restored) == post
    assert restored.to_persistence_payload() == saved
    for player in ("owner", "opponent"):
        assert restored.view(viewer_player_id=player) == session.view(viewer_player_id=player)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ec-kakophonist")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert isinstance(saved, dict)
    assert replay.final_event_log_hash == saved["event_log_hash"]
