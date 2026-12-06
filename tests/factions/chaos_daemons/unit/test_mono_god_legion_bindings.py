"""Exercise source-linked mono-god bindings through the normal lifecycle bundle."""

from dataclasses import replace
from typing import cast

import pytest

from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.faction_batch01 import Scene, anchor, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.dice import DiceRollResult
from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
)
from warhammer40k_core.engine.army_mustering import EnhancementAssignment
from warhammer40k_core.engine.attack_sequence_dice_rerolls import (
    _roll_hit_step,
)
from warhammer40k_core.engine.attack_sequence_model import (
    AttackSequenceHooks,
    HitRoll,
    attack_sequence_hit_roll_spec,
)
from warhammer40k_core.engine.attack_sequence_state import AttackSequence
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.fall_back_hooks import FallBackEligibilityContext
from warhammer40k_core.engine.hit_failure_faces import ExactHitFailure
from warhammer40k_core.engine.hit_thresholds import classify_hit_roll, resolve_hit_thresholds
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionStatus,
    execute_rule_ir,
)
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollMinimumUnmodifiedSuccessContext,
    HitRollModifierContext,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    STRATAGEM_DECISION_TYPE,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.stratagems_requests import request_phase_preselection_stratagem
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_rule_effects import (
    movement_transit_through_terrain_features_allowed,
)
from warhammer40k_core.engine.weapon_declaration import RangedAttackPool
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11 as native,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)

_CASES = (
    (source.PHANTASMAL_LONGING, "Seekers"),
    (source.ROT_AND_RENEWAL, "Plaguebearers"),
    (source.FATEBORNE_NIGHTMARES, "Lord of Change"),
)


def _scene(
    rule: source.TimedStratagemRule,
    sheet_name: str,
    *,
    with_neverblade: bool = False,
    phase: BattlePhase = BattlePhase.MOVEMENT,
) -> Scene:
    package = native.catalog_package()
    catalog = package.army_catalog
    datasheets = {row.name: row.datasheet_id for row in catalog.datasheets}
    points_row = next(
        row
        for row in mfm_2026_10.faction_record("chaos-daemons").detachments
        if row.detachment_id == rule.detachment_id
    )
    enhancements: tuple[EnhancementDefinition, ...] = ()
    if with_neverblade:
        (priced,) = tuple(row for row in points_row.enhancements if row.name == "Neverblade")
        enhancements = (
            EnhancementDefinition(
                enhancement_id=source.NEVERBLADE_ENHANCEMENT_ID,
                name=priced.name,
                source_id=priced.source_id,
                points=priced.points,
                target_required_keywords=("TZEENTCH", "MONSTER"),
                target_required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
        )
    detachment = DetachmentDefinition(
        detachment_id=points_row.detachment_id,
        canonical_detachment_id=points_row.detachment_id,
        name=points_row.name,
        faction_id="chaos-daemons",
        detachment_point_cost=points_row.detachment_point_cost,
        unit_datasheet_ids=tuple(sorted(datasheets.values())),
        # This component checkpoint uses the common shooting fixture map.
        force_disposition_ids=("purge-the-foe", "take-and-hold"),
        source_ids=(points_row.source_id,),
        enhancement_ids=tuple(row.enhancement_id for row in enhancements),
    )
    definitions = Section02Definitions(
        replace(
            package,
            army_catalog=replace(catalog, detachments=(detachment,), enhancements=enhancements),
        ),
        0.0,
    )
    subject = selection(definitions, datasheets[sheet_name], "subject")
    assignments = tuple(
        EnhancementAssignment(
            model_profile_id=subject.model_profile_selections[0].model_profile_id,
            model_index=1,
            enhancement_id=row.enhancement_id,
            target_unit_selection_id=subject.unit_selection_id,
            source_id=row.source_id,
        )
        for row in enhancements
    )
    battle = scene(
        definitions,
        (
            subject,
            selection(definitions, datasheets["Bloodcrushers"], "wrong-keyword"),
        ),
        (selection(definitions, datasheets[sheet_name], "enemy"),),
        phase=phase,
        detachment_id_by_faction={"chaos-daemons": rule.detachment_id},
        own_enhancement_assignments=assignments,
    )
    grant_cp(battle.state, player_id="owner", amount=1)
    anchor(battle, physical=False)
    return battle


@pytest.mark.parametrize(("rule", "sheet_name"), _CASES)
@pytest.mark.parametrize("accept", [True, False])
def test_mono_god_terrain_transit_accept_decline_and_restore(
    rule: source.TimedStratagemRule, sheet_name: str, accept: bool
) -> None:
    battle = _scene(rule, sheet_name)
    lifecycle = battle.session.lifecycle
    bundle = runtime_content_bundle(lifecycle)
    index = bundle.stratagem_indexes_by_player_id["owner"]
    records = tuple(
        row for row in index.all_records() if row.definition.stratagem_id == rule.stratagem_id
    )
    assert {row.definition.timing.phase for row in records} == {
        BattlePhase.MOVEMENT,
        BattlePhase.CHARGE,
    }
    for row in records:
        payload = row.definition.effect_payload
        assert isinstance(payload, dict)
        rule_ir = RuleIR.from_payload(cast(RuleIRPayload, payload["rule_ir"]))
        assert rule_ir.source_id == row.definition.source_id
        assert rule_ir.source_id.startswith(
            f"{source.OFFICIAL_PACK_SOURCE_ID}:p{rule.source_page}:"
        )

    offer = request_phase_preselection_stratagem(
        state=battle.state,
        decisions=lifecycle.decision_controller,
        stratagem_index=index,
        cost_modifiers=bundle.stratagem_cost_modifier_registry,
        context=StratagemEligibilityContext.from_state(
            state=battle.state,
            player_id="owner",
            trigger_kind=TimingTriggerKind.DURING_PHASE,
            timing_window_id="mono-god-test:movement:preselection",
        ),
    )
    assert offer is not None
    assert offer.decision_request is not None
    assert offer.decision_request.decision_type == STRATAGEM_DECISION_TYPE
    initial = battle.session.advance_until_decision_or_terminal()
    assert initial.decision_request == offer.decision_request
    checkpoint = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    viewer = ViewerContext.for_player("owner")
    pending = restored.view_for_context(viewer=viewer)["pending_decision"]
    assert pending is not None
    (option_id,) = (
        option["option_id"]
        for option in pending["options"]
        if rule.stratagem_id in option["option_id"]
    )
    assert "own:subject" in option_id
    with pytest.raises(DecisionError, match="option"):
        restored.submit_viewer_option(
            viewer=viewer,
            request_id=pending["request_id"],
            option_id=option_id.replace("own:subject", "own:wrong-keyword"),
            result_id="mono-god-test:wrong-keyword",
        )
    assert restored.to_persistence_payload() == checkpoint
    restored.submit_viewer_option(
        viewer=viewer,
        request_id=pending["request_id"],
        option_id=option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="mono-god-test:choice",
    )
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="mono-god-transit")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()
    state = restored.lifecycle.state
    assert state is not None
    effects = state.persisting_effects_for_unit("own:subject")
    assert (
        movement_transit_through_terrain_features_allowed(
            effects,
            owner_player_id="owner",
            movement_mode="normal",
            unit_keywords=(),
            nonlevel=True,
        )
        is accept
    )


def test_beguiling_aura_only_grants_charge_to_eligible_slaanesh_units() -> None:
    battle = _scene(source.PHANTASMAL_LONGING, "Seekers")
    registry = runtime_content_bundle(battle.session.lifecycle).fall_back_hook_registry
    for unit_id, expected in (("own:subject", True), ("own:wrong-keyword", False)):
        grants = registry.grants_for(
            FallBackEligibilityContext(
                state=battle.state,
                player_id="owner",
                battle_round=1,
                unit_instance_id=unit_id,
                movement_request_id="mono-god-test:fallback",
                movement_result_id="mono-god-test:fallback:result",
            )
        )
        beguiling = tuple(
            grant for grant in grants if grant.source_id == source.BEGUILING_AURA_SOURCE_ID
        )
        assert bool(beguiling) is expected
        if expected:
            (grant,) = beguiling
            payload: JsonValue = grant.replay_payload
            assert grant.can_declare_charge
            assert not grant.can_shoot
            assert payload == {"battle_round": 1}


def test_exact_face_failure_reads_the_final_reroll_and_uses_target_lineage() -> None:
    source_rule = source.flickering_reality_hit_failure(6)
    battle = _scene(source_rule, "Lord of Change", phase=BattlePhase.FIGHT)
    state = battle.state
    model = battle.units["foe:enemy"].own_models[0]
    profile = next(
        profile
        for wargear in battle.session.lifecycle.config.army_catalog.wargear
        if wargear.wargear_id in model.wargear_ids
        for profile in wargear.weapon_profiles
    )
    phase = state.current_battle_phase
    assert phase is not None
    rule = source_rule.rule_ir("Select one friendly unit that the attacker targeted.")
    execution = execute_rule_ir(
        rule_ir=rule,
        context=RuleExecutionContext(
            game_id=state.game_id,
            player_id="owner",
            battle_round=state.battle_round,
            phase=phase,
            active_player_id=state.active_player_id,
            target_unit_instance_ids=("own:subject",),
            state=state,
            event_log=battle.session.lifecycle.decision_controller.event_log,
        ),
    )
    assert execution.status is RuleExecutionStatus.APPLIED
    attack = HitRollMinimumUnmodifiedSuccessContext(
        state=state,
        source_phase=phase,
        attacking_unit_instance_id="foe:enemy",
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id="own:subject",
        weapon_profile=profile,
        targeting_rule_ids=(),
        current_minimum_unmodified_success=2,
    )
    thresholds = resolve_hit_thresholds(attack)
    assert thresholds.failure_faces == (
        ExactHitFailure(6, f"{rule.source_id}:{rule.clauses[1].clause_id}:set_contextual_status"),
    )
    assert not resolve_hit_thresholds(
        replace(attack, target_unit_instance_id="own:wrong-keyword")
    ).failure_faces
    profile = grant_weapon_ability(
        profile,
        keyword=WeaponKeyword.SUSTAINED_HITS,
        ability=AbilityDescriptor.sustained_hits("D3"),
        source_id="test:sustained-hits",
        source_instance_id="test:sustained-hits",
    )
    target_model = battle.units["own:subject"].own_models[0]
    pool = RangedAttackPool(
        weapon_instance_id="foe:enemy:weapon",
        attacker_model_instance_id=model.model_instance_id,
        wargear_id=model.wargear_ids[0],
        weapon_profile_id=profile.profile_id,
        weapon_profile=profile,
        target_unit_instance_id="own:subject",
        shooting_type=ShootingType.NORMAL,
        attacks=1,
        target_visible_model_ids=(target_model.model_instance_id,),
        target_in_range_model_ids=(target_model.model_instance_id,),
    )
    sequence = AttackSequence.start(
        sequence_id="test:exact-hit-failure",
        attacker_player_id="opponent",
        attacking_unit_instance_id="foe:enemy",
        attack_pools=(pool,),
        source_phase=phase,
    )
    spec = attack_sequence_hit_roll_spec(
        weapon_profile_id=profile.profile_id,
        attack_context_id=sequence.attack_context_id(),
        attacker_player_id="opponent",
    )
    decisions = battle.session.lifecycle.decision_controller
    manager = DiceRollManager(
        state.private_rng_seed,
        event_log=decisions.event_log,
        injected_results=(
            DiceRollResult.from_values(
                roll_id="original", spec=spec, values=(2,), source="injected"
            ),
            DiceRollResult.from_values(
                roll_id="reroll",
                spec=replace(
                    spec,
                    reason=f"Reroll selected dice for {spec.reason}",
                    roll_type=f"{spec.roll_type}.reroll",
                ),
                values=(6,),
                source="injected",
            ),
        ),
    )
    original = manager.roll(spec)
    request = manager.build_reroll_request(
        original, request_id="reroll-available", allowed_selections=((0,),)
    )
    (use,) = tuple(
        option for option in request.options if option.payload == {"selected_indices": [0]}
    )
    roll = manager.resolve_reroll(
        original,
        request=request,
        result=DecisionResult.for_request(
            request=request, result_id="reroll-selected", selected_option_id=use.option_id
        ),
    )
    registry = runtime_content_bundle(battle.session.lifecycle).runtime_modifier_registry
    hit, status = _roll_hit_step(
        state=state,
        decisions=decisions,
        manager=manager,
        attack_sequence=sequence,
        hooks=AttackSequenceHooks.empty(),
        stratagem_index=None,
        runtime_modifier_registry=registry,
    )
    assert status is None
    assert hit is not None
    assert hit.roll_state == roll
    assert hit.unmodified_roll == 6
    assert not hit.successful
    assert not hit.critical
    assert hit.generated_hits == 1
    assert not any(event.event_type == "d3_roll_resolved" for event in decisions.event_log.records)
    assert not any(
        event.event_type == "attack_sequence_step"
        and isinstance(event.payload, dict)
        and event.payload.get("step") == "critical_hit"
        for event in decisions.event_log.records
    )
    assert classify_hit_roll(
        unmodified_roll=5,
        final_roll=6,
        target_number=2,
        thresholds=thresholds,
        unmodified_success_threshold_active=False,
    ) == (True, False)
    assert HitRoll.from_payload(hit.to_payload()) == hit
    with pytest.raises(GameLifecycleError, match="success flag"):
        replace(hit, successful=True, critical=True)


def test_neverblade_modifies_only_the_mustered_bearers_melee_attacks() -> None:
    battle = _scene(source.FATEBORNE_NIGHTMARES, "Lord of Change", with_neverblade=True)
    lifecycle = battle.session.lifecycle
    registry = runtime_content_bundle(lifecycle).runtime_modifier_registry
    model = battle.units["own:subject"].own_models[0]
    enemy = battle.units["foe:enemy"].own_models[0]
    profiles = tuple(
        profile
        for item in lifecycle.config.army_catalog.wargear
        if item.wargear_id in model.wargear_ids
        for profile in item.weapon_profiles
    )
    melee = next(
        profile for profile in profiles if profile.range_profile.kind is RangeProfileKind.MELEE
    )
    ranged = next(
        profile for profile in profiles if profile.range_profile.kind is RangeProfileKind.DISTANCE
    )
    attack = WeaponProfileModifierContext(
        state=battle.state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id="own:subject",
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id="foe:enemy",
        weapon_profile=melee,
    )
    modified = registry.modified_weapon_profile(attack)
    assert source.NEVERBLADE_SOURCE_ID in modified.source_ids
    original_attacks = melee.attack_profile.fixed_attacks
    assert original_attacks is not None
    assert modified.attack_profile.fixed_attacks == original_attacks + 1
    assert modified.strength.final == melee.strength.final + 2
    assert modified.armor_penetration.final == melee.armor_penetration.final - 1
    assert registry.modified_weapon_profile(replace(attack, weapon_profile=modified)) == modified
    hit = HitRollModifierContext(
        state=battle.state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id=attack.attacking_unit_instance_id,
        attacker_model_instance_id=attack.attacker_model_instance_id,
        target_unit_instance_id=attack.target_unit_instance_id,
        weapon_profile=melee,
    )
    (modifier,) = tuple(
        row
        for row in registry.hit_roll_modifiers(hit)
        if row.source_id == source.NEVERBLADE_SOURCE_ID
    )
    assert modifier.operand == 1
    assert (
        source.NEVERBLADE_SOURCE_ID
        not in registry.modified_weapon_profile(replace(attack, weapon_profile=ranged)).source_ids
    )
    assert (
        source.NEVERBLADE_SOURCE_ID
        not in registry.modified_weapon_profile(
            replace(
                attack,
                attacking_unit_instance_id="foe:enemy",
                attacker_model_instance_id=enemy.model_instance_id,
                target_unit_instance_id="own:subject",
            )
        ).source_ids
    )
