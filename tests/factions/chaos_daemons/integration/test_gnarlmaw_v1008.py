"""December Fortification engagement targeting with real Psychic choices."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import (
    formation_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import events, exact_restore
from tests.factions.chaos_daemons.slimux import slimux_config
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("mixed", [False, True])
def test_gnarlmaw_engaged_enemy(mixed: bool) -> None:
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import finish_attacks, shooting_request, weapon_rows
    from tests.support.section10_fixtures import accepted_pools, submit
    from warhammer40k_core.engine.shooting_targets import FORTIFICATION_ENGAGEMENT_RULE_ID

    # The stock Gnarlmaw uses the disclosed nominal footprint in the December catalog.
    life, units = formation_scene(
        config=replace(
            slimux_config(attached=False, gnarlmaw=True, opposed_casters=True),
            private_rng_seed="01" * 32,
        ),
        origins={
            "horticulous-slimux": Pose.at(5, 55),
            "beasts-of-nurgle": Pose.at(30, 52) if mixed else Pose.at(9, 55),
            "feculent-gnarlmaw": Pose.at(34, 55),
            "changecaster": Pose.at(18, 55),
            "enemy": Pose.at(30, 55),
            "belakor": Pose.at(25, 49),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    fort = units["feculent-gnarlmaw"]
    assert any(
        a.source_id == "40k-app:v1008:chaos-daemons:feculent-gnarlmaw:000001470:fortification"
        for a in fort.datasheet_abilities
    )
    session = formation_session(life)
    start = begin(session)
    assert start.decision_type == "select_shooting_unit", start.decision_type
    req = shooting_request(session, units["changecaster"].unit_instance_id)
    (row,) = (
        i for i in weapon_rows(req) if i["weapon_profile_id"] == "000001462:arcane-fireball:1"
    )
    target = units["enemy"].unit_instance_id
    assert life.state is not None
    engaged = set(
        current_physically_engaged_enemy_rules_unit_ids(state=life.state, unit_instance_id=target)
    )
    expected_ids = {fort.unit_instance_id}
    if mixed:
        expected_ids.add(units["beasts-of-nurgle"].unit_instance_id)
    assert engaged == expected_ids
    before = life.to_payload()
    result = submit(session, [row], [target], "normal")
    if mixed:
        assert result.status_kind is LifecycleStatusKind.INVALID, result.message
        assert life.to_payload() == before
        target = units["belakor"].unit_instance_id
        result = submit(session, [row], [target], "normal", result_id="alternative")
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    (pool,) = accepted_pools(session)
    assert pool["target_unit_instance_id"] == target
    assert pool["hit_roll_modifier"] == (0 if mixed else -1)
    if not mixed:
        exact_restore(life)
        for index in range(3):
            decision = begin(session)
            assert decision.decision_type == "select_psychic_attack_modifier_ignores"
            assert decision.actor_id == "player-a"
            payload = payload_object(decision.payload)
            assert payload["target_unit_instance_id"] == target
            assert payload["attacker_model_instance_id"] == row["model_instance_id"]
            assert payload["hit_roll_modifier"] == -1
            choice = "ignore-detrimental-modifiers" if index == 1 else "keep-all-modifiers"
            choose(session, choice, result_id=f"fortification-{index}")
    finish_attacks(session)
    hits = [
        payload_object(step["payload"])
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "hit"
    ]
    assert len(hits) == 3
    expected = [0, 0, 0] if mixed else [-1, 0, -1]
    assert [hit["capped_modifier"] for hit in hits] == expected
    if not mixed:
        for hit, value in zip(hits, expected, strict=True):
            selection = payload_object(hit["psychic_modifier_selection"])
            assert selection["effective_hit_roll_modifier"] == value
            modifiers = selection["modifiers"]
            assert isinstance(modifiers, list)
            (modifier,) = modifiers
            provenance = payload_object(payload_object(modifier)["modifier"])
            assert provenance["source_id"] == FORTIFICATION_ENGAGEMENT_RULE_ID
            assert provenance["operand"] == -1
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="gnarlmaw-engagement"))
        .run()
        .reproduced_exactly
    )


def test_diseased_cover_exact_december_sources() -> None:
    from warhammer40k_core.engine.ability_coverage import (
        AbilityCoverageSupportStage,
        ability_clause_coverage_rows_for_ability,
        ability_coverage_row_for_descriptor,
    )
    from warhammer40k_core.engine.native_gathering_cover_rules import (
        approved_allocation_cover_bindings,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_gnarlmaw_2026_11 as legacy,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        mfm_2026_12,
    )

    (old,) = (
        a
        for a in legacy.catalog_package().army_catalog.datasheet_by_id("000001470").abilities
        if a.ability_id == "000001470:diseased-cover"
    )
    for roster in ("monster-mash", "cavalcade-shadow-bloodthirster"):
        catalog, _ = mfm_2026_12.roster_catalog(roster)
        sheet = catalog.datasheet_by_id("000001470")
        (ability,) = (a for a in sheet.abilities if a.ability_id == old.ability_id)
        assert ability.effect_description == old.effect_description
        (binding,) = (
            b
            for b in approved_allocation_cover_bindings()
            if b.catalog_id == catalog.catalog_id and b.datasheet_id == sheet.datasheet_id
        )
        assert binding.convention_id == legacy.DISEASED_COVER_CONVENTION_ID
        assert binding.matches_ability(ability)
        assert not binding.matches_ability(old)
        assert not legacy.is_reviewed_diseased_cover(ability)
        assert not binding.matches_ability(replace(ability, source_id=old.source_id))
        assert not binding.matches_ability(replace(ability, rule_ir_payload=old.rule_ir_payload))
        (clause,) = ability_clause_coverage_rows_for_ability(ability)
        assert binding.convention_id in clause.diagnostics
        for cid in (catalog.catalog_id, legacy.CATALOG_ID):
            row = ability_coverage_row_for_descriptor(
                catalog_id=cid,
                datasheet_id=sheet.datasheet_id,
                datasheet_name=sheet.name,
                ability=ability,
            )
            assert (binding.convention_id in row.diagnostic_reasons) is (cid == catalog.catalog_id)
            assert (row.support_stage is AbilityCoverageSupportStage.IR_COMPILED_UNSUPPORTED) is (
                cid != catalog.catalog_id
            )


@pytest.mark.parametrize("obscured", [False, True])
def test_diseased_cover_changes_only_obscured_attack(obscured: bool) -> None:
    from typing import cast

    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import finish_attacks, shooting_request, weapon_rows
    from tests.support.section10_fixtures import accepted_pools, submit
    from warhammer40k_core.core.ruleset_descriptor import CoverEffect
    from warhammer40k_core.engine.attack_sequence_geometry_targets import cover_for_allocated_model
    from warhammer40k_core.engine.attack_sequence_hazardous import approved_pre_hit_cover_sources
    from warhammer40k_core.engine.weapon_declaration import (
        RangedAttackPool,
        RangedAttackPoolPayload,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_gnarlmaw_2026_11 as gnarlmaw,
    )

    # The admitted footprint and height are owner estimates.
    life, units = formation_scene(
        config=replace(
            slimux_config(attached=False, gnarlmaw=True, opposed_casters=True),
            private_rng_seed="01" * 32,
        ),
        origins={
            "horticulous-slimux": Pose.at(5, 55),
            "beasts-of-nurgle": Pose.at(9, 55),
            "feculent-gnarlmaw": Pose.at(24, 56.75 if obscured else 49),
            "changecaster": Pose.at(18, 55),
            "enemy": Pose.at(30, 55),
            "belakor": Pose.at(39, 49),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    fort = units["feculent-gnarlmaw"]
    source = "40k-app:v1008:chaos-daemons:feculent-gnarlmaw:000001470:diseased-cover"
    assert any(a.source_id == source for a in fort.datasheet_abilities)
    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    shooter = units["changecaster"].unit_instance_id
    target = units["enemy"].unit_instance_id
    (victim,) = units["enemy"].own_model_ids()
    req = shooting_request(session, shooter)
    (row,) = (
        r for r in weapon_rows(req) if r["weapon_profile_id"] == "000001462:arcane-fireball:1"
    )
    assert payload_object(row["weapon_profile"])["keywords"] == ["Psychic"]
    state = life.state
    assert state is not None
    assert not current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=shooter
    )
    result = submit(session, [row], [target], "normal")
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.message
    (pool,) = accepted_pools(session)
    assert pool["target_unit_instance_id"] == target
    actual = RangedAttackPool.from_payload(cast(RangedAttackPoolPayload, pool))
    cover = cover_for_allocated_model(
        state=state,
        ruleset_descriptor=state.ruleset_descriptor_for_runtime_policy(),
        pool=actual,
        allocated_model_id=victim,
    )
    assert cover is not None
    assert cover.has_benefit is obscured
    approved = approved_pre_hit_cover_sources(
        state=state,
        pool=actual,
        runtime_modifier_registry=runtime_content_bundle(life).runtime_modifier_registry,
    )
    if obscured:
        assert cover.source_feature_ids == fort.own_model_ids()
        assert cover.cover_effect is CoverEffect.ATTACKER_BS_MODIFIER
        assert approved == {
            "convention_id": gnarlmaw.DISEASED_COVER_CONVENTION_ID,
            "source_ability_id": source,
            "source_model_ids": list(fort.own_model_ids()),
            "allocation_candidate_model_ids": [victim],
        }
    else:
        assert approved is None
    exact_restore(life)
    for i in range(3):
        if events(life, "attack_sequence_completed"):
            break
        q = begin(session)
        assert q.decision_type == "select_psychic_attack_modifier_ignores", q.decision_type
        choose(session, "keep-all-modifiers", result_id=f"keep-{i}")
    finish_attacks(session)
    hits = [
        payload_object(s["payload"])
        for e in events(life, "attack_sequence_step")
        if (s := payload_object(e.payload))["step"] == "hit"
    ]
    assert len(hits) == 3
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="diseased-cover"))
        .run()
        .reproduced_exactly
    )
    assert [h["target_number"] for h in hits] == [4 if obscured else 3] * 3
    assert all(h["capped_modifier"] == 0 for h in hits)
