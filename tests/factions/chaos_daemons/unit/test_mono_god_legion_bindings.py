"""Exercise source-linked mono-god bindings through the normal lifecycle bundle."""

from dataclasses import replace
from typing import cast

import pytest

from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.faction_batch01 import Scene, anchor, events, locate, request, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import pending
from tests.support.section12_fixtures import checkpoint, declare, finish_activation, select_fight
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.dice import (
    DiceExpression,
    DiceRollResult,
    DiceRollSpec,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.core.ruleset_descriptor import FightPhaseStepKind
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
from warhammer40k_core.engine.command_phase_start_hooks import CommandPhaseStartEffectContext
from warhammer40k_core.engine.command_phase_start_sequencing import resolve_command_start_candidates
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.fall_back_hooks import FallBackEligibilityContext
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.hit_failure_faces import ExactHitFailure
from warhammer40k_core.engine.hit_thresholds import classify_hit_roll, resolve_hit_thresholds
from warhammer40k_core.engine.paid_attack_reroll_windows import register_paid_attack_reroll_policy
from warhammer40k_core.engine.paid_rerolls import (
    PAID_REROLL_TRANSFER_EVENT,
    PaidReroll,
    apply_paid_reroll,
    build_paid_reroll_request,
    validate_pending_paid_reroll,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, GameLifecycleStage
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
from warhammer40k_core.engine.start_battle_hooks import StartBattleRequestContext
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
from warhammer40k_core.geometry.pose import Pose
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
    enhancement_id: str | None = None,
    phase: BattlePhase = BattlePhase.MOVEMENT,
    flickering_fixture: bool = False,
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
    if enhancement_id is not None:
        name, keywords = {
            source.NEVERBLADE_ENHANCEMENT_ID: ("Neverblade", ("TZEENTCH", "MONSTER")),
            source.INESCAPABLE_EYE_ENHANCEMENT_ID: ("Inescapable Eye", ("TZEENTCH",)),
        }[enhancement_id]
        (priced,) = tuple(row for row in points_row.enhancements if row.name == name)
        enhancements = (
            EnhancementDefinition(
                enhancement_id=enhancement_id,
                name=priced.name,
                source_id=priced.source_id,
                points=priced.points,
                target_required_keywords=keywords,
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
        active="opponent" if flickering_fixture else "owner",
        detachment_id_by_faction={"chaos-daemons": rule.detachment_id},
        own_enhancement_assignments=assignments,
    )
    grant_cp(battle.state, player_id="owner", amount=1)
    if flickering_fixture:
        locate(battle, "own:subject", (Pose.at(10, 10),))
        locate(battle, "foe:enemy", (Pose.at(14.4, 10),))
        checkpoint(battle.state, FightPhaseStepKind.FIGHT, engaged_ids=("own:subject", "foe:enemy"))
        battle.state.gain_faction_resource(
            player_id="owner",
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=1,
            source_id="fixture:prior-flux",
        )
    anchor(battle, physical=flickering_fixture)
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
    battle = _scene(
        source.FATEBORNE_NIGHTMARES,
        "Lord of Change",
        enhancement_id=source.NEVERBLADE_ENHANCEMENT_ID,
    )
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


def test_paid_reroll_restores_and_replays_one_transfer_for_selected_dice() -> None:
    battle = _scene(source.FATEBORNE_NIGHTMARES, "Lord of Change", phase=BattlePhase.FIGHT)
    state = battle.state
    decisions = battle.session.lifecycle.decision_controller
    resource = "test-resource"
    for player_id, amount in (("owner", 2), ("opponent", 1)):
        state.gain_faction_resource(
            player_id=player_id, resource_kind=resource, amount=amount, source_id="fixture"
        )
    spec = DiceRollSpec(
        expression=DiceExpression(quantity=3, sides=6),
        reason="Paid reroll choice over three dice",
        roll_type="test.paid-reroll",
        actor_id="owner",
    )
    roll = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log).roll_fixed(
        spec, (1, 2, 3)
    )
    offer = PaidReroll(
        permission=RerollPermission(
            source_id="test:paid-reroll-source",
            timing_window="test:fight-roll-1",
            owning_player_id="owner",
            eligible_roll_type=spec.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.COMPONENT_SELECTION,
            allowed_component_selections=((0,), (2,), (0, 2)),
        ),
        roll_id=roll.original_result.roll_id,
        resource_kind=resource,
    )
    pending = build_paid_reroll_request(state=state, decisions=decisions, offer=offer)
    assert pending is not None
    assert {option.option_id for option in pending.options} == {
        "decline",
        "reroll:0",
        "reroll:2",
        "reroll:0,2",
    }
    decisions.request_decision(pending)
    state_payload = state.to_payload()
    decision_payload = decisions.to_payload()
    accept = DecisionResult.for_request(
        result_id="pay-for-two", request=pending, selected_option_id="reroll:0,2"
    )
    decline = DecisionResult.for_request(
        result_id="decline-paid-reroll", request=pending, selected_option_id="decline"
    )

    wrong_actor = replace(accept, actor_id="opponent")
    ineligible = replace(accept, payload={"selected_indices": [0, 1]})
    for invalid in (wrong_actor, ineligible):
        with pytest.raises(DecisionError):
            validate_pending_paid_reroll(
                state=state, decisions=decisions, offer=offer, result=invalid
            )
        assert decisions.to_payload() == decision_payload
        assert state.to_payload() == state_payload
    with pytest.raises(DecisionError, match="stale or no longer eligible"):
        validate_pending_paid_reroll(
            state=state,
            decisions=decisions,
            offer=replace(offer, permission=replace(offer.permission, source_id="wrong-source")),
            result=accept,
        )

    stale_decisions = DecisionController.from_payload(decision_payload)
    manager = DiceRollManager(state.private_rng_seed, event_log=stale_decisions.event_log)
    prior = manager.request_reroll(roll, permission=offer.permission)
    prior_result = DecisionResult.for_request(
        result_id="already-rerolled", request=prior, selected_option_id="reroll:0"
    )
    manager.resolve_reroll(roll, request=prior, result=prior_result)
    stale_payload = stale_decisions.to_payload()
    with pytest.raises(DecisionError, match="physical roll"):
        validate_pending_paid_reroll(
            state=state, decisions=stale_decisions, offer=offer, result=accept
        )
    assert stale_decisions.to_payload() == stale_payload
    assert state.to_payload() == state_payload

    poor_state = GameState.from_payload(state_payload)
    poor_decisions = DecisionController.from_payload(decision_payload)
    poor_state.spend_faction_resource(
        player_id="owner", resource_kind=resource, amount=1, source_id="fixture:other-spend"
    )
    poor_payload = poor_state.to_payload()
    with pytest.raises(DecisionError, match="no longer has enough"):
        validate_pending_paid_reroll(
            state=poor_state, decisions=poor_decisions, offer=offer, result=accept
        )
    assert poor_state.to_payload() == poor_payload
    assert poor_decisions.to_payload() == decision_payload
    validate_pending_paid_reroll(
        state=poor_state, decisions=poor_decisions, offer=offer, result=decline
    )
    declined = poor_decisions.submit_result(decline)
    assert (
        apply_paid_reroll(state=poor_state, decisions=poor_decisions, offer=offer, record=declined)
        == roll
    )
    assert poor_state.to_payload() == poor_payload
    assert not any(
        event.event_type == PAID_REROLL_TRANSFER_EVENT for event in poor_decisions.event_log.records
    )
    with pytest.raises(DecisionError, match="already resolved"):
        apply_paid_reroll(state=poor_state, decisions=poor_decisions, offer=offer, record=declined)

    validate_pending_paid_reroll(state=state, decisions=decisions, offer=offer, result=accept)
    recorded = decisions.submit_result(accept)
    updated = apply_paid_reroll(state=state, decisions=decisions, offer=offer, record=recorded)
    assert updated.rerolled_indices() == (0, 2)
    assert updated.current_values[1] == 2
    assert state.faction_resource_total(player_id="owner", resource_kind=resource) == 0
    assert state.faction_resource_total(player_id="opponent", resource_kind=resource) == 3
    (transfer,) = (
        event
        for event in decisions.event_log.records
        if event.event_type == PAID_REROLL_TRANSFER_EVENT
    )
    assert isinstance(transfer.payload, dict)
    assert transfer.payload["request_id"] == pending.request_id
    assert transfer.payload["decision_id"] == accept.result_id
    final_state = state.to_payload()
    final_decisions = decisions.to_payload()
    with pytest.raises(DecisionError, match="already resolved"):
        apply_paid_reroll(state=state, decisions=decisions, offer=offer, record=recorded)
    assert state.to_payload() == final_state
    assert decisions.to_payload() == final_decisions

    replay_state = GameState.from_payload(state_payload)
    replay_decisions = DecisionController.from_payload(decision_payload)
    validate_pending_paid_reroll(
        state=replay_state, decisions=replay_decisions, offer=offer, result=accept
    )
    replayed = apply_paid_reroll(
        state=replay_state,
        decisions=replay_decisions,
        offer=offer,
        record=replay_decisions.submit_result(accept),
    )
    assert replayed == updated
    assert replay_state.to_payload() == final_state
    assert replay_decisions.to_payload() == final_decisions


@pytest.mark.parametrize(
    ("with_eye", "opponent_tokens", "expected"),
    [
        (False, 1, 1),
        (True, 1, 2),
        (True, 0, 0),
    ],
)
def test_command_flux_and_inescapable_eye_require_an_opposing_balance(
    with_eye: bool, opponent_tokens: int, expected: int
) -> None:
    battle = _scene(
        source.FATEBORNE_NIGHTMARES,
        "Lord of Change",
        enhancement_id=source.INESCAPABLE_EYE_ENHANCEMENT_ID if with_eye else None,
        phase=BattlePhase.COMMAND,
    )
    state = battle.state
    decisions = battle.session.lifecycle.decision_controller
    registry = runtime_content_bundle(battle.session.lifecycle).command_phase_start_hook_registry
    if opponent_tokens:
        state.gain_faction_resource(
            player_id="opponent",
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=opponent_tokens,
            source_id="fixture:opposing-flux",
        )
    context = CommandPhaseStartEffectContext(
        state=state, decisions=decisions, active_player_id="owner"
    )
    assert resolve_command_start_candidates(context, registry) is None
    assert (
        state.faction_resource_total(player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND)
        == expected
    )
    assert (
        state.faction_resource_total(player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND)
        == opponent_tokens
    )
    transaction_sources = [
        transaction.source_id
        for transaction in state.faction_resource_ledger_for_player("owner").transactions
    ]
    if expected:
        assert transaction_sources[0].startswith(source.FATES_IN_FLUX_SOURCE_ID)
    if expected == 2:
        assert transaction_sources[1].startswith(source.INESCAPABLE_EYE_SOURCE_ID)
    assert resolve_command_start_candidates(context, registry) is None
    assert (
        state.faction_resource_total(player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND)
        == expected
    )


def test_start_battle_grants_three_flux_once_per_scintillating_army() -> None:
    battle = _scene(source.FATEBORNE_NIGHTMARES, "Lord of Change")
    state = battle.state
    state.stage = GameLifecycleStage.SETUP
    state.battle_round = 0
    state.battle_phase_index = None
    state.active_player_id = None
    state.setup_step_index = len(state.setup_sequence) - 1
    decisions = DecisionController()
    config = battle.session.lifecycle.config
    registry = runtime_content_bundle(battle.session.lifecycle).start_battle_hook_registry
    context = StartBattleRequestContext(state=state, decisions=decisions, config=config)
    pending_start = registry.next_request_for(context)
    if pending_start is not None:
        registry.validate_pending_request(context=context, request=pending_start)
        decisions.request_decision(pending_start)
        choices = pending_start.options
        decisions.submit_result(
            DecisionResult.for_request(
                result_id="start-flux-order",
                request=pending_start,
                selected_option_id=choices[0].option_id,
            )
        )
        assert registry.next_request_for(context) is None
    assert registry.next_request_for(context) is None
    for player in state.player_ids:
        ledger = state.faction_resource_ledger_for_player(player)
        assert ledger.total(source.FLUX_RESOURCE_KIND) == 3
        assert len(ledger.transactions) == 1
    restored = StartBattleRequestContext(
        state=GameState.from_payload(state.to_payload()),
        decisions=DecisionController.from_payload(decisions.to_payload()),
        config=config,
    )
    assert registry.next_request_for(restored) is None
    assert restored.state.faction_resource_ledgers == state.faction_resource_ledgers


@pytest.mark.parametrize("pay", [True, False])
def test_flickering_reality_fight_target_window_and_exact_replay(pay: bool) -> None:
    battle = _scene(
        source.flickering_reality_hit_failure(),
        "Lord of Change",
        phase=BattlePhase.FIGHT,
        flickering_fixture=True,
    )
    session = battle.session
    r = select_fight(session, "foe:enemy")
    assert r.decision_type == "submit_melee_declaration"
    offered = request(declare(session), STRATAGEM_DECISION_TYPE)
    (choice,) = (
        option.option_id for option in offered.options if "000009811004" in option.option_id
    )
    reroll = request(
        session.submit_option(
            request_id=offered.request_id, option_id=choice, result_id="flickering-use"
        )
    )
    assert reroll.request_id.startswith("paid-hit-failure:")
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    pending_request = pending(restored)
    restored.submit_option(
        request_id=pending_request.request_id,
        option_id="reroll:0" if pay else "decline",
        result_id="flickering-final-face",
    )
    finish_activation(restored)
    state = restored.lifecycle.state
    assert state is not None
    assert state.faction_resource_total(
        player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND
    ) == (0 if pay else 1)
    assert state.faction_resource_total(
        player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND
    ) == int(pay)
    assert state.command_point_total("owner") == 0
    assert len(events(restored, PAID_REROLL_TRANSFER_EVENT)) == int(pay)
    assert isinstance(pending_request.payload, dict)
    roll_id = pending_request.payload["roll_id"]
    assert isinstance(roll_id, str)
    face = latest_roll_state(
        decisions=restored.lifecycle.decision_controller, roll_id=roll_id
    ).current_total
    hits = [
        row["payload"] for row in events(restored, "attack_sequence_step") if row["step"] == "hit"
    ]
    matching_hits = [
        row for row in hits if isinstance(row, dict) and row.get("unmodified_roll") == face
    ]
    assert hits
    for hit in hits:
        assert isinstance(hit, dict)
        failures = hit["failure_faces"]
        assert isinstance(failures, list)
        assert any(isinstance(failure, dict) and failure["face"] == face for failure in failures)
    if pay:
        assert matching_hits, (face, hits)
    for hit in matching_hits:
        assert isinstance(hit, dict)
        assert hit["successful"] is False
        assert hit["critical"] is False
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="flickering-reality")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


def test_fates_in_flux_opponent_can_pay_for_a_live_hit_reroll() -> None:
    battle = _scene(
        source.flickering_reality_hit_failure(),
        "Lord of Change",
        phase=BattlePhase.FIGHT,
        flickering_fixture=True,
    )
    register_paid_attack_reroll_policy(
        state=battle.state,
        owner_player_id="owner",
        source_rule_id=source.FATES_IN_FLUX_SOURCE_ID,
        resource_kind=source.FLUX_RESOURCE_KIND,
        owner_attack_rolls=source.FLUX_OWNER_ATTACK_ROLLS,
        opponent_attack_rolls=source.FLUX_OPPONENT_ATTACK_ROLLS,
        owner_keyword="TZEENTCH",
        owner_faction_keyword=source.LEGIONES_DAEMONICA,
    )
    battle.state.gain_faction_resource(
        player_id="opponent",
        resource_kind=source.FLUX_RESOURCE_KIND,
        amount=1,
        source_id="fixture:prior-flux",
    )
    session = battle.session
    select_fight(session, "foe:enemy")
    reaction = request(declare(session), STRATAGEM_DECISION_TYPE)
    offer = request(
        session.submit_option(
            request_id=reaction.request_id,
            option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id="decline-target-reaction",
        )
    )
    assert offer.request_id.startswith("paid-attack-reroll:"), offer
    assert offer.actor_id == "opponent"
    assert isinstance(offer.payload, dict)
    assert offer.payload["roll_type"] == "attack_sequence.hit"
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    restored.submit_option(
        request_id=offer.request_id, option_id="reroll:0", result_id="paid-attack-hit"
    )
    state = restored.lifecycle.state
    assert state is not None
    assert (
        state.faction_resource_total(player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND)
        == 2
    )
    assert (
        state.faction_resource_total(player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND)
        == 0
    )
    assert len(events(restored, PAID_REROLL_TRANSFER_EVENT)) == 1
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="paid-attack-hit")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()
