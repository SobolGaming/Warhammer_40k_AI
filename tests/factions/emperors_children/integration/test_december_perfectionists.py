"""December Infractor shooting with and without Lord Exultant."""

from dataclasses import replace

import pytest

from tests.support.faction_batch01 import INFRACTORS, LORD, anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import (
    choose,
    declare_shooting,
    pending,
    shooting_request,
    weapon_rows,
)
from tests.support.section12_fixtures import begin, finite_default
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08 as court,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


@pytest.mark.parametrize(
    ("attached", "auto"),
    [(True, True), (True, False), (False, False)],
    ids=["automatic", "roll", "unled"],
)
def test_perfectionists(attached: bool, auto: bool) -> None:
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

    # The December MFM roster retains the earlier Lord grant. Core 1.7 section 24.23
    # makes automatic wounding optional for each critical hit.
    (grant,) = (
        a
        for a in catalog.datasheet_by_id(LORD).abilities
        if a.ability_id == f"{LORD}:perfectionists"
    )
    assert (
        grant.effect_description
        == "While this model is leading a unit, weapons equipped by models "
        "in that unit have the [LETHAL HITS] ability."
    )
    (source,) = (
        s
        for s in prices.source_audit().observations
        if s.source_id == "faction-app:emperors-children:datasheet:lord-exultant"
    )
    assert source.app_version == "1008"
    assert "Leads\nINFRACTORS\n" in source.operative_text
    assert f"Perfectionists\n\n{grant.effect_description}\n" in source.operative_text
    own: tuple[UnitMusterSelection, ...] = (selection(defs, INFRACTORS, "body"),)
    if attached:
        own += (selection(defs, LORD, "leader"),)
    battle = scene(
        defs,
        own,
        (selection(defs, "000004086", "target"),),
        phase=BattlePhase.SHOOTING,
        seed="ec-perfect" if attached else "ec-unled",
        attachments=(AttachmentDeclaration("leader", "body"),) if attached else (),
        detachment_id_by_faction={"emperors-children": "court-of-the-phoenician"},
    )
    locate(battle, "own:body", tuple(Pose.at(10, 10 + i * 1.4) for i in range(5)))
    if attached:
        locate(battle, "own:leader", (Pose.at(8.5, 13),))
    locate(battle, "foe:target", (Pose.at(18, 13),))
    anchor(battle)
    session = battle.session
    start = begin(session)
    assert start.decision_type == "select_shooting_unit"
    group = "attached-unit:own:body" if attached else "own:body"
    step = shooting_request(session, group)
    pistol = f"{INFRACTORS}:bolt-pistol:standard"
    # Declare one standard profile per physical copy and leave the Lord silent.
    rows = [
        r for r in weapon_rows(step) if not str(r["weapon_profile_id"]).endswith(":supercharge")
    ]
    targets = ["foe:target" if r["weapon_profile_id"] == pistol else None for r in rows]
    assert targets.count("foe:target") == 5
    declare_shooting(session, step, rows, targets)
    if attached:
        step = pending(session)
        assert step.decision_type == "select_lethal_hit_wound"
        assert step.actor_id == "owner"
        assert [o.option_id for o in step.options] == ["auto-wound", "roll-to-wound"]
        data = step.payload
        assert isinstance(data, dict)
        assert data["source_phase"] == "shooting"
        assert data["attacking_unit_instance_id"] == group
        assert data["attacker_model_instance_id"] in battle.units["own:body"].own_model_ids()
        assert data["weapon_profile_id"] == pistol
        profile = data["weapon_profile"]
        assert isinstance(profile, dict)
        sources = profile["source_ids"]
        assert isinstance(sources, list)
        assert any(grant.ability_id in str(s) for s in sources)
        hit = data["hit_roll"]
        assert isinstance(hit, dict)
        assert hit["unmodified_roll"] == 6
        assert hit["critical"] is True
        assert not any(e["step"] == "wound" for e in events(session, "attack_sequence_step"))
        session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
        assert pending(session) == step
        choose(session, step, "auto-wound" if auto else "roll-to-wound")
    for _ in range(40):
        if events(session, "attack_sequence_completed"):
            break
        assert pending(session).decision_type != "select_lethal_hit_wound"
        finite_default(session)
    else:
        raise AssertionError("Infractors did not finish shooting")
    criticals = successes = automatic = rolled = 0
    for event in events(session, "attack_sequence_step"):
        result = event["payload"]
        assert isinstance(result, dict)
        if event["step"] == "hit":
            assert result["weapon_profile_id"] == pistol
            successes += int(result["successful"] is True)
        elif event["step"] == "critical_hit":
            criticals += 1
        elif event["step"] == "wound":
            if result["skipped"]:
                assert result["roll_state"] is None
                assert result["successful"] is True
                assert result["critical"] is False
                automatic += 1
            else:
                assert result["roll_state"] is not None
                assert result["target_number"] == 6
                rolled += 1
    assert criticals == 1
    assert automatic == int(auto)
    assert rolled == successes - automatic
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="ec-perfectionists")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == saved["event_log_hash"]
