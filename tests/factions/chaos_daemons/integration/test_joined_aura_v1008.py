"""Stock Tormentbringer aura measured from its physical source in a joined unit."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
from tests.factions.chaos_daemons.hellflayers import attached_hellflayers_config
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section11_fixtures import choose
from tests.support.section12_fixtures import declare, decline_moves, select_fight
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.return_placement_legality import validate_model_placement_endpoints
from warhammer40k_core.engine.unit_coherency import assert_battlefield_rules_units_in_coherency
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize(("gap", "granted"), [(6.0, True), (6.01, False)])
def test_attached_aura_uses_leader_not_nearer_hellflayer(gap: float, granted: bool) -> None:
    # Long axes along x. 120 mm and 60 mm bases. Only the leader moves.
    life, units = formation_scene(
        config=replace(
            attached_hellflayers_config(1), private_rng_seed=("08" if granted else "05") * 32
        ),
        origins={
            "leader": Pose.at(26 - (90 / 25.4 + gap), 55),
            "guard": Pose.at(21.5, 55),
            "harp": Pose.at(26, 55),
            "belakor": Pose.at(29.8, 55),
            "other": Pose.at(5, 55),
        },
        battle_phase=BattlePhase.FIGHT,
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
        placement_label="joined aura",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=descriptor)
    session = formation_session(life)
    assert decline_moves(session).decision_type == "select_fight_activation"
    request = select_fight(session, units["harp"].unit_instance_id)
    if request.decision_type == "select_fight_unit_grant":
        request = choose(session, "decline_fight_unit_grant", result_id="no-grant")
    assert request.decision_type == "submit_melee_declaration"
    row = next(r for r in weapon_rows(request) if r["engaged_target_unit_instance_ids"])
    assert payload_object(row["weapon_profile"])["profile_id"] == "000001589:ravaging-claws:1"
    context = payload_object(row["weapon_ability_selection_context"])
    targets = context["target_profiles"]
    assert isinstance(targets, list)
    (target,) = targets
    assert payload_object(target)["target_unit_instance_id"] == units["belakor"].unit_instance_id
    resolved = payload_object(payload_object(target)["weapon_profile"])
    expected = [AbilityDescriptor.devastating_wounds().to_payload()]
    if granted:
        expected.append(AbilityDescriptor.sustained_hits(1).to_payload())
    assert resolved["abilities"] == expected
    sources = resolved.get("ability_sources", [])
    assert isinstance(sources, list)
    aura = "40k-app:v1008:chaos-daemons:tormentbringer:000004100:tormentbringer"
    ids = [
        payload_object(s)["source_instance_id"]
        for s in sources
        if payload_object(s)["source_id"] == aura
    ]
    assert ids == (list(units["leader"].own_model_ids()) if granted else [])
    session = resume(session)
    assert declare(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert events(session.lifecycle, "attack_sequence_completed")
    steps = [payload_object(e.payload) for e in events(session.lifecycle, "attack_sequence_step")]
    hits = [payload_object(s["payload"]) for s in steps if s["step"] == "hit"]
    assert len(hits) == 5
    assert any(h["critical"] for h in hits), hits
    for hit in hits:
        assert hit["generated_hits"] == (2 if granted and hit["critical"] else 1)
    assert_replay(session)


def test_precision_removes_aura_before_other_hellflayer_fights() -> None:
    from tests.epic_challenge_helpers import (
        epic_proposal,
        epic_request,
        submit_all_melee,
        submit_epic,
    )
    from tests.factions.chaos_daemons.december_formation import formation_model_scene
    from tests.factions.chaos_daemons.hellflayers import leave_one_wound
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from tests.support.section11_fixtures import begin
    from tests.support.section11_fixtures import events as rows
    from tests.support.section12_fixtures import melee_payload
    from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
    from warhammer40k_core.engine.command_points import CommandPointSourceKind
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
    from warhammer40k_core.engine.weapon_instances import (
        equipped_weapon_profile_instances_for_model,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_sources_v1008 as src,
    )

    (page,) = [
        o
        for o in src.source_audit(src.BOUNDED_ID).observations
        if o.source_id.endswith(":tormentbringer")
    ]
    assert (
        page.source_observation_sha256
        == "9b0ed39a0c23c650272b463612e9494187147bfb7816ac3ad77426da06b64076"
    )
    assert (
        'within 6" of this model, melee weapons in that unit have the [SUSTAINED HITS 1]'
        in page.operative_text
    )
    aura = "40k-app:v1008:chaos-daemons:tormentbringer:000004100:tormentbringer"
    seed = "01"
    config = replace(attached_hellflayers_config(2), private_rng_seed=seed * 32)
    life, units = formation_model_scene(
        config=config,
        poses={
            "harp": (Pose.at(5, 57.5),),
            "guard": (Pose.at(20, 57.5), Pose.at(15, 57.5)),
            "leader": (Pose.at(25, 57.5),),
            "belakor": (Pose.at(30, 57.5),),
            "other": (Pose.at(34.8, 57.5),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    state = life.state
    assert state
    group = "attached-unit:" + units["guard"].unit_instance_id
    (bearer,) = units["leader"].own_model_ids()
    state.gain_command_points(
        player_id="player-b",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    leave_one_wound(life, group, bearer, initial=12, key="fixture:prior:" + bearer)
    scenario = battlefield_scenario_for_state(state=state)
    desc = state.ruleset_descriptor_for_runtime_policy()
    board = scenario.battlefield_state
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=desc,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="chariots",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=desc)
    assert config.army_catalog
    other = units["other"]
    (ally,) = other.own_models
    target = units["belakor"].unit_instance_id
    assert active_ability_model_ids_for_unit(state=state, unit=units["leader"]) == (bearer,)
    registry = runtime_content_bundle(life).runtime_modifier_registry
    equipped = equipped_weapon_profile_instances_for_model(
        model=ally, army_catalog=config.army_catalog
    )
    profiles = {e.weapon_profile.profile_id: e.weapon_profile for e in equipped}
    melee = {
        "000001144:slashing-claws:1",
        "000001144:lashes-of-torment:2",
        "000001144:seeker-tongues:1",
    }
    assert set(profiles) == melee | {"000001144:lashes-of-torment:1"}
    for key, profile in profiles.items():
        context = WeaponProfileModifierContext(
            state,
            BattlePhase.FIGHT if key in melee else BattlePhase.SHOOTING,
            other.unit_instance_id,
            ally.model_instance_id,
            target,
            profile,
        )
        active = registry.modified_weapon_profile(context)
        grants = [g.source_instance_id for g in active.ability_sources if g.source_id == aura]
        assert grants == ([bearer] if key in melee else [])
    s = formation_session(life)
    epic = epic_request(s, player="player-b")
    submit_epic(s, epic, epic_proposal(epic, model_id=units["belakor"].own_model_ids()[0]))
    request = begin(s)
    assert request.decision_type == "submit_melee_declaration", request.decision_type
    (strike,) = [
        w
        for w in weapon_rows(request)
        if w["weapon_profile_id"] == "000001148:the-blade-of-shadows:strike"
    ]
    assert strike["engaged_target_unit_instance_ids"] == [other.unit_instance_id, group]
    proposal = payload_object(melee_payload(request, attack=False))
    proposal["declarations"] = [
        {
            "attacker_model_instance_id": strike["model_instance_id"],
            "wargear_id": strike["wargear_id"],
            "weapon_profile_id": strike["weapon_profile_id"],
            "weapon_instance_id": strike["weapon_instance_id"],
            "selected_weapon_ability_ids": [],
            "target_allocations": [{"target_unit_instance_id": group}],
        }
    ]
    status = s.submit_parameterized_payload(
        request_id=request.request_id, result_id="strike", payload=proposal
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message

    precision = begin(s)
    assert (precision.actor_id, precision.decision_type) == (
        "player-b",
        "select_precision_allocation",
    )
    allocation = choose(s, "allocation-group:character:" + bearer, result_id="precision-0")
    assert (allocation.actor_id, allocation.decision_type) == (
        "player-a",
        "select_damage_allocation_model",
    )
    first, second = units["guard"].own_model_ids()
    assert {o.option_id for o in allocation.options} == {first, second}
    choose(s, first, result_id="guard-1")
    for i, mid in enumerate((bearer, first), 2):
        r = begin(s)
        assert (r.actor_id, r.decision_type) == ("player-a", "select_destruction_reaction")
        cause = payload_object(payload_object(r.payload)["destruction_context"])
        assert cause["model_instance_id"] == mid
        assert cause["context_kind"] == "fight_on_death_retention"
        assert any(
            o.option_id.startswith(
                "40k-app:v1008:chaos-daemons:tormentbringer:000004100:hysterical-frenzy:"
            )
            for o in r.options
        )
        s = resume(s)
        choose(s, DECLINE_DESTRUCTION_REACTION_OPTION_ID, result_id=f"decline-{i}")
    s = resume(s)
    after = s.lifecycle.state
    assert after
    assert after.battlefield_state
    assert [d["model_instance_id"] for d in rows(s, "model_destroyed")] == [bearer, first]
    assert second in after.battlefield_state.placed_model_ids()
    army = after.army_definition_for_player("player-a")
    assert army
    leader = army.source_unit_by_id(units["leader"].unit_instance_id)
    assert not active_ability_model_ids_for_unit(state=after, unit=leader)
    assert begin(s).actor_id == "player-a"
    request = select_fight(s, other.unit_instance_id)
    if request.decision_type == "select_fight_unit_grant":
        request = choose(s, "decline_fight_unit_grant", result_id="no-grant")
    assert request.decision_type == "submit_melee_declaration"
    available = weapon_rows(request)
    assert {str(w["weapon_profile_id"]) for w in available} == melee
    for w in available:
        assert w["model_instance_id"] == ally.model_instance_id
        assert w["engaged_target_unit_instance_ids"] == [target]
        targets = payload_object(w["weapon_ability_selection_context"])["target_profiles"]
        assert isinstance(targets, list)
        (selected,) = targets
        resolved = payload_object(payload_object(selected)["weapon_profile"])
        assert (
            resolved["abilities"] == profiles[str(w["weapon_profile_id"])].to_payload()["abilities"]
        )
        grants_after = resolved.get("ability_sources", [])
        assert isinstance(grants_after, list)
        assert all(payload_object(g)["source_id"] != aura for g in grants_after)
    old = len(rows(s, "attack_sequence_step"))
    submit_all_melee(s, request)
    for index, count in enumerate((3, 2)):
        r = begin(s)
        assert (r.actor_id, r.decision_type) == ("player-a", "select_attack_weapon_group")
        assert len(r.options) == count
        choose(s, r.options[0].option_id, result_id=f"group-{index}")
    assert len(rows(s, "attack_sequence_completed")) == 2
    hits = [
        payload_object(e["payload"])
        for e in rows(s, "attack_sequence_step")[old:]
        if e["step"] == "hit"
    ]
    assert len(hits) == 15
    assert any(h["critical"] for h in hits)
    assert all(h["generated_hits"] == 1 for h in hits)
    assert_replay(s)


@pytest.mark.parametrize("leader_into_infantry", [True, False])
def test_joined_lashes_split_anti_infantry(leader_into_infantry: bool) -> None:
    from tests.factions.chaos_daemons.enrapturess import daemon_unit, muster_daemon_duel
    from tests.factions.chaos_daemons.hellflayers import lash_config
    from tests.support.section02_consumers import payload_text
    from tests.support.section04_fixtures import shooting_request
    from tests.support.section10_fixtures import accepted_pools, submit
    from tests.support.section11_fixtures import begin
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_sources_v1008 as src,
    )

    for package, slug, pin, shots in (
        (
            src.BOUNDED_ID,
            "tormentbringer",
            "9b0ed39a0c23c650272b463612e9494187147bfb7816ac3ad77426da06b64076",
            6,
        ),
        (
            src.HELLFLAYERS_ID,
            "hellflayers",
            "26ec7655514bd0139875a57501ca80c015aa606de6fef313a12b79838d754382",
            3,
        ),
    ):
        (card,) = (
            o for o in src.source_audit(package).observations if o.source_id.endswith(":" + slug)
        )
        assert card.source_observation_sha256 == pin
        assert (
            f'Lashes of torment (ranged)\nANTI-INFANTRY 3+\nASSAULT\nPISTOL\n12"\n{shots}\n'
            in card.operative_text
        )
    pair = lash_config()
    caster = daemon_unit("caster", 60, ("000001462:changecaster", 1))
    enemy = muster_daemon_duel("01", (caster,), (caster,))
    cfg = replace(
        pair, army_muster_requests=(pair.army_muster_requests[0], enemy.army_muster_requests[1])
    )
    life, units = formation_scene(
        config=cfg,
        origins={
            "leader": Pose.at(16, 57.5),
            "guard": Pose.at(21, 57.5),
            "caster": Pose.at(10, 57.5),
            "belakor": Pose.at(28, 57.5),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    assert life.state
    assert all(a.roster_legality_report.is_legal for a in life.state.army_definitions)
    assert "INFANTRY" in units["caster"].keywords
    assert "INFANTRY" not in units["belakor"].keywords
    group = "attached-unit:" + units["guard"].unit_instance_id
    s = formation_session(life)
    assert begin(s).decision_type == "select_shooting_unit"
    req = shooting_request(s, group)
    by_model = {payload_text(r["model_instance_id"]): r for r in weapon_rows(req)}
    assert len(by_model) == 2
    rows = [by_model[units[key].own_model_ids()[0]] for key in ("leader", "guard")]
    profiles = ["000004100:lashes-of-torment:1", "000001144:lashes-of-torment:1"]
    assert [r["weapon_profile_id"] for r in rows] == profiles
    infantry = units["caster"].unit_instance_id
    monster = units["belakor"].unit_instance_id
    targets = [infantry, monster] if leader_into_infantry else [monster, infantry]
    saved = s.to_persistence_payload()
    swapped = dict(rows[0], model_instance_id=rows[1]["model_instance_id"])
    bad = submit(s, [swapped, rows[1]], targets, "normal", result_id="wrong-bearer")
    assert bad.status_kind is LifecycleStatusKind.INVALID
    errors = payload_object(payload_object(bad.payload)["proposal_validation"])["violations"]
    assert isinstance(errors, list)
    assert [payload_object(e)["violation_code"] for e in errors] == [
        "weapon_declaration_unavailable"
    ]
    assert saved == s.to_persistence_payload()
    status = submit(s, rows, targets, "normal", result_id="split")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    pools = accepted_pools(s)
    for pool, row, target, n in zip(pools, rows, targets, (6, 3), strict=True):
        assert pool["attacker_model_instance_id"] == row["model_instance_id"]
        assert pool["weapon_instance_id"] == row["weapon_instance_id"]
        assert pool["weapon_profile_id"] == row["weapon_profile_id"]
        assert pool["target_unit_instance_id"] == target
        assert pool["attacks"] == n
    s = resume(s)
    q = begin(s)
    assert q.decision_type == "select_resolve_target_unit", q.decision_type
    assert q.actor_id == "player-a"
    options = {
        payload_text(payload_object(o.payload)["target_unit_instance_id"]): o.option_id
        for o in q.options
    }
    assert set(options) == set(targets)
    choose(s, options[monster], result_id="monster-first")
    assert len(events(s.lifecycle, "attack_sequence_completed")) == 1, begin(s).decision_type
    steps = [payload_object(e.payload) for e in events(s.lifecycle, "attack_sequence_step")]
    wounds = [payload_object(e["payload"]) for e in steps if e["step"] == "wound"]
    assert {payload_text(w["weapon_profile_id"]) for w in wounds} == set(profiles)
    for w in wounds:
        index = profiles.index(payload_text(w["weapon_profile_id"]))
        threshold = 3 if targets[index] == infantry else 6
        face = w["unmodified_roll"]
        assert type(face) is int
        assert w["critical_threshold"] == threshold
        assert w["critical"] is (face >= threshold)
    assert_replay(resume(s))


@pytest.mark.parametrize("leader_into_infantry", [True, False])
def test_joined_melee_lashes(leader_into_infantry: bool) -> None:
    from tests.epic_challenge_helpers import submit_all_melee
    from tests.factions.chaos_daemons.enrapturess import daemon_unit, muster_daemon_duel
    from tests.factions.chaos_daemons.hellflayers import lash_config
    from tests.support.section11_fixtures import begin
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_sources_v1008 as src,
    )

    for package, slug, stats in (
        (src.BOUNDED_ID, "tormentbringer", "6\n2+"),
        (src.HELLFLAYERS_ID, "hellflayers", "3\n3+"),
    ):
        (card,) = (
            o for o in src.source_audit(package).observations if o.source_id.endswith(":" + slug)
        )
        assert (
            f"Lashes of torment (melee)\nANTI-INFANTRY 3+\nEXTRA ATTACKS\n{stats}\n4\n-1\n2\n"
            in card.operative_text
        )
    pair = lash_config()
    caster = daemon_unit("caster", 60, ("000001462:changecaster", 1))
    enemy = muster_daemon_duel("01", (caster,), (caster,))
    cfg = replace(
        pair, army_muster_requests=(pair.army_muster_requests[0], enemy.army_muster_requests[1])
    )
    life, units = formation_scene(
        config=cfg,
        origins={
            "leader": Pose.at(16, 57.5),
            "guard": Pose.at(21, 57.5),
            "caster": Pose.at(12.4 if leader_into_infantry else 24.6, 57.5),
            "belakor": Pose.at(26 if leader_into_infantry else 11, 57.5),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    assert life.state
    scenario = battlefield_scenario_for_state(state=life.state)
    descriptor = life.state.ruleset_descriptor_for_runtime_policy()
    board = scenario.battlefield_state
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=descriptor,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="joined melee",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=descriptor)
    assert "INFANTRY" in units["caster"].keywords
    assert "INFANTRY" not in units["belakor"].keywords
    group = "attached-unit:" + units["guard"].unit_instance_id
    s = formation_session(life)
    assert decline_moves(s).decision_type == "select_fight_activation"
    req = select_fight(s, group)
    if req.decision_type == "select_fight_unit_grant":
        req = choose(s, "decline_fight_unit_grant", result_id="no-grant")
    assert (req.actor_id, req.decision_type) == ("player-a", "submit_melee_declaration")
    infantry = units["caster"].unit_instance_id
    monster = units["belakor"].unit_instance_id
    leader = "000004100:lashes-of-torment:2"
    guard = "000001144:lashes-of-torment:2"
    against = {
        infantry: leader if leader_into_infantry else guard,
        monster: guard if leader_into_infantry else leader,
    }
    rows = weapon_rows(req)
    for target, profile in against.items():
        (row,) = (w for w in rows if w["weapon_profile_id"] == profile)
        assert row["is_extra_attacks"] is True
        assert (
            row["model_instance_id"]
            == units["leader" if profile == leader else "guard"].own_model_ids()[0]
        )
        assert row["engaged_target_unit_instance_ids"] == [target]
    saved = s.to_persistence_payload()
    assert declare(s, attack=False).status_kind is LifecycleStatusKind.INVALID
    assert saved == s.to_persistence_payload()
    submit_all_melee(s, req)
    s = resume(s)
    order = begin(s)
    assert order.decision_type == "select_resolve_target_unit"
    (first,) = (
        o for o in order.options if payload_object(o.payload)["target_unit_instance_id"] == monster
    )
    choose(s, first.option_id, result_id="monster")
    # Two choices per three-weapon model plus up to eight Seeker tongue dice.
    chosen: list[str] = []
    for i in range(12):
        if events(s.lifecycle, "attack_sequence_completed"):
            break
        r = begin(s)
        assert r.actor_id == "player-a"
        if r.decision_type == "select_lethal_hit_wound":
            context = payload_object(r.payload)
            assert context["weapon_profile_id"] in (
                "000004100:seeker-tongues:1",
                "000001144:seeker-tongues:1",
            )
            assert {o.option_id for o in r.options} == {"auto-wound", "roll-to-wound"}
            choose(s, "roll-to-wound", result_id=f"tongues-{i}")
            continue
        assert r.decision_type == "select_attack_weapon_group", r.decision_type
        pick = r.options[0]
        for option in r.options:
            gathered = payload_object(payload_object(option.payload)["gathered_group"])
            contributions = gathered["contributions"]
            assert isinstance(contributions, list)
            (single,) = contributions
            group_profile = payload_object(single)["weapon_profile_id"]
            if group_profile in (leader, guard):
                group_target = gathered["target_unit_instance_id"]
                assert isinstance(group_target, str)
                assert against[group_target] == group_profile
                assert gathered["total_attacks"] == (6 if group_profile == leader else 3)
                chosen.append(group_target)
                pick = option
                break
        choose(s, pick.option_id, result_id=f"group-{i}")
    assert chosen == [monster, infantry]
    assert len(events(s.lifecycle, "attack_sequence_completed")) == 1, begin(s).decision_type
    steps = [payload_object(e.payload) for e in events(s.lifecycle, "attack_sequence_step")]
    wounds = [payload_object(e["payload"]) for e in steps if e["step"] == "wound"]
    for target, profile in against.items():
        results = [w for w in wounds if w["weapon_profile_id"] == profile]
        assert results
        for w in results:
            face = w["unmodified_roll"]
            assert type(face) is int
            threshold = 3 if target == infantry else 6
            assert w["critical_threshold"] == threshold
            assert w["critical"] is (face >= threshold)
    assert_replay(resume(s))


@pytest.mark.parametrize("front", ["guard", "leader"])
def test_joined_assault_follows_physical_range(front: str) -> None:
    from tests.factions.chaos_daemons.hellflayers import lash_config
    from tests.factions.chaos_daemons.movement import move_formation
    from tests.support.section10_fixtures import accepted_pools, submit
    from tests.support.section11_fixtures import begin
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit as placed_models,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_sources_v1008 as src,
    )

    for package, slug, shots in (
        (src.BOUNDED_ID, "tormentbringer", 6),
        (src.HELLFLAYERS_ID, "hellflayers", 3),
    ):
        (card,) = (
            o for o in src.source_audit(package).observations if o.source_id.endswith(":" + slug)
        )
        assert (
            f'Lashes of torment (ranged)\nANTI-INFANTRY 3+\nASSAULT\nPISTOL\n12"\n{shots}\n'
            in card.operative_text
        )
    rear = "guard" if front == "leader" else "leader"
    life, units = formation_scene(
        config=lash_config(),
        origins={rear: Pose.at(16, 57.5), front: Pose.at(21, 57.5), "harp": Pose.at(37, 57.5)},
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    assert life.state is not None
    assert all(a.roster_legality_report.is_legal for a in life.state.army_definitions)
    group = "attached-unit:" + units["guard"].unit_instance_id
    target = units["harp"].unit_instance_id
    (enemy,) = placed_models(state=life.state, unit_instance_id=target)
    chariots = placed_models(state=life.state, unit_instance_id=group)
    assert len(chariots) == 2
    assert all(m.range_to(enemy) > 12 for m in chariots)
    s = formation_session(life)
    assert begin(s).decision_type == "select_movement_unit"
    choose(s, group, result_id="activate")
    proposal = choose(s, "advance", result_id="advance")
    moved = move_formation(s, proposal, 3)
    assert moved.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, moved.message
    (resolved,) = events(s.lifecycle, "advance_roll_resolved")
    assert payload_object(resolved.payload)["unit_instance_id"] == group
    s = resume(s)
    state = s.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    (victim,) = placed_models(state=state, unit_instance_id=target)
    in_range = {
        m.model_id
        for m in placed_models(state=state, unit_instance_id=group)
        if m.range_to(victim) <= 12
    }
    assert in_range == set(units[front].own_model_ids())
    for key, x in ((rear, 19), (front, 24)):
        placed = state.battlefield_state.model_placement_by_id(units[key].own_model_ids()[0])
        assert placed.pose.position.x == x
    assert begin(s).decision_type == "select_shooting_unit"
    mode = choose(s, group, result_id="shoot")
    assert [o.option_id for o in mode.options] == ["assault"]
    req = choose(s, "assault", result_id="mode")
    assert req.actor_id == "player-a"
    rows = weapon_rows(req)
    assert len(rows) == 2
    (near,) = (r for r in rows if r["model_instance_id"] == units[front].own_model_ids()[0])
    (far,) = (r for r in rows if r["model_instance_id"] == units[rear].own_model_ids()[0])
    assert near["weapon_profile_id"] == (
        "000001144:lashes-of-torment:1" if front == "guard" else "000004100:lashes-of-torment:1"
    )
    before = s.to_persistence_payload()
    wrong = submit(s, [near], [target], "normal", result_id="wrong-mode")
    assert wrong.status_kind is LifecycleStatusKind.INVALID
    assert before == s.to_persistence_payload()
    refused = submit(s, [near, far], [target, target], "assault", result_id="rear-out-of-range")
    assert refused.status_kind is LifecycleStatusKind.INVALID
    violations = payload_object(payload_object(refused.payload)["proposal_validation"])[
        "violations"
    ]
    assert isinstance(violations, list)
    assert [payload_object(v)["violation_code"] for v in violations] == ["target_out_of_range"]
    assert before == s.to_persistence_payload()
    s = resume(s)
    fired = submit(s, [near], [target], "assault")
    assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
    (pool,) = accepted_pools(s)
    assert pool["shooting_type"] == "assault"
    assert pool["attacker_model_instance_id"] == units[front].own_model_ids()[0]
    assert pool["weapon_instance_id"] == near["weapon_instance_id"]
    assert pool["target_unit_instance_id"] == target
    assert pool["attacks"] == (3 if front == "guard" else 6)
    assert len(events(s.lifecycle, "attack_sequence_completed")) == 1
    assert_replay(resume(s))


def test_joined_tongues_keep_physical_lethal_hits() -> None:
    from tests.factions.chaos_daemons.hellflayers import lash_config
    from tests.support.section02_consumers import payload_text
    from tests.support.section11_fixtures import begin
    from tests.support.section12_fixtures import melee_payload
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_sources_v1008 as src,
    )

    pair = lash_config()
    config = replace(
        pair,
        private_rng_seed="06" * 32,
        army_muster_requests=(
            pair.army_muster_requests[0],
            attached_hellflayers_config(1).army_muster_requests[1],
        ),
    )
    life, units = formation_scene(
        config=config,
        origins={
            "leader": Pose.at(16, 57.5),
            "guard": Pose.at(21, 57.5),
            "belakor": Pose.at(18.5, 53.5),
        },
        battle_phase=BattlePhase.FIGHT,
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
        placement_label="joined tongues",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=descriptor)
    group = "attached-unit:" + units["guard"].unit_instance_id
    target = units["belakor"].unit_instance_id
    s = formation_session(life)
    assert decline_moves(s).decision_type == "select_fight_activation"
    req = select_fight(s, group)
    if req.decision_type == "select_fight_unit_grant":
        req = choose(s, "decline_fight_unit_grant", result_id="no-grant")
    assert (req.actor_id, req.decision_type) == ("player-a", "submit_melee_declaration")
    rows = {payload_text(w["weapon_profile_id"]): w for w in weapon_rows(req)}
    tongues: dict[str, str] = {}
    assert len(rows) == 6
    for package, slug, uid, sheet in (
        (src.BOUNDED_ID, "tormentbringer", "leader", "000004100"),
        (src.HELLFLAYERS_ID, "hellflayers", "guard", "000001144"),
    ):
        (card,) = (
            o for o in src.source_audit(package).observations if o.source_id.endswith(":" + slug)
        )
        assert "Seeker tongues\nEXTRA ATTACKS\nLETHAL HITS\n4\n4+\n4\n0\n1\n" in card.operative_text
        profile = sheet + ":seeker-tongues:1"
        row = rows[profile]
        tongues[profile] = units[uid].own_model_ids()[0]
        assert row["model_instance_id"] == tongues[profile]
        assert row["is_extra_attacks"] is True
        assert row["fixed_attacks"] == 4
        assert row["engaged_target_unit_instance_ids"] == [target]
    for i, duplicate in enumerate([*tongues, None]):
        proposal = payload_object(melee_payload(req, attack=False))
        keys = list(rows)
        if duplicate:
            keys.append(duplicate)
        proposal["declarations"] = validate_json_value(
            [
                {
                    "attacker_model_instance_id": rows[k]["model_instance_id"],
                    "weapon_instance_id": rows[k]["weapon_instance_id"],
                    "wargear_id": rows[k]["wargear_id"],
                    "weapon_profile_id": k,
                    "target_allocations": [{"target_unit_instance_id": target}],
                }
                for k in keys
            ]
        )
        before = s.to_persistence_payload()
        status = s.submit_parameterized_payload(
            request_id=req.request_id, result_id=f"tongues-{i}", payload=proposal
        )
        if duplicate:
            assert status.status_kind is LifecycleStatusKind.INVALID
            errors = payload_object(payload_object(status.payload)["proposal_validation"])[
                "violations"
            ]
            assert isinstance(errors, list)
            assert [payload_object(e)["violation_code"] for e in errors] == [
                "duplicate_melee_weapon_declaration"
            ]
            assert before == s.to_persistence_payload()
        else:
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    s = resume(s)
    lethal: dict[str, str] = {}
    automatic: set[str] = set()
    for i in range(14):
        if events(s.lifecycle, "attack_sequence_completed"):
            break
        r = begin(s)
        assert r.actor_id == "player-a"
        if r.decision_type == "select_lethal_hit_wound":
            data = payload_object(r.payload)
            key = payload_text(data["weapon_profile_id"])
            assert data["attacker_model_instance_id"] == tongues[key]
            assert data["target_unit_instance_id"] == target
            aid = payload_text(data["attack_context_id"])
            assert aid not in lethal
            assert {o.option_id for o in r.options} == {"auto-wound", "roll-to-wound"}
            if not lethal:
                s = resume(s)
            # Accept the first critical hit per bearer and roll normally for the rest.
            if key not in lethal.values():
                automatic.add(aid)
            lethal[aid] = key
            choose(
                s, "auto-wound" if aid in automatic else "roll-to-wound", result_id=f"choice-{i}"
            )
        else:
            assert r.decision_type == "select_attack_weapon_group", r.decision_type
            pick = r.options[0]
            for option in r.options:
                group_data = payload_object(payload_object(option.payload)["gathered_group"])
                contributions = group_data["contributions"]
                assert isinstance(contributions, list)
                if payload_object(contributions[0])["weapon_profile_id"] in tongues:
                    pick = option
                    break
            choose(s, pick.option_id, result_id=f"group-{i}")
    assert len(events(s.lifecycle, "attack_sequence_completed")) == 1
    steps = [payload_object(e.payload) for e in events(s.lifecycle, "attack_sequence_step")]
    hits = {
        payload_text(e["attack_context_id"]): payload_object(e["payload"])
        for e in steps
        if e["step"] == "hit"
    }
    wounds = {
        payload_text(e["attack_context_id"]): payload_object(e["payload"])
        for e in steps
        if e["step"] == "wound"
    }
    for profile in tongues:
        assert sum(h["weapon_profile_id"] == profile for h in hits.values()) == 4
    assert set(lethal.values()) == set(tongues), lethal
    assert set(lethal) == {
        k for k, h in hits.items() if h["weapon_profile_id"] in tongues and h["critical"]
    }
    assert automatic == {k for k, w in wounds.items() if w["skipped"]}
    assert {lethal[k] for k in lethal.keys() - automatic} == set(tongues)
    for aid, key in lethal.items():
        assert hits[aid]["weapon_profile_id"] == key
        assert hits[aid]["generated_hits"] == 2
        if aid in automatic:
            assert wounds[aid]["successful"] is True
            assert wounds[aid]["critical"] is False
            assert wounds[aid]["unmodified_roll"] is None
        else:
            assert wounds[aid]["unmodified_roll"] in range(1, 7)
        extra = wounds[aid + ":generated-hit-002"]
        assert extra["skipped"] is False
        assert extra["unmodified_roll"] in range(1, 7)
    assert_replay(resume(s))
