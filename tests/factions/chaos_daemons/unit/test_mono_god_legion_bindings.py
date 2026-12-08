"""Exercise source-linked mono-god bindings through the normal lifecycle bundle."""

from copy import deepcopy
from dataclasses import replace
from typing import cast

import pytest

from tests.battle_shock_historical_helpers import historical_battle_shock_context_for_unit
from tests.d07_upper_floor_helpers import upper_floor_config
from tests.order135_counteroffensive_helpers import proposal_from_native_request
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.faction_batch01 import (
    Scene,
    anchor,
    events,
    locate,
    request,
    scene,
    selection,
    submit_translation,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import (
    finish_attacks,
    pending,
    shooting_payload,
    shooting_request,
    weapon_rows,
)
from tests.support.section11_fixtures import propose as propose_charge
from tests.support.section11_fixtures import roll as charge_roll
from tests.support.section11_fixtures import targets as charge_targets
from tests.support.section11_fixtures import witness as charge_witness
from tests.support.section12_fixtures import (
    begin as begin_fight,
)
from tests.support.section12_fixtures import (
    checkpoint,
    declare,
    finish_activation,
    finite_default,
    melee_payload,
    select_fight,
    submit_move,
)
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.dice import (
    DiceExpression,
    DiceRollResult,
    DiceRollSpec,
    DiceRollState,
    DiceRollStatePayload,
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
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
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
from warhammer40k_core.engine.battle_shock import (
    BattleShockResult,
    BattleShockResultPayload,
    BattleShockTestReason,
)
from warhammer40k_core.engine.battle_shock_batch import batch_for_resolved_test
from warhammer40k_core.engine.battle_shock_rule_choices import (
    CHOICE_HOOK_ID_FIELD,
    SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.battlefield_state import UnitPlacement
from warhammer40k_core.engine.catalog_modifier_ignore import (
    ModifierIgnoreKind,
    modifier_ignore_permissions_for_subject,
)
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.army_rule import (
    ShadowRegion,
    shadow_regions_for_player,
    unit_within_shadow_of_chaos,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.plague_legion.rule import (  # noqa: E501
    melancholic_miasma_reaches,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.scintillating_legion import (  # noqa: E501
    impossible_eclipse,
)
from warhammer40k_core.engine.fall_back_hooks import FallBackEligibilityContext
from warhammer40k_core.engine.feel_no_pain_conditions import feel_no_pain_source_applies_to_attack
from warhammer40k_core.engine.fights_first import FightsFirstRegistry, fights_first_suppressed
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.hit_failure_faces import ExactHitFailure
from warhammer40k_core.engine.hit_thresholds import classify_hit_roll, resolve_hit_thresholds
from warhammer40k_core.engine.list_validation import MusteringOptionSelection, UnitMusterSelection
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.movement_budget_modifiers import (
    MovementBudgetModifierContext,
    model_movement_characteristic,
)
from warhammer40k_core.engine.paid_attack_reroll_windows import register_paid_attack_reroll_policy
from warhammer40k_core.engine.paid_rerolls import (
    PAID_REROLL_TRANSFER_EVENT,
    PaidReroll,
    apply_paid_reroll,
    build_paid_reroll_request,
    validate_pending_paid_reroll,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.ranged_rule_effects import detection_range_bonus_inches_for_effects
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionStatus,
    execute_rule_ir,
)
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionContext,
    HitRollMinimumUnmodifiedSuccessContext,
    HitRollModifierContext,
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.engine.start_battle_hooks import StartBattleRequestContext
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    STRATAGEM_DECISION_TYPE,
    StratagemEligibilityContext,
    stratagem_decline_payload,
)
from warhammer40k_core.engine.stratagems_requests import request_phase_preselection_stratagem
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_rule_effects import (
    movement_transit_through_terrain_features_allowed,
)
from warhammer40k_core.engine.weapon_declaration import RangedAttackPool
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import TerrainFeatureDefinition
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_rosters_2026_09 as roster_catalog,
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
    fight_actor: str = "opponent",
    rng_seed_label: str | None = None,
    miasma_distance_fixture: float | None = None,
    woes_fixture: bool = False,
    shooting_enemy_x: float = 22.0,
    starting_cp: int = 1,
    starting_flux: tuple[int, int] = (0, 0),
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
            source.INFERNAL_PUPPETEER_ENHANCEMENT_ID: (
                "Infernal Puppeteer",
                ("TZEENTCH", "MONSTER"),
            ),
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
        (
            selection(
                definitions,
                datasheets["Bloodthirster" if miasma_distance_fixture is not None else sheet_name],
                "enemy",
            ),
            *(
                (
                    selection(definitions, datasheets["Bloodthirster"], "other"),
                    selection(definitions, datasheets["Bloodthirster"], "far"),
                )
                if woes_fixture
                else ()
            ),
        ),
        phase=phase,
        active=fight_actor
        if flickering_fixture or miasma_distance_fixture is not None
        else "owner",
        rng_seed_label=rng_seed_label,
        detachment_id_by_faction={"chaos-daemons": rule.detachment_id},
        own_enhancement_assignments=assignments,
    )
    if starting_cp:
        grant_cp(battle.state, player_id="owner", amount=starting_cp)
    for player_id, balance in zip(("owner", "opponent"), starting_flux, strict=True):
        if balance:
            battle.state.gain_faction_resource(
                player_id=player_id,
                resource_kind=source.FLUX_RESOURCE_KIND,
                amount=balance,
                source_id=f"fixture:{player_id}:starting-flux",
            )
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
    if phase is BattlePhase.SHOOTING:
        locate(battle, "own:subject", (Pose.at(14, 18),))
        locate(battle, "foe:enemy", (Pose.at(shooting_enemy_x, 18),))
    if miasma_distance_fixture is not None:
        locate(battle, "own:subject", (Pose.at(15, 20),))
        locate(battle, "foe:enemy", (Pose.at(miasma_distance_fixture, 20),))
    if woes_fixture:
        locate(battle, "foe:other", (Pose.at(22, 25),))
        locate(battle, "foe:far", (Pose.at(44, 30),))
    anchor(
        battle,
        physical=(
            flickering_fixture
            or phase is BattlePhase.SHOOTING
            or miasma_distance_fixture is not None
            or any(starting_flux)
        ),
    )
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


@pytest.mark.parametrize("bounded", [False, True])
def test_paid_reroll_restores_and_replays_one_transfer_for_selected_dice(
    bounded: bool,
) -> None:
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
            allowed_component_selections=((0,), (2,)) if bounded else ((0,), (2,), (0, 2)),
        ),
        roll_id=roll.original_result.roll_id,
        resource_kind=resource,
        select_components_independently=bounded,
    )
    pending = build_paid_reroll_request(state=state, decisions=decisions, offer=offer)
    assert pending is not None
    if bounded:
        assert pending.is_parameterized_submission_request()
        assert isinstance(pending.payload, dict)
        assert pending.payload["max_selected_indices"] == 2
    else:
        assert {option.option_id for option in pending.options} == {
            "decline",
            "reroll:0",
            "reroll:2",
            "reroll:0,2",
        }
    decisions.request_decision(pending)
    state_payload = state.to_payload()
    decision_payload = decisions.to_payload()
    if bounded:
        accept = DecisionResult(
            result_id="pay-for-two",
            request_id=pending.request_id,
            decision_type=pending.decision_type,
            actor_id=pending.actor_id,
            selected_option_id=pending.options[0].option_id,
            payload={"submission_kind": "dice_reroll_components", "selected_indices": [0, 2]},
        )
        decline = replace(
            accept,
            result_id="decline-paid-reroll",
            payload={"submission_kind": "dice_reroll_components", "selected_indices": []},
        )
    else:
        accept = DecisionResult.for_request(
            result_id="pay-for-two", request=pending, selected_option_id="reroll:0,2"
        )
        decline = DecisionResult.for_request(
            result_id="decline-paid-reroll", request=pending, selected_option_id="decline"
        )

    wrong_actor = replace(accept, actor_id="opponent")
    assert isinstance(accept.payload, dict)
    ineligible = replace(accept, payload={**accept.payload, "selected_indices": [0, 1]})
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
    ("with_eye", "opponent_tokens", "pay_for_eclipse", "expected_gain"),
    [
        (False, 1, False, 1),
        (True, 1, False, 2),
        (True, 0, False, 0),
        (True, 0, True, 2),
    ],
)
def test_command_flux_and_inescapable_eye_require_an_opposing_balance(
    with_eye: bool, opponent_tokens: int, pay_for_eclipse: bool, expected_gain: int
) -> None:
    battle = _scene(
        source.FATEBORNE_NIGHTMARES,
        "Lord of Change",
        enhancement_id=source.INESCAPABLE_EYE_ENHANCEMENT_ID if with_eye else None,
        phase=BattlePhase.COMMAND,
        starting_flux=(3, opponent_tokens),
    )
    session = LocalGameSession.from_persistence_payload(battle.session.to_persistence_payload())
    paid = False
    for _ in range(8):
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.current_battle_phase is BattlePhase.MOVEMENT:
            break
        offered = request(status)
        if offered.decision_type != STRATAGEM_DECISION_TYPE:
            finite_default(session)
            continue
        paid_options = [
            option.option_id
            for option in offered.options
            if source.IMPOSSIBLE_ECLIPSE_STRATAGEM_ID in option.option_id
            and option.option_id.endswith(":both")
        ]
        chosen = DECLINE_STRATAGEM_WINDOW_OPTION_ID
        if pay_for_eclipse and not paid and offered.actor_id == "owner" and paid_options:
            assert not events(session, "faction_resource_gained")
            (chosen,) = paid_options
            paid = True
        session.submit_option(
            request_id=offered.request_id,
            option_id=chosen,
            result_id=f"{offered.request_id}:command-flux",
        )
    else:
        raise AssertionError("Native Command phase never reached Movement.")

    assert paid is pay_for_eclipse
    assert (
        state.faction_resource_total(player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND)
        == 3 - int(paid) + expected_gain
    )
    assert state.faction_resource_total(
        player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND
    ) == opponent_tokens + int(paid)
    gains = events(session, "faction_resource_gained")
    expected_sources = (source.FATES_IN_FLUX_SOURCE_ID, source.INESCAPABLE_EYE_SOURCE_ID)
    assert [row["source_rule_id"] for row in gains] == list(expected_sources[:expected_gain])
    ledger = session.lifecycle.decision_controller.event_log.records
    ordinary_end = next(
        i for i, event in enumerate(ledger) if event.event_type == "battle_shock_step_completed"
    )
    assert all(
        i > ordinary_end
        for i, event in enumerate(ledger)
        if event.event_type == "faction_resource_gained"
    )
    if paid:
        restored = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
        assert restored.to_persistence_payload() == session.to_persistence_payload()
        replay = ReplayRunner.from_payload(
            session.replay_artifact(artifact_id="command-flux")
        ).run()
        assert replay.reproduced_exactly, replay.to_payload()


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


def _decline_fight_preselection_stratagems(session: LocalGameSession) -> None:
    status = session.advance_until_decision_or_terminal()
    request(status, STRATAGEM_DECISION_TYPE)
    for _ in range(2):
        offered = request(status)
        if offered.decision_type == "select_fight_activation":
            break
        assert offered.decision_type == STRATAGEM_DECISION_TYPE, offered
        assert isinstance(status.payload, dict)
        assert status.payload.get("phase_body_status") == "active_fight_phase_stratagem_pending"
        status = session.submit_option(
            request_id=offered.request_id,
            option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id=f"{offered.request_id}:decline-fight-preselection",
        )
    request(status, "select_fight_activation")


@pytest.mark.parametrize("pay", [True, False])
def test_flickering_reality_fight_target_window_and_exact_replay(pay: bool) -> None:
    battle = _scene(
        source.flickering_reality_hit_failure(),
        "Lord of Change",
        phase=BattlePhase.FIGHT,
        flickering_fixture=True,
        rng_seed_label="flickering-after-phase-preselection" if pay else None,
    )
    session = battle.session
    _decline_fight_preselection_stratagems(session)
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


@pytest.mark.parametrize("pay_with_flux", [True, False], ids=["flux", "command-reroll"])
def test_fates_in_flux_and_command_reroll_share_one_live_hit_roll(pay_with_flux: bool) -> None:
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
    grant_cp(battle.state, player_id="opponent", amount=1)
    session = battle.session
    _decline_fight_preselection_stratagems(session)
    epic_challenge = select_fight(session, "foe:enemy")
    assert proposal_from_native_request(epic_challenge).stratagem_id == "epic-challenge"
    request(
        session.submit_parameterized_payload(
            request_id=epic_challenge.request_id,
            payload=stratagem_decline_payload(),
            result_id="decline-epic-challenge",
        ),
        "submit_melee_declaration",
    )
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
    roll_id = offer.payload["roll_id"]
    assert isinstance(roll_id, str)
    outcome = restored.submit_option(
        request_id=offer.request_id,
        option_id="reroll:0" if pay_with_flux else "decline",
        result_id="paid-attack-hit",
    )
    if not pay_with_flux:
        ordinary = request(outcome, STRATAGEM_DECISION_TYPE)
        assert ordinary.actor_id == "opponent"
        (reroll_option,) = tuple(
            option for option in ordinary.options if "command-reroll" in option.option_id
        )
        command_checkpoint = restored.to_persistence_payload()
        restored = LocalGameSession.from_persistence_payload(command_checkpoint)
        assert restored.to_persistence_payload() == command_checkpoint
        outcome = restored.submit_option(
            request_id=ordinary.request_id,
            option_id=reroll_option.option_id,
            result_id="ordinary-command-hit",
        )
        (resolved,) = events(restored, "command_reroll_resolved")
        assert resolved["updated_roll_state"] == validate_json_value(
            latest_roll_state(
                decisions=restored.lifecycle.decision_controller, roll_id=roll_id
            ).to_payload()
        )
    assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome.payload
    state = restored.lifecycle.state
    assert state is not None
    assert state.command_point_total("opponent") == int(pay_with_flux)
    assert state.faction_resource_total(
        player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND
    ) == 1 + int(pay_with_flux)
    assert state.faction_resource_total(
        player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND
    ) == int(not pay_with_flux)
    assert len(events(restored, PAID_REROLL_TRANSFER_EVENT)) == int(pay_with_flux)
    final = latest_roll_state(decisions=restored.lifecycle.decision_controller, roll_id=roll_id)
    assert len(final.rerolls) == 1
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="paid-attack-hit")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(("balance", "pay"), [(0, False), (1, False), (1, True)])
def test_fates_in_flux_live_advance(balance: int, pay: bool) -> None:
    battle = _scene(source.FATEBORNE_NIGHTMARES, "Lord of Change")
    battle.state.spend_command_points(player_id="owner", amount=1, source_id="fixture:cp-spent")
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
    if balance:
        battle.state.gain_faction_resource(
            player_id="owner",
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=balance,
            source_id="fixture:prior-flux",
        )
    session = battle.session
    choose_unit = request(session.advance_until_decision_or_terminal(), "select_movement_unit")
    choose_action = request(
        session.submit_option(
            request_id=choose_unit.request_id,
            option_id="own:subject",
            result_id="flux-advance-unit",
        ),
        "select_movement_action",
    )
    advance_option = next(
        row
        for row in choose_action.options
        if isinstance(row.payload, dict) and row.payload.get("movement_phase_action") == "advance"
    )
    offered = request(
        session.submit_option(
            request_id=choose_action.request_id,
            option_id=advance_option.option_id,
            result_id="flux-advance-action",
        )
    )
    if balance:
        assert offered.request_id.startswith("paid-advance-reroll:")
        saved = session.to_persistence_payload()
        if pay:
            depleted = LocalGameSession.from_persistence_payload(saved)
            depleted_state = depleted.lifecycle.state
            assert depleted_state is not None
            depleted_state.spend_faction_resource(
                player_id="owner",
                resource_kind=source.FLUX_RESOURCE_KIND,
                amount=1,
                source_id="fixture:balance-changed",
            )
            before = depleted.to_persistence_payload()
            denied = depleted.submit_option(
                request_id=offered.request_id,
                option_id="reroll:0",
                result_id="too-expensive",
            )
            assert denied.status_kind.value == "invalid"
            assert depleted.to_persistence_payload() == before
        session = LocalGameSession.from_persistence_payload(saved)
        assert session.to_persistence_payload() == saved
        offered = request(
            session.submit_option(
                request_id=offered.request_id,
                option_id="reroll:0" if pay else "decline",
                result_id="flux-advance-reroll",
            )
        )
    assert offered.decision_type == "submit_movement_proposal"
    state = session.lifecycle.state
    assert state is not None
    assert state.faction_resource_total(
        player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND
    ) == balance - int(pay)
    assert state.faction_resource_total(
        player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND
    ) == int(pay)
    assert len(events(session, "advance_roll_resolved")) == 1
    assert len(events(session, PAID_REROLL_TRANSFER_EVENT)) == int(pay)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="flux-advance")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("roll_class", "pay"),
    [
        ("wound", True),
        ("save", False),
        ("damage", True),
    ],
)
def test_fates_in_flux_live_wound_save_and_damage(roll_class: str, pay: bool) -> None:
    attacker = "owner" if roll_class == "damage" else "opponent"
    payer = "opponent" if roll_class == "wound" else "owner"
    recipient = "owner" if payer == "opponent" else "opponent"
    battle = _scene(
        source.flickering_reality_hit_failure(),
        "Kairos Fateweaver",
        phase=BattlePhase.FIGHT,
        flickering_fixture=True,
        fight_actor=attacker,
        rng_seed_label="queue10-damage" if roll_class == "damage" else None,
    )
    battle.state.spend_command_points(player_id="owner", amount=1, source_id="fixture:cp-spent")
    register_paid_attack_reroll_policy(
        state=battle.state,
        owner_player_id="owner",
        source_rule_id=source.FATES_IN_FLUX_SOURCE_ID,
        resource_kind=source.FLUX_RESOURCE_KIND,
        owner_attack_rolls=(roll_class,) if payer == "owner" else (),
        opponent_attack_rolls=(roll_class,) if payer == "opponent" else (),
        owner_keyword="TZEENTCH",
        owner_faction_keyword=source.LEGIONES_DAEMONICA,
    )
    if payer == "opponent":
        battle.state.gain_faction_resource(
            player_id=payer,
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=1,
            source_id="fixture:prior-opposing-flux",
        )
    session = battle.session
    target_unit = "foe:enemy" if attacker == "opponent" else "own:subject"
    select_fight(session, target_unit)
    offer = request(declare(session))
    assert offer.request_id.startswith("paid-attack-reroll:"), (
        offer,
        [
            (cast(dict[str, JsonValue], row["spec"])["roll_type"], row["values"])
            for row in events(session, "dice_rolled")
        ],
    )
    assert offer.actor_id == payer
    assert isinstance(offer.payload, dict)
    physical_roll_type = str(offer.payload["roll_type"])
    if roll_class == "damage":
        assert physical_roll_type.startswith("random_characteristic.damage.per_attack.")
    else:
        assert physical_roll_type.startswith(f"attack_sequence.{roll_class}")
    (reroll_option,) = (row for row in offer.options if row.option_id != "decline")
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    recipient_before = state.faction_resource_total(
        player_id=recipient, resource_kind=source.FLUX_RESOURCE_KIND
    )
    roll_id = offer.payload["roll_id"]
    assert isinstance(roll_id, str)
    decisions = restored.lifecycle.decision_controller
    original = latest_roll_state(decisions=decisions, roll_id=roll_id)
    restored.submit_option(
        request_id=offer.request_id,
        option_id=reroll_option.option_id if pay else "decline",
        result_id=f"paid-attack-{roll_class}",
    )
    updated = latest_roll_state(decisions=decisions, roll_id=roll_id)
    assert len(updated.rerolls) == int(pay)
    if roll_class == "damage":
        assert updated.rerolled_indices() == (0, 1)
    if not pay:
        assert updated == original
    assert state.faction_resource_total(
        player_id=payer, resource_kind=source.FLUX_RESOURCE_KIND
    ) == 1 - int(pay)
    assert state.faction_resource_total(
        player_id=recipient, resource_kind=source.FLUX_RESOURCE_KIND
    ) == recipient_before + int(pay)
    assert len(events(restored, PAID_REROLL_TRANSFER_EVENT)) == int(pay)
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id=f"paid-attack-{roll_class}")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("pay", [False, True])
def test_fates_in_flux_live_hazardous(pay: bool) -> None:
    battle = _scene(source.FATEBORNE_NIGHTMARES, "Lord of Change", phase=BattlePhase.SHOOTING)
    battle.state.spend_command_points(player_id="owner", amount=1, source_id="fixture:cp-spent")
    register_paid_attack_reroll_policy(
        state=battle.state,
        owner_player_id="owner",
        source_rule_id=source.FATES_IN_FLUX_SOURCE_ID,
        resource_kind=source.FLUX_RESOURCE_KIND,
        owner_attack_rolls=("hazardous",),
        opponent_attack_rolls=(),
        owner_keyword="TZEENTCH",
        owner_faction_keyword=source.LEGIONES_DAEMONICA,
    )
    battle.state.gain_faction_resource(
        player_id="owner",
        resource_kind=source.FLUX_RESOURCE_KIND,
        amount=1,
        source_id="fixture:hazardous-flux",
    )
    session = battle.session
    named_ability = request(
        session.advance_until_decision_or_terminal(),
        "select_faction_rule_shooting_phase_start_option",
    )
    request(
        session.submit_option(
            request_id=named_ability.request_id,
            option_id=named_ability.options[0].option_id,
            result_id="flux-hazardous-magicks",
        ),
        "select_shooting_unit",
    )
    declaration = shooting_request(session, "own:subject")
    focused = [
        row
        for row in weapon_rows(declaration)
        if row["weapon_profile_id"] == "000001120:bolt-of-change:focused-witchfire"
    ]
    assert len(focused) == 1
    offered = request(
        session.submit_parameterized_payload(
            request_id=declaration.request_id,
            payload=shooting_payload(declaration, focused, ["foe:enemy"]),
            result_id="flux-hazardous-volley",
        )
    )
    while not offered.request_id.startswith("paid-hazardous-reroll:"):
        assert offered.decision_type in {
            "select_damage_allocation_model",
            "select_damage_allocation_order",
            "select_psychic_attack_modifier_ignores",
            "resolve_reaction_window",
            "select_resolve_target_unit",
            "select_attack_weapon_group",
        }, (offered, events(session, "hazardous_test_resolved"))
        option = next(
            (opt for opt in offered.options if opt.option_id in {"decline", "keep_all_modifiers"}),
            offered.options[0],
        )
        offered = request(
            session.submit_option(
                request_id=offered.request_id,
                option_id=option.option_id,
                result_id=f"{offered.request_id}:hazardous-prefix",
            )
        )
    assert offered.actor_id == "owner"
    assert isinstance(offered.payload, dict)
    assert offered.payload["max_selected_indices"] == 1
    assert offered.payload["roll_type"] == "hazardous_test"
    assert not events(session, "hazardous_test_resolved")
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for invalid in ([1], [0, 0]):
        rejected = restored.submit_parameterized_payload(
            request_id=offered.request_id,
            payload=validate_json_value(
                {"submission_kind": "dice_reroll_components", "selected_indices": invalid}
            ),
            result_id="invalid-hazardous-dice",
        )
        assert rejected.status_kind.value == "invalid"
        assert restored.to_persistence_payload() == saved
    answer = restored.submit_parameterized_payload(
        request_id=offered.request_id,
        payload={
            "submission_kind": "dice_reroll_components",
            "selected_indices": [0] if pay else [],
        },
        result_id="flux-hazardous-answered",
    )
    assert answer.status_kind.value != "invalid", answer
    (resolved,) = events(restored, "hazardous_test_resolved")
    roll_payload = resolved["roll_state"]
    assert isinstance(roll_payload, dict)
    assert len(cast(list[JsonValue], roll_payload["rerolls"])) == int(pay)
    state = restored.lifecycle.state
    assert state is not None
    assert state.faction_resource_total(
        player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND
    ) == 1 - int(pay)
    assert state.faction_resource_total(
        player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND
    ) == int(pay)
    assert len(events(restored, PAID_REROLL_TRANSFER_EVENT)) == int(pay)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="paid-hazardous")).run()
    assert replay.reproduced_exactly, replay.to_payload()


def _aura_component_definitions(detachment_id: str) -> Section02Definitions:
    package = roster_catalog.catalog_package()
    # The component fixture uses the common flat shooting map. The strict
    # detachment/disposition binding is exercised in the roster smoke.
    catalog = replace(
        package.army_catalog,
        detachments=tuple(
            replace(row, force_disposition_ids=("take-and-hold", "purge-the-foe"))
            if row.detachment_id == detachment_id
            else row
            for row in package.army_catalog.detachments
        ),
    )
    return Section02Definitions(replace(package, army_catalog=catalog), 0.0)


def test_overlapping_stealth_does_not_interrupt_command_start_sequencing() -> None:
    definitions = _aura_component_definitions(source.SCINTILLATING_LEGION)
    princes = tuple(
        replace(
            selection(definitions, "000001149", name),
            mustering_option_selections=(
                MusteringOptionSelection("000001149:daemonic-allegiance:tzeentch"),
            ),
        )
        for name in ("prince-a", "prince-b")
    )
    battle = scene(
        definitions,
        (*princes, selection(definitions, "000001120", "recipient")),
        (selection(definitions, "000001117", "enemy"),),
        phase=BattlePhase.COMMAND,
        detachment_id_by_faction={"chaos-daemons": source.SCINTILLATING_LEGION},
    )
    locate(battle, "own:prince-a", (Pose.at(12, 18),))
    locate(battle, "own:prince-b", (Pose.at(18, 18),))
    locate(battle, "own:recipient", (Pose.at(15, 23),))
    locate(battle, "foe:enemy", (Pose.at(40, 33),))
    anchor(battle)
    session = battle.session
    for _ in range(20):
        offered = request(session.advance_until_decision_or_terminal())
        command_order = any(
            row["request_id"] == offered.request_id
            for row in events(session, "command_phase_start_order_requested")
        )
        option = next(
            (item for item in offered.options if item.option_id.endswith(":decline")),
            offered.options[0],
        )
        status = session.submit_option(
            request_id=offered.request_id,
            option_id=option.option_id,
            result_id=f"{offered.request_id}:overlapping-stealth",
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
        if command_order:
            assert events(session, "core_ability_instance_selected")
            request(status, "select_catalog_any_phase_once_per_battle_ability")
            saved = session.to_persistence_payload()
            restored = LocalGameSession.from_persistence_payload(saved)
            assert restored.to_persistence_payload() == saved
            replay = ReplayRunner.from_payload(
                restored.replay_artifact(artifact_id="command-start-overlapping-stealth")
            ).run()
            assert replay.reproduced_exactly, replay.to_payload()
            return
    pytest.fail("Command-start sequencing was not offered with two placed Princes.")


@pytest.mark.parametrize(
    ("enhancement_id", "effect_source_id", "god", "detachment_id", "recipient_sheet"),
    [
        (
            source.DREAMING_CROWN_ENHANCEMENT_ID,
            source.DREAMING_CROWN_SOURCE_ID,
            "slaanesh",
            source.LEGION_OF_EXCESS,
            "000001145",
        ),
        (
            source.FALSE_MAJESTY_ENHANCEMENT_ID,
            source.FALSE_MAJESTY_SOURCE_ID,
            "slaanesh",
            source.LEGION_OF_EXCESS,
            "000001145",
        ),
        (
            source.FONT_OF_SPORES_ENHANCEMENT_ID,
            source.FONT_OF_SPORES_SOURCE_ID,
            "nurgle",
            source.PLAGUE_LEGION,
            "000001132",
        ),
    ],
)
def test_mono_god_enhancement_aura_range_and_restore(
    enhancement_id: str, effect_source_id: str, god: str, detachment_id: str, recipient_sheet: str
) -> None:
    definitions = _aura_component_definitions(detachment_id)
    catalog = definitions.package.army_catalog
    prince = replace(
        selection(definitions, "000001149", "bearer"),
        mustering_option_selections=(
            MusteringOptionSelection(f"000001149:daemonic-allegiance:{god}"),
        ),
    )
    target = selection(definitions, recipient_sheet, "recipient")
    definition = next(row for row in catalog.enhancements if row.enhancement_id == enhancement_id)
    battle = scene(
        definitions,
        (prince, target),
        (selection(definitions, "000001120", "enemy"),),
        phase=BattlePhase.FIGHT,
        detachment_id_by_faction={"chaos-daemons": detachment_id},
        own_enhancement_assignments=(
            EnhancementAssignment(
                model_profile_id=prince.model_profile_selections[0].model_profile_id,
                model_index=1,
                enhancement_id=enhancement_id,
                target_unit_selection_id=prince.unit_selection_id,
                source_id=definition.source_id,
            ),
        ),
    )
    locate(battle, "own:bearer", (Pose.at(8, 10),))
    recipients = tuple(
        model
        for army in battle.state.army_definitions
        for unit in army.units
        if unit.unit_instance_id == "own:recipient"
        for model in unit.own_models
    )
    locate(
        battle,
        "own:recipient",
        tuple(
            Pose.at(13 + (index % 3) * 2.0, 9 + (index // 3) * 2.0)
            for index in range(len(recipients))
        ),
    )
    anchor(battle)
    attacker = recipients[0]
    gear_ids = set(attacker.wargear_ids)
    profile = next(
        weapon
        for gear in catalog.wargear
        if gear.wargear_id in gear_ids
        for weapon in gear.weapon_profiles
        if weapon.range_profile.kind is RangeProfileKind.MELEE
    )
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    registry = runtime_content_bundle(restored.lifecycle).runtime_modifier_registry
    hit = HitRollModifierContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id="own:recipient",
        attacker_model_instance_id=attacker.model_instance_id,
        target_unit_instance_id="foe:enemy",
        weapon_profile=profile,
    )
    wound = WoundRollModifierContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id="own:recipient",
        attacker_model_instance_id=attacker.model_instance_id,
        target_unit_instance_id="foe:enemy",
        weapon_profile=profile,
        strength=4,
        toughness=8,
    )
    weapons = WeaponProfileModifierContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id="own:recipient",
        attacker_model_instance_id=attacker.model_instance_id,
        target_unit_instance_id="foe:enemy",
        weapon_profile=profile,
    )

    def applied() -> bool:
        if enhancement_id == source.DREAMING_CROWN_ENHANCEMENT_ID:
            return any(
                row.source_id == effect_source_id and row.operand == 1
                for row in registry.hit_roll_modifiers(hit)
            )
        if enhancement_id == source.FALSE_MAJESTY_ENHANCEMENT_ID:
            return any(
                row.source_id == effect_source_id and row.operand == 1
                for row in registry.wound_roll_modifiers(wound)
            )
        updated = registry.modified_weapon_profile(weapons)
        return (
            effect_source_id in updated.source_ids
            and updated.armor_penetration.final == profile.armor_penetration.final - 1
        )

    assert applied()
    restored_battle = replace(battle, session=restored, state=state)
    locate(restored_battle, "own:bearer", (Pose.at(3, 23),))
    assert not applied()


def test_melancholic_miasma_extends_shadow_only_to_enemies_in_range() -> None:
    battle = _scene(source.ROT_AND_RENEWAL, "Rotigus")
    locate(battle, "own:subject", (Pose.at(15, 20),))
    locate(battle, "foe:enemy", (Pose.at(29, 20),))
    assert melancholic_miasma_reaches(
        state=battle.state, player_id="owner", enemy_unit_instance_id="foe:enemy"
    )
    assert unit_within_shadow_of_chaos(
        state=battle.state, player_id="owner", unit_instance_id="foe:enemy"
    )
    assert not melancholic_miasma_reaches(
        state=battle.state, player_id="owner", enemy_unit_instance_id="own:subject"
    )
    locate(battle, "foe:enemy", (Pose.at(31, 20),))
    assert not melancholic_miasma_reaches(
        state=battle.state, player_id="owner", enemy_unit_instance_id="foe:enemy"
    )


def _advance_past_optional_command_stratagems(session: LocalGameSession) -> LifecycleStatus:
    for _ in range(6):
        status = session.advance_until_decision_or_terminal()
        offered = status.decision_request
        if offered is None or offered.decision_type != STRATAGEM_DECISION_TYPE:
            return status
        session.submit_option(
            request_id=offered.request_id,
            option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id=f"{offered.request_id}:miasma-decline-optional-stratagem",
        )
    raise AssertionError("Optional Command stratagems did not resolve.")


@pytest.mark.parametrize("active", ["owner", "opponent"])
def test_melancholic_miasma_mandatory_command_target_restore_and_replay(active: str) -> None:
    battle = _scene(
        source.ROT_AND_RENEWAL,
        "Rotigus",
        phase=BattlePhase.COMMAND,
        fight_actor=active,
        miasma_distance_fixture=25,
    )
    offered = _advance_past_optional_command_stratagems(battle.session).decision_request
    assert offered is not None
    assert offered.decision_type == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
    assert offered.actor_id == "owner"
    assert isinstance(offered.payload, dict)
    assert offered.payload["active_player_id"] == active
    assert len(events(battle.session, "command_points_gained")) == 2
    assert len(events(battle.session, "battle_shock_step_completed")) == 1
    (target,) = offered.options
    assert isinstance(target.payload, dict)
    assert target.payload["selected_unit_instance_id"] == "foe:enemy"

    snapshot = battle.session.to_persistence_payload()
    with pytest.raises(DecisionError):
        battle.session.submit_option(
            request_id=offered.request_id,
            option_id="chaos_daemons:melancholic_miasma:own:subject",
            result_id="miasma:illegal-friendly",
        )
    assert battle.session.to_persistence_payload() == snapshot
    restored = LocalGameSession.from_persistence_payload(snapshot)
    assert restored.to_persistence_payload() == snapshot

    for session in (battle.session, restored):
        session.lifecycle.submit_decision(
            DecisionResult.for_request(
                result_id="miasma:target",
                request=offered,
                selected_option_id=target.option_id,
            )
        )
        (result,) = _command_rule_battle_shock_results(session, source.MELANCHOLIC_MIASMA_SOURCE_ID)
        assert result.request.player_id == "opponent"
        assert result.request.unit_instance_id == "foe:enemy"
        assert result.request.spec.expression == DiceExpression(quantity=2, sides=6)
        assert result.request.reason.value == "forced_by_army_rule"
        assert result.total == result.roll_state.current_total - 1
        assert result.passed == (result.total >= result.leadership_target)
        current_state = session.lifecycle.state
        assert current_state is not None
        assert ("foe:enemy" in current_state.battle_shocked_unit_ids) is not result.passed

    completed = restored.to_persistence_payload()
    assert battle.session.to_persistence_payload() == completed
    assert (
        LocalGameSession.from_persistence_payload(completed).to_persistence_payload() == completed
    )
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="miasma")).run()
    assert replay.reproduced_exactly


def test_melancholic_miasma_command_has_no_out_of_shadow_target() -> None:
    battle = _scene(
        source.ROT_AND_RENEWAL,
        "Rotigus",
        phase=BattlePhase.COMMAND,
        miasma_distance_fixture=42,
    )
    assert not unit_within_shadow_of_chaos(
        state=battle.state, player_id="owner", unit_instance_id="foe:enemy"
    )
    offered = _advance_past_optional_command_stratagems(battle.session).decision_request
    assert offered is None or offered.decision_type != (
        SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
    )
    assert not events(battle.session, "battle_shock_test_requested")


def test_unholy_vigour_catalog_save_grant_survives_restore_and_replay() -> None:
    from warhammer40k_core.engine.effects import EffectExpiration
    from warhammer40k_core.engine.runtime_modifiers import SaveOptionModifierContext
    from warhammer40k_core.engine.saves import SaveKind, SaveOption

    definitions = _aura_component_definitions(source.PLAGUE_LEGION)
    prince = replace(
        selection(definitions, "000001149", "prince"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    battle = scene(
        definitions,
        (prince,),
        (selection(definitions, "000001117", "enemy"),),
        phase=BattlePhase.SHOOTING,
        active="opponent",
        detachment_id_by_faction={"chaos-daemons": source.PLAGUE_LEGION},
    )
    locate(battle, "own:prince", (Pose.at(18, 18),))
    locate(battle, "foe:enemy", (Pose.at(27, 18),))
    anchor(battle)
    offered = request(
        battle.session.advance_until_decision_or_terminal(),
        "select_catalog_any_phase_once_per_battle_ability",
    )
    assert isinstance(offered.payload, dict)
    assert offered.payload["ability_id"] == "000001149:unholy-vigour"
    source_id = offered.payload["source_rule_id"]
    target = battle.units["own:prince"].own_models[0]
    attacker = battle.units["foe:enemy"].own_models[0]
    profile = next(
        weapon
        for gear in definitions.package.army_catalog.wargear
        if gear.wargear_id in attacker.wargear_ids
        for weapon in gear.weapon_profiles
        if weapon.range_profile.kind is RangeProfileKind.DISTANCE
    )
    saved = battle.session.to_persistence_payload()
    for accept in (False, True):
        restored = LocalGameSession.from_persistence_payload(saved)
        assert restored.to_persistence_payload() == saved
        suffix = ":use" if accept else ":decline"
        option = next(option for option in offered.options if option.option_id.endswith(suffix))
        status = restored.submit_option(
            request_id=offered.request_id,
            option_id=option.option_id,
            result_id=f"vigour{suffix}",
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
        state = restored.lifecycle.state
        assert state is not None
        registry = runtime_content_bundle(restored.lifecycle).runtime_modifier_registry
        (save,) = registry.modified_save_options(
            SaveOptionModifierContext(
                state=state,
                target_unit_instance_id="own:prince",
                save_options=(SaveOption(SaveKind.INVULNERABLE, 4, 4, 0),),
                source_phase=BattlePhase.SHOOTING,
                attacking_unit_instance_id="foe:enemy",
                attacker_model_instance_id=attacker.model_instance_id,
                weapon_profile=profile,
                allocated_model_instance_id=target.model_instance_id,
            )
        )
        assert save.target_number == (3 if accept else 4)
        effects = tuple(
            effect
            for effect in state.persisting_effects_for_unit("own:prince")
            if effect.source_rule_id == source_id
        )
        assert tuple(effect.expiration for effect in effects) == (
            (
                EffectExpiration.end_phase(
                    battle_round=1, phase=BattlePhase.SHOOTING, player_id="opponent"
                ),
            )
            if accept
            else ()
        )
        live = restored.to_persistence_payload()
        assert LocalGameSession.from_persistence_payload(live).to_persistence_payload() == live
        replay = ReplayRunner.from_payload(
            restored.replay_artifact(artifact_id=f"unholy-vigour{suffix}")
        ).run()
        assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("bearer_x", "attacker_x", "elevation", "blocked"),
    [(20, 37, 0, True), (11, 30, 0, False), (4, 37, 0, False), (13, 36, 3, False)],
)
def test_droning_shroud_shooting_declaration_and_restore(
    bearer_x: float, attacker_x: float, elevation: float, blocked: bool
) -> None:
    definitions = _aura_component_definitions(source.PLAGUE_LEGION)
    catalog = definitions.package.army_catalog
    by_name = {row.name: row.datasheet_id for row in catalog.datasheets}
    prince = replace(
        selection(definitions, by_name["Daemon Prince of Chaos"], "bearer"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    plaguebearers = selection(definitions, by_name["Plaguebearers"], "recipient")
    unprotected = selection(definitions, by_name["Bloodthirster"], "unprotected")
    attacker = selection(definitions, by_name["Kairos Fateweaver"], "enemy")
    shroud = next(
        row
        for row in catalog.enhancements
        if row.enhancement_id == source.DRONING_SHROUD_ENHANCEMENT_ID
    )
    terrain: tuple[TerrainFeatureDefinition, ...] = ()
    if elevation:
        mission = upper_floor_config(player="player-a").mission_setup
        assert mission is not None
        terrain = mission.terrain_features
    battle = scene(
        definitions,
        (prince, plaguebearers, unprotected),
        (attacker,),
        phase=BattlePhase.SHOOTING,
        active="opponent",
        terrain_features=terrain,
        detachment_id_by_faction={"chaos-daemons": source.PLAGUE_LEGION},
        own_enhancement_assignments=(
            EnhancementAssignment(
                model_profile_id=prince.model_profile_selections[0].model_profile_id,
                model_index=1,
                enhancement_id=shroud.enhancement_id,
                target_unit_selection_id=prince.unit_selection_id,
                source_id=shroud.source_id,
            ),
        ),
    )
    recipient_x, recipient_y = (13, 20.71) if elevation else (14, 17)
    locate(battle, "own:bearer", (Pose.at(bearer_x, 13 if elevation else 18, elevation),))
    recipient_unit = battle.units["own:recipient"]
    locate(
        battle,
        "own:recipient",
        tuple(
            Pose.at(recipient_x + index % 3, recipient_y + index // 3)
            for index, _model in enumerate(recipient_unit.own_models)
        ),
    )
    locate(battle, "own:unprotected", (Pose.at(31, 27),))
    locate(battle, "foe:enemy", (Pose.at(attacker_x, recipient_y if elevation else 18),))
    if elevation:
        (bearer,) = placed_alive_geometry_models_for_rules_unit(
            state=battle.state, unit_instance_id="own:bearer"
        )
        members = placed_alive_geometry_models_for_rules_unit(
            state=battle.state, unit_instance_id="own:recipient"
        )
        distance = min(
            DistanceMeasurementContext.from_models(bearer, model).closest_distance_inches()
            for model in members
        )
        assert abs(distance - 6.0687) <= 0.01
    anchor(battle, physical=True)
    vigour = request(
        battle.session.advance_until_decision_or_terminal(),
        "select_catalog_any_phase_once_per_battle_ability",
    )
    request(
        battle.session.submit_option(
            request_id=vigour.request_id,
            option_id=next(
                option.option_id
                for option in vigour.options
                if option.option_id.endswith(":decline")
            ),
            result_id="droning-shroud:decline-unholy-vigour",
        ),
        "select_shooting_unit",
    )
    declaration = shooting_request(battle.session, "foe:enemy")
    assert declaration.decision_type == "submit_shooting_declaration", declaration.decision_type
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    chosen = next(
        row
        for row in weapon_rows(declaration)
        if row["weapon_profile_id"] == "000001117:infernal-gateway:witchfire"
    )
    payload = shooting_payload(declaration, [chosen], ("own:recipient",))
    status = restored.submit_parameterized_payload(
        request_id=declaration.request_id, result_id="droning-shroud:declaration", payload=payload
    )
    if blocked:
        assert status.status_kind is LifecycleStatusKind.INVALID, status
        assert "Droning Shroud" in str(status.to_payload())
        assert pending(restored).decision_type == declaration.decision_type
        assert not events(restored, "attack_sequence_started")
    else:
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
        replay = ReplayRunner.from_payload(
            restored.replay_artifact(artifact_id="droning-shroud")
        ).run()
        assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("accept", [False, True])
@pytest.mark.parametrize("stratagem", ["rapturous", "overwhelming"])
def test_legion_defensive_stratagems_scope_native_fight_rolls_and_replay(
    accept: bool,
    stratagem: str,
) -> None:
    definitions = _aura_component_definitions(source.LEGION_OF_EXCESS)
    battle = scene(
        definitions,
        (selection(definitions, "000001145", "recipient"),),
        (selection(definitions, "000001120", "enemy"),),
        phase=BattlePhase.FIGHT,
        active="opponent",
        detachment_id_by_faction={"chaos-daemons": source.LEGION_OF_EXCESS},
    )
    recipient = battle.units["own:recipient"]
    locate(
        battle,
        "own:recipient",
        tuple(
            Pose.at(15.3 + 2.4 * (index // 2), 18 + 2.2 * (index % 2))
            for index, _model in enumerate(recipient.own_models)
        ),
    )
    locate(battle, "foe:enemy", (Pose.at(12, 18),))
    checkpoint(battle.state, FightPhaseStepKind.FIGHT, engaged_ids=("own:recipient", "foe:enemy"))
    grant_cp(battle.state, player_id="owner", amount=1)
    anchor(battle)
    select_fight(battle.session, "foe:enemy")
    use_request = request(declare(battle.session), STRATAGEM_DECISION_TYPE)
    rapturous = stratagem == "rapturous"
    stratagem_id = (
        source.RETIRED_THIEVES_OF_PAIN_ID if rapturous else source.OVERWHELMING_EXCESS.stratagem_id
    )
    expected_name = "Rapturous Agony" if rapturous else "Overwhelming Excess"
    choice = next(option for option in use_request.options if stratagem_id in option.option_id)
    assert expected_name.casefold() in choice.label.casefold()
    assert all("thieves of pain" not in option.label.casefold() for option in use_request.options)
    before = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(before)
    assert session.to_persistence_payload() == before
    activation = session.submit_option(
        request_id=use_request.request_id,
        option_id=choice.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id=f"{expected_name.casefold().replace(' ', '-')}:activation",
    )
    assert activation.status_kind is not LifecycleStatusKind.INVALID, activation
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(not accept)
    assert state.fight_phase_state is not None
    attack_sequence = state.fight_phase_state.attack_sequence
    assert attack_sequence is not None
    (attack,) = attack_sequence.attack_pools
    context = WoundRollModifierContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id="foe:enemy",
        attacker_model_instance_id=attack.attacker_model_instance_id,
        target_unit_instance_id="own:recipient",
        weapon_profile=attack.weapon_profile,
        strength=9,
        toughness=4,
    )
    registry = runtime_content_bundle(session.lifecycle).runtime_modifier_registry

    if not rapturous:
        hit = HitRollModifierContext(
            state=state,
            source_phase=BattlePhase.FIGHT,
            attacking_unit_instance_id="foe:enemy",
            attacker_model_instance_id=attack.attacker_model_instance_id,
            target_unit_instance_id="own:recipient",
            weapon_profile=attack.weapon_profile,
        )
        effect_source_id = source.OVERWHELMING_EXCESS.rule_ir("source target").source_id
        assert sum(
            row.operand
            for row in registry.hit_roll_modifiers(hit)
            if row.source_id == effect_source_id
        ) == -int(accept)
        invalid_target = choice.option_id.replace("own:recipient", "foe:enemy")
        invalid_session = LocalGameSession.from_persistence_payload(before)
        with pytest.raises(DecisionError):
            invalid_session.submit_option(
                request_id=use_request.request_id,
                option_id=invalid_target,
                result_id="overwhelming:invalid-target",
            )
        assert invalid_session.to_persistence_payload() == before
        replay = ReplayRunner.from_payload(
            session.replay_artifact(artifact_id="overwhelming-excess")
        ).run()
        assert replay.reproduced_exactly, replay.to_payload()
        return

    def rapturous_delta(context: WoundRollModifierContext) -> int:
        return sum(
            modifier.operand
            for modifier in registry.wound_roll_modifiers(context)
            if modifier.source_id == source.RAPTUROUS_AGONY_SOURCE_ID
        )

    assert rapturous_delta(context) == -int(accept)
    assert rapturous_delta(replace(context, strength=4)) == 0
    assert rapturous_delta(replace(context, strength=3)) == 0
    assert rapturous_delta(replace(context, target_unit_instance_id="foe:enemy")) == 0
    finish_activation(session)
    assert rapturous_delta(context) == 0
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="rapturous-agony")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("action", "accept"), [("normal_move", True), ("normal_move", False), ("advance", True)]
)
def test_murkshadows_modifies_only_native_normal_move_and_replays(
    action: str, accept: bool
) -> None:
    battle = _scene(source.ROT_AND_RENEWAL, "Plaguebearers")
    offered = request(battle.session.advance_until_decision_or_terminal(), STRATAGEM_DECISION_TYPE)
    (option,) = tuple(
        row for row in offered.options if source.MURKSHADOWS_STRATAGEM_ID in row.option_id
    )
    assert "own:subject" in option.option_id
    saved = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    assert all("own:wrong-keyword" not in row.option_id for row in offered.options)
    unit_req = request(
        session.submit_option(
            request_id=offered.request_id,
            option_id=option.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id="murkshadows:use",
        ),
        "select_movement_unit",
    )
    action_req = request(
        session.submit_option(
            request_id=unit_req.request_id,
            option_id="own:subject",
            result_id="murkshadows:select-unit",
        ),
        "select_movement_action",
    )
    next_status = session.submit_option(
        request_id=action_req.request_id,
        option_id=action,
        result_id="murkshadows:move-action",
    )
    if (
        next_status.decision_request is not None
        and next_status.decision_request.decision_type == STRATAGEM_DECISION_TYPE
    ):
        next_status = session.submit_option(
            request_id=next_status.decision_request.request_id,
            option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id="murkshadows:decline-transit",
        )
    proposal = request(next_status, "submit_movement_proposal")
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(not accept)
    model = battle.units["own:subject"].own_models[0]
    movement = model_movement_characteristic(model)
    modifier = runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    assert modifier.modified_movement_inches(
        MovementBudgetModifierContext(
            state=state,
            unit_instance_id="own:subject",
            model_instance_id=model.model_instance_id,
            movement=movement,
        )
    ) == movement.final + (5 if accept and action == "normal_move" else 0)
    if accept and action == "normal_move":
        resumed = replace(battle, session=session, state=state)
        applied = submit_translation(resumed, proposal, "own:subject", float(movement.final + 1))
        assert applied.status_kind is not LifecycleStatusKind.INVALID, applied
        assert state.normal_move_states
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="murkshadows")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("equipped", [False, True])
def test_infernal_puppeteer_grants_detection_to_visible_enemies_until_bearer_has_shot(
    equipped: bool,
) -> None:
    battle = _scene(
        source.FATEBORNE_NIGHTMARES,
        "Lord of Change",
        phase=BattlePhase.SHOOTING,
        enhancement_id=source.INFERNAL_PUPPETEER_ENHANCEMENT_ID if equipped else None,
    )
    battle.state.spend_command_points(player_id="owner", amount=1, source_id="fixture:cp-spent")
    magicks = request(
        battle.session.advance_until_decision_or_terminal(),
        "select_faction_rule_shooting_phase_start_option",
    )
    request(
        battle.session.submit_option(
            request_id=magicks.request_id,
            option_id=magicks.options[0].option_id,
            result_id="puppeteer:master-of-magicks",
        ),
        "select_shooting_unit",
    )
    declaration = shooting_request(battle.session, "own:subject")
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    effects = state.persisting_effects_for_unit("foe:enemy")
    assert detection_range_bonus_inches_for_effects(effects) == (9 if equipped else 0)
    assert (
        detection_range_bonus_inches_for_effects(
            state.persisting_effects_for_unit("own:wrong-keyword")
        )
        == 0
    )
    assert (
        any(effect.source_rule_id == source.INFERNAL_PUPPETEER_SOURCE_ID for effect in effects)
        is equipped
    )
    chosen = next(
        row
        for row in weapon_rows(declaration)
        if row["weapon_profile_id"] == "000001120:bolt-of-change:witchfire"
    )
    shot = restored.submit_parameterized_payload(
        request_id=declaration.request_id,
        result_id="puppeteer:shoot",
        payload=shooting_payload(declaration, [chosen], ("foe:enemy",)),
    )
    assert shot.status_kind is not LifecycleStatusKind.INVALID, shot
    finish_attacks(restored)
    assert state.shooting_phase_state is not None
    assert "own:subject" in state.shooting_phase_state.shot_unit_ids
    assert not detection_range_bonus_inches_for_effects(
        state.persisting_effects_for_unit("foe:enemy"),
        shot_source_unit_ids=state.shooting_phase_state.shot_unit_ids,
    )
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="infernal-puppeteer")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("accept", [False, True, None])
def test_soul_glutton_offers_healing_at_fight_end_after_bearer_destroys_enemy(
    accept: bool | None,
) -> None:
    definitions = _aura_component_definitions(source.LEGION_OF_EXCESS)
    prince = replace(
        selection(definitions, "000001149", "bearer"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:slaanesh"),
        ),
    )
    enhancement = next(
        row
        for row in definitions.package.army_catalog.enhancements
        if row.enhancement_id == source.SOUL_GLUTTON_ENHANCEMENT_ID
    )
    battle = scene(
        definitions,
        (prince,),
        (selection(definitions, "000001132", "enemy"),),
        phase=BattlePhase.FIGHT,
        active="owner",
        rng_seed_label="soul-glutton-fight",
        detachment_id_by_faction={"chaos-daemons": source.LEGION_OF_EXCESS},
        own_enhancement_assignments=(
            EnhancementAssignment(
                model_profile_id=prince.model_profile_selections[0].model_profile_id,
                model_index=1,
                enhancement_id=enhancement.enhancement_id,
                target_unit_selection_id=prince.unit_selection_id,
                source_id=enhancement.source_id,
            ),
        ),
    )
    locate(battle, "own:bearer", (Pose.at(12, 18),))
    locate(
        battle,
        "foe:enemy",
        tuple(
            Pose.at(14.5 + 1.5 * (index % 3), 17 + 1.5 * (index // 3))
            for index, _model in enumerate(battle.units["foe:enemy"].own_models)
        ),
    )
    bearer = battle.units["own:bearer"].own_models[0]
    if accept is None:
        checkpoint(battle.state, FightPhaseStepKind.END, engaged_ids=())
        anchor(battle)
        status = battle.session.advance_until_decision_or_terminal()
        pending_fight_end = status.decision_request
        assert pending_fight_end is None or (
            pending_fight_end.decision_type != "select_faction_rule_fight_phase_end_option"
        )
        assert not events(battle.session, "soul_glutton_fight_end_resolved")
        return
    checkpoint(battle.state, FightPhaseStepKind.FIGHT, engaged_ids=("own:bearer", "foe:enemy"))
    anchor(battle)
    decisions = battle.session.lifecycle.decision_controller
    prior_damage = apply_direct_mortal_wounds_to_unit(
        state=battle.state,
        decisions=decisions,
        application_id="fixture:soul-glutton-prior-wounds",
        source_rule_id="fixture:soul-glutton-prior-wounds:source",
        source_context={"source_kind": "fixture_preexisting_damage"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=battle.state,
            destroying_player_id="opponent",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.FIGHT,
            source_step="fixture_preexisting_damage",
        ),
        target_unit_instance_id="own:bearer",
        mortal_wounds=3,
        dice_manager=DiceRollManager(battle.state.private_rng_seed, event_log=decisions.event_log),
        defender_player_id="owner",
    )
    assert sum(application.wounds_lost for application in prior_damage.applications) == 3
    initial = begin_fight(battle.session)
    if initial.decision_type == "select_catalog_any_phase_once_per_battle_ability":
        finite_default(battle.session)
    declaration = select_fight(battle.session, "own:bearer")
    sweep = next(
        row
        for row in weapon_rows(declaration)
        if row["weapon_profile_id"] == "000001149:hellforged-weapons:sweep"
    )
    attack_payload = melee_payload(declaration, attack=False)
    assert isinstance(attack_payload, dict)
    attack_payload["declarations"] = [
        {
            "attacker_model_instance_id": bearer.model_instance_id,
            "wargear_id": sweep["wargear_id"],
            "weapon_profile_id": sweep["weapon_profile_id"],
            "weapon_instance_id": sweep["weapon_instance_id"],
            "selected_weapon_ability_ids": [],
            "target_allocations": [{"target_unit_instance_id": "foe:enemy"}],
        }
    ]
    own_attack = battle.session.submit_parameterized_payload(
        request_id=declaration.request_id,
        result_id="soul-glutton:bearer-fights",
        payload=validate_json_value(attack_payload),
    )
    assert own_attack.status_kind is not LifecycleStatusKind.INVALID, own_attack.message
    for _ in range(40):
        status = battle.session.advance_until_decision_or_terminal()
        assert battle.state.current_battle_phase is BattlePhase.FIGHT, {
            "destruction": len(events(battle.session, "model_destroyed")),
            "attack_steps": len(events(battle.session, "attack_sequence_step")),
        }
        assert status.decision_request is not None
        offered = status.decision_request
        if offered.decision_type == "submit_movement_proposal":
            move = submit_move(battle.session)
            assert move.status_kind is not LifecycleStatusKind.INVALID, move
            continue
        if offered.decision_type == "select_faction_rule_fight_phase_end_option":
            break
        if offered.decision_type == "select_fight_activation":
            enemy_declaration = select_fight(battle.session, "foe:enemy")
            payload = melee_payload(enemy_declaration, attack=False)
            assert isinstance(payload, dict)
            payload["declarations"] = [
                {
                    "attacker_model_instance_id": row["model_instance_id"],
                    "wargear_id": row["wargear_id"],
                    "weapon_profile_id": row["weapon_profile_id"],
                    "weapon_instance_id": row["weapon_instance_id"],
                    "selected_weapon_ability_ids": [],
                    "target_allocations": [{"target_unit_instance_id": "own:bearer"}],
                }
                for row in weapon_rows(enemy_declaration)
                if row["engaged_target_unit_instance_ids"]
            ]
            enemy_attack = battle.session.submit_parameterized_payload(
                request_id=enemy_declaration.request_id,
                result_id="soul-glutton:enemy-fights",
                payload=validate_json_value(payload),
            )
            assert enemy_attack.status_kind is not LifecycleStatusKind.INVALID, enemy_attack.payload
        else:
            finite_default(battle.session)
    else:
        raise AssertionError("Soul Glutton did not reach its Fight phase-end choice.")
    assert isinstance(offered.payload, dict)
    assert offered.payload["source_model_instance_id"] == bearer.model_instance_id
    assert offered.payload["destroyed_model_event_ids"]
    before_healing = (
        rules_unit_view_by_id(state=battle.state, unit_instance_id="own:bearer")
        .model_by_id(bearer.model_instance_id)
        .current_wounds
    )
    assert 0 < before_healing <= bearer.initial_wounds - 3
    saved = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    status = session.submit_option(
        request_id=offered.request_id,
        option_id="soul-glutton:use" if accept else "soul-glutton:decline",
        result_id="soul-glutton:answer",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    (resolved,) = events(session, "soul_glutton_fight_end_resolved")
    healed = resolved["wounds_restored"]
    roll = resolved["d3_result"]
    if accept:
        assert isinstance(roll, dict)
        assert healed == roll["value"]
        assert healed in (1, 2, 3)
    else:
        assert healed == 0
        assert roll is None
    current = session.lifecycle.state
    assert current is not None
    updated_bearer = rules_unit_view_by_id(
        state=current, unit_instance_id="own:bearer"
    ).model_by_id(bearer.model_instance_id)
    assert isinstance(healed, int)
    assert updated_bearer.current_wounds == before_healing + healed
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="soul-glutton")).run()
    assert replay.reproduced_exactly, replay.to_payload()


def _with_foetid_resurgence_beasts(definitions: Section02Definitions) -> Section02Definitions:
    from tools.ability_support_sources import load_ability_support_sources
    from tools.generate_ability_support_matrix import DEFAULT_SOURCE_JSON_DIR

    from tests.support.wahapedia_source_fixtures import (
        bridge_package_id,
        catalog_package_id,
        catalog_version,
    )
    from warhammer40k_core.core.model_geometry_catalog import (
        GeometryEvidenceKind,
        GeometryReviewStatus,
        GeometrySourceUnits,
    )
    from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
    from warhammer40k_core.rules.wahapedia_bridge import (
        ModelHeightOverride,
        build_wahapedia_canonical_bridge_artifacts,
    )

    sheet_id = "000001134"
    tables = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=load_ability_support_sources(DEFAULT_SOURCE_JSON_DIR),
        bridge_package_id=bridge_package_id(),
        datasheet_ids=(sheet_id,),
        height_overrides=(
            # Same planar test fixture premise as Disease of Mirth. The revival
            # check uses the sourced footprint, and this does not enter the roster.
            ModelHeightOverride(
                datasheet_id=sheet_id,
                model_name="Beasts Of Nurgle",
                height=30.0,
                height_units=GeometrySourceUnits.MILLIMETERS,
                height_source_id="test:foetid-resurgence:beasts-of-nurgle:height",
                height_document_reference="Disease of Mirth planar test geometry",
                reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
                evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
            ),
        ),
    )
    beast = build_canonical_catalog_report(
        package_id=catalog_package_id(), catalog_version=catalog_version(), source_artifacts=tables
    ).require_success()
    package = definitions.package
    catalog = package.army_catalog
    updated = replace(
        catalog,
        datasheets=(*catalog.datasheets, *beast.army_catalog.datasheets),
        wargear=(*catalog.wargear, *beast.army_catalog.wargear),
        detachments=tuple(
            replace(row, unit_datasheet_ids=(*row.unit_datasheet_ids, sheet_id))
            if row.detachment_id == source.PLAGUE_LEGION
            else row
            for row in catalog.detachments
        ),
    )
    return Section02Definitions(
        replace(
            package,
            army_catalog=updated,
            model_geometries=(*package.model_geometries, *beast.model_geometries),
        ),
        definitions.preparation_seconds,
    )


@pytest.mark.parametrize(
    ("sheet_id", "accept"),
    [
        ("000001465", True),
        ("000001465", False),
        ("000001132", True),
        ("000001134", True),
    ],
    ids=["monster-heal", "monster-decline", "battleline-revive", "ordinary-revive-one"],
)
def test_foetid_resurgence_heals_monster_or_revives_and_replays(
    sheet_id: str,
    accept: bool,
) -> None:
    definitions = _aura_component_definitions(source.PLAGUE_LEGION)
    monster = sheet_id == "000001465"
    ordinary = sheet_id == "000001134"
    if ordinary:
        definitions = _with_foetid_resurgence_beasts(definitions)
    battle = scene(
        definitions,
        (selection(definitions, sheet_id, "target", full=ordinary),),
        (selection(definitions, "000002582", "enemy"),),
        phase=BattlePhase.COMMAND,
        detachment_id_by_faction={"chaos-daemons": source.PLAGUE_LEGION},
    )
    models = battle.units["own:target"].own_models
    spacing = 2.7 if ordinary else 1.5
    locate(
        battle,
        "own:target",
        tuple(
            Pose.at(14 + spacing * (index % 3), 18 + spacing * (index // 3))
            for index, _model in enumerate(models)
        ),
    )
    locate(battle, "foe:enemy", (Pose.at(43, 18),))
    model = models[-1]
    field = battle.state.battlefield_state
    assert field is not None
    placement = field.model_placement_by_id(model.model_instance_id)
    grant_cp(battle.state, player_id="owner", amount=2)
    anchor(battle)
    decisions = battle.session.lifecycle.decision_controller
    if monster:
        apply_direct_mortal_wounds_to_unit(
            state=battle.state,
            decisions=decisions,
            application_id="fixture:foetid-prior-wounds",
            source_rule_id="fixture:foetid-prior-wounds:source",
            source_context={"source_kind": "fixture_preexisting_casualties"},
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=battle.state,
                destroying_player_id="opponent",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=BattlePhase.COMMAND,
                source_step="fixture_preexisting_casualties",
            ),
            target_unit_instance_id="own:target",
            mortal_wounds=6,
            dice_manager=DiceRollManager(
                battle.state.private_rng_seed, event_log=decisions.event_log
            ),
            defender_player_id="owner",
        )
    else:
        destroy_models_with_recorded_mortal_wounds(
            state=battle.state,
            decisions=decisions,
            unit_instance_id="own:target",
            model_instance_ids=(model.model_instance_id,),
            application_id="fixture:foetid-prior-casualty",
            destroying_player_id="opponent",
        )
    start = (
        rules_unit_view_by_id(state=battle.state, unit_instance_id="own:target")
        .model_by_id(model.model_instance_id)
        .current_wounds
    )
    if monster:
        assert start < model.initial_wounds
    else:
        assert start == 0
    # The recorded prior-casualty premise precedes the choices under test.
    battle.session._initial_replay_lifecycle_payload = deepcopy(  # pyright: ignore[reportPrivateUsage]
        battle.session.lifecycle.to_payload()
    )

    for _ in range(5):
        offered = request(battle.session.advance_until_decision_or_terminal())
        if offered.decision_type == "submit_stratagem_target_proposal":
            assert proposal_from_native_request(offered).stratagem_id == "insane-bravery"
            status = battle.session.submit_parameterized_payload(
                request_id=offered.request_id,
                payload=stratagem_decline_payload(),
                result_id="foetid-resurgence:decline-insane-bravery",
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
            continue
        assert offered.decision_type == STRATAGEM_DECISION_TYPE, offered
        if any(
            source.FOETID_RESURGENCE_STRATAGEM_ID in option.option_id for option in offered.options
        ):
            break
        status = battle.session.submit_option(
            request_id=offered.request_id,
            option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id=f"{offered.request_id}:decline-other-command-stratagem",
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    else:
        raise AssertionError("Native Command phase did not offer Foetid Resurgence.")
    (option,) = tuple(
        row for row in offered.options if source.FOETID_RESURGENCE_STRATAGEM_ID in row.option_id
    )
    assert "own:target" in option.option_id
    assert all("foe:enemy" not in row.option_id for row in offered.options)
    saved = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    with pytest.raises(DecisionError):
        session.submit_option(
            request_id=offered.request_id,
            option_id=option.option_id.replace("own:target", "foe:enemy"),
            result_id="foetid-resurgence:wrong-owner",
        )
    assert session.to_persistence_payload() == saved
    status = session.submit_option(
        request_id=offered.request_id,
        option_id=option.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="foetid-resurgence:use",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    if accept and not monster:
        selection_request = request(status, "select_healing_model")
        choice = next(
            o
            for o in selection_request.options
            if o.option_id.endswith(f":model:{model.model_instance_id}")
        )
        location = request(
            session.submit_option(
                request_id=selection_request.request_id,
                option_id=choice.option_id,
                result_id="foetid-resurgence:revive",
            ),
            "submit_healing_revival_placement",
        )
        checkpoint_payload = session.to_persistence_payload()
        session = LocalGameSession.from_persistence_payload(checkpoint_payload)
        assert session.to_persistence_payload() == checkpoint_payload
        placed = session.submit_parameterized_payload(
            request_id=location.request_id,
            result_id="foetid-resurgence:placement",
            payload={
                "proposal_request_id": location.request_id,
                "proposal_kind": "healing_revival_placement",
                "unit_instance_id": placement.unit_instance_id,
                "placement_kind": "return_to_battlefield",
                "attempted_placement": validate_json_value(
                    UnitPlacement(
                        army_id=placement.army_id,
                        player_id=placement.player_id,
                        unit_instance_id=placement.unit_instance_id,
                        model_placements=(placement,),
                    ).to_payload()
                ),
            },
        )
        assert placed.status_kind is not LifecycleStatusKind.INVALID, placed.payload

    state = session.lifecycle.state
    assert state is not None
    updated = rules_unit_view_by_id(state=state, unit_instance_id="own:target").model_by_id(
        model.model_instance_id
    )
    if not accept:
        assert updated.current_wounds == start
        assert not events(session, "healing_resolved")
    elif monster:
        (resolved,) = events(session, "healing_resolved")
        effect = resolved["effect"]
        assert isinstance(effect, dict)
        amount = effect["amount"]
        assert isinstance(amount, int)
        assert 2 <= amount <= 4
        assert updated.current_wounds == min(start + amount, model.initial_wounds)
    else:
        assert updated.current_wounds == updated.initial_wounds
        if ordinary:
            target = rules_unit_view_by_id(state=state, unit_instance_id="own:target")
            assert {"BATTLELINE", "MONSTER"}.isdisjoint(target.keywords)
            (revival,) = events(session, "healing_resolved")
            effect = revival["effect"]
            assert isinstance(effect, dict)
            assert effect["amount"] == 1
            source_context = effect["source_context"]
            assert isinstance(source_context, dict)
            assert source_context["d3_result"] is None
    assert sum(
        row["command_point_cost"] == 2
        for row in events(session, "stratagem_used")
        if row["source_id"] == source.FOETID_RESURGENCE_SOURCE_ID
    ) == int(accept)
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="foetid-resurgence")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


def _complete_legion_charge(*, god: str, command_points: int = 0, monster: bool = True) -> Scene:
    definitions = _aura_component_definitions(source.LEGION_OF_EXCESS)
    charger = replace(
        selection(definitions, "000001149", "charger"),
        mustering_option_selections=(
            MusteringOptionSelection(f"000001149:daemonic-allegiance:{god}"),
        ),
    )
    if not monster:
        assert god == "slaanesh"
        charger = selection(definitions, "000001145", "charger")
    target = replace(
        selection(definitions, "000001149", "enemy"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    battle = scene(
        definitions,
        (charger,),
        (target,),
        phase=BattlePhase.CHARGE,
        detachment_id_by_faction={"chaos-daemons": source.LEGION_OF_EXCESS},
    )
    models = battle.units["own:charger"].own_models
    locate(
        battle,
        "own:charger",
        tuple(Pose.at(16.25 - index * 2.5, 18) for index in range(len(models))),
    )
    locate(battle, "foe:enemy", (Pose.at(21, 18),))
    if command_points:
        grant_cp(battle.state, player_id="owner", amount=command_points)
    anchor(battle)
    if not monster:
        destroy_models_with_recorded_mortal_wounds(
            state=battle.state,
            decisions=battle.session.lifecycle.decision_controller,
            unit_instance_id="own:charger",
            model_instance_ids=tuple(model.model_instance_id for model in models[1:]),
            application_id="fixture:cavalcade-prior-casualties",
            destroying_player_id="opponent",
        )
        battle.session._initial_replay_lifecycle_payload = deepcopy(  # pyright: ignore[reportPrivateUsage]
            battle.session.lifecycle.to_payload()
        )
    charging = request(battle.session.advance_until_decision_or_terminal())
    for _ in range(6):
        if charging.decision_type == STRATAGEM_DECISION_TYPE:
            battle.session.submit_option(
                request_id=charging.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id=f"legion:decline-window:{charging.request_id}",
            )
        elif charging.decision_type == "select_catalog_any_phase_once_per_battle_ability":
            finite_default(battle.session)
        else:
            break
        charging = request(battle.session.advance_until_decision_or_terminal())
    assert charging.decision_type == "select_charging_unit", (
        battle.state.current_battle_phase,
        charging.decision_type,
        charging.actor_id,
    )
    charge = next(
        (option for option in charging.options if option.option_id == "own:charger"), None
    )
    assert charge is not None, charging.to_payload()
    targets = request(
        battle.session.submit_option(
            request_id=charging.request_id, option_id=charge.option_id, result_id="legion:charger"
        )
    )
    for _ in range(4):
        if targets.decision_type == STRATAGEM_DECISION_TYPE:
            decline = DECLINE_STRATAGEM_WINDOW_OPTION_ID
        elif targets.decision_type == "select_dice_reroll" and not monster:
            assert isinstance(targets.payload, dict)
            permission = targets.payload["permission"]
            assert isinstance(permission, dict)
            source_id = permission["source_id"]
            assert isinstance(source_id, str)
            assert ":000001145:unholy-speed:" in source_id
            decline = "decline"
        else:
            break
        targets = request(
            battle.session.submit_option(
                request_id=targets.request_id,
                option_id=decline,
                result_id=f"legion:decline-roll-window:{targets.request_id}",
            )
        )
    assert targets.decision_type == "select_charge_targets", (
        targets.decision_type,
        [option.option_id for option in targets.options],
    )
    move = charge_targets(battle.session, ("foe:enemy",))
    assert move.decision_type == "submit_movement_proposal"
    facing = Pose.at(0, 0).facing
    enemy = battle.units["foe:enemy"].own_models[0]
    contact = models[0].geometry.base_shape().radius_at_angle(
        0, facing
    ) + enemy.geometry.base_shape().radius_at_angle(180, facing)
    dx = min(
        4.75 - contact - 1e-9, charge_roll(battle.session).movement_budget.maximum_distance_inches
    )
    finished = propose_charge(
        battle.session,
        "own:charger",
        ("foe:enemy",),
        charge_witness(battle.state, "own:charger", dx=dx),
        result_id="legion:charge",
    )
    assert finished.status_kind is not LifecycleStatusKind.INVALID, finished.payload
    return battle


@pytest.mark.parametrize("answer", ["use", "decline", None])
def test_seductive_gambit_live_charge_choice_and_exact_replay(answer: str | None) -> None:
    battle = _complete_legion_charge(god="nurgle" if answer is None else "slaanesh")
    offered = battle.session.advance_until_decision_or_terminal().decision_request
    assert offered is not None
    if answer is None:
        assert offered.decision_type != "select_move_completion_effect"
        assert not fights_first_suppressed(state=battle.state, unit_instance_id="own:charger")
        return
    assert offered.decision_type == "select_move_completion_effect"
    assert isinstance(offered.payload, dict)
    assert offered.payload["source_rule_id"] == source.SEDUCTIVE_GAMBIT_SOURCE_ID
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    result = restored.submit_option(
        request_id=offered.request_id, option_id=answer, result_id="gambit:choose"
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.payload
    state = restored.lifecycle.state
    assert state is not None
    accepted = answer == "use"
    assert fights_first_suppressed(state=state, unit_instance_id="own:charger") is accepted
    assert "own:charger" in FightsFirstRegistry.from_state(state).charged_unit_ids()
    registry = runtime_content_bundle(restored.lifecycle).runtime_modifier_registry
    for kind in ("hit", "wound"):
        permission = registry.attack_reroll_permission_context(
            AttackRerollPermissionContext(
                state=state,
                player_id="owner",
                attacking_unit_instance_id="own:charger",
                attacker_model_instance_id=battle.units["own:charger"]
                .own_models[0]
                .model_instance_id,
                target_unit_instance_id="foe:enemy",
                source_phase=BattlePhase.FIGHT,
                roll_type=f"attack_sequence.{kind}",
                timing_window=f"attack_sequence.{kind}",
            )
        )
        if accepted:
            assert permission is not None
            assert permission.permission.source_id == source.SEDUCTIVE_GAMBIT_SOURCE_ID
            condition = permission.source_payload.get(f"conditional_{kind}_reroll")
            assert condition == ({"reroll_unmodified_values": [1]} if kind == "wound" else None)
        else:
            assert permission is None
    for _ in range(8):
        activation = request(restored.advance_until_decision_or_terminal())
        if activation.decision_type == "select_fight_activation":
            break
        if activation.decision_type == "submit_movement_proposal":
            moved = submit_move(restored)
            assert moved.status_kind is not LifecycleStatusKind.INVALID, moved
        else:
            assert activation.decision_type == "select_catalog_any_phase_once_per_battle_ability"
            finite_default(restored)
    else:
        raise AssertionError("Native Fight activation did not follow Charge completion.")
    assert isinstance(activation.payload, dict)
    assert activation.payload["ordering_band"] == (
        "remaining_combats" if accepted else "fights_first"
    )
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="seductive-gambit")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("nearby", [False, True])
def test_improbable_shield_applies_to_psychic_damage_within_the_aura(nearby: bool) -> None:
    definitions = _aura_component_definitions(source.SCINTILLATING_LEGION)
    bearer = selection(definitions, "000001120", "bearer")
    recipient = replace(
        selection(definitions, "000001149", "recipient"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:tzeentch"),
        ),
    )
    enhancement = next(
        row
        for row in definitions.package.army_catalog.enhancements
        if row.enhancement_id == source.IMPROBABLE_SHIELD_ENHANCEMENT_ID
    )
    battle = scene(
        definitions,
        (bearer, recipient),
        (selection(definitions, "000001120", "enemy"),),
        phase=BattlePhase.SHOOTING,
        active="opponent",
        rng_seed_label="improbable-shield-unsaved",
        detachment_id_by_faction={"chaos-daemons": source.SCINTILLATING_LEGION},
        own_enhancement_assignments=(
            EnhancementAssignment(
                model_profile_id=bearer.model_profile_selections[0].model_profile_id,
                model_index=1,
                enhancement_id=enhancement.enhancement_id,
                target_unit_selection_id=bearer.unit_selection_id,
                source_id=enhancement.source_id,
            ),
        ),
    )
    locate(battle, "own:bearer", (Pose.at(13 if nearby else 8, 18),))
    locate(battle, "own:recipient", (Pose.at(20, 18),))
    locate(battle, "foe:enemy", (Pose.at(29, 18),))
    anchor(battle)
    decisions = battle.session.lifecycle.decision_controller
    mortal_wound = apply_direct_mortal_wounds_to_unit(
        state=battle.state,
        decisions=decisions,
        application_id="fixture:improbable-shield-ordinary-mortal",
        source_rule_id="fixture:improbable-shield-ordinary-mortal:source",
        source_context={"source_kind": "fixture_preexisting_casualties"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=battle.state,
            destroying_player_id="opponent",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.SHOOTING,
            source_step="fixture_preexisting_casualties",
        ),
        target_unit_instance_id="own:recipient",
        mortal_wounds=1,
        dice_manager=DiceRollManager(battle.state.private_rng_seed, event_log=decisions.event_log),
        defender_player_id="owner",
    )
    assert bool(mortal_wound.feel_no_pain_resolutions) is nearby
    if nearby:
        (resolution,) = mortal_wound.feel_no_pain_resolutions
        assert resolution.source is not None
        assert resolution.source.source_id == source.IMPROBABLE_SHIELD_SOURCE_ID
        assert resolution.source.threshold == 4
        assert not feel_no_pain_source_applies_to_attack(
            source=resolution.source, is_psychic_attack=False
        )
    magicks = request(
        battle.session.advance_until_decision_or_terminal(),
        "select_faction_rule_shooting_phase_start_option",
    )
    after_magicks = request(
        battle.session.submit_option(
            request_id=magicks.request_id,
            option_id=magicks.options[0].option_id,
            result_id="improbable-shield:magicks",
        )
    )
    assert after_magicks.decision_type == "select_catalog_any_phase_once_per_battle_ability"
    finite_default(battle.session)
    declaration = shooting_request(battle.session, "foe:enemy")
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    weapon = next(
        row
        for row in weapon_rows(declaration)
        if row["weapon_profile_id"] == "000001120:bolt-of-change:focused-witchfire"
    )
    status = restored.submit_parameterized_payload(
        request_id=declaration.request_id,
        result_id="improbable-shield:shoot",
        payload=shooting_payload(declaration, [weapon], ("own:recipient",)),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    finish_attacks(restored)
    shots = events(restored, "attack_sequence_step")
    assert any(shot["step"] == "damage" for shot in shots)
    assert any(source.IMPROBABLE_SHIELD_SOURCE_ID in str(row) for row in shots) is nearby, [
        row["payload"] for row in shots if row["step"] == "damage"
    ]
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="improbable-shield")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("mode", ["decline", "strength", "flux"])
def test_pyrogenesis_native_shooting_modes_spend_and_replay(mode: str) -> None:
    battle = _scene(source.FATEBORNE_NIGHTMARES, "Lord of Change", phase=BattlePhase.SHOOTING)
    initial_flux = int(mode != "decline")
    if initial_flux:
        battle.state.gain_faction_resource(
            player_id="owner",
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=initial_flux,
            source_id="fixture:prior-flux",
        )
    magicks = request(
        battle.session.advance_until_decision_or_terminal(),
        "select_faction_rule_shooting_phase_start_option",
    )
    offered = request(
        battle.session.submit_option(
            request_id=magicks.request_id,
            option_id=magicks.options[0].option_id,
            result_id="pyrogenesis:magicks",
        )
    )
    for _ in range(6):
        if any(source.PYROGENESIS_STRATAGEM_ID in option.option_id for option in offered.options):
            break
        if offered.decision_type == STRATAGEM_DECISION_TYPE:
            declined = battle.session.submit_option(
                request_id=offered.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id=f"{offered.request_id}:decline-unrelated",
            )
            assert declined.status_kind is not LifecycleStatusKind.INVALID, declined
        else:
            assert offered.decision_type == "resolve_sequencing_order"
            finite_default(battle.session)
        offered = request(battle.session.advance_until_decision_or_terminal())
    else:
        raise AssertionError("Native Shooting did not offer Pyrogenesis.")
    assert offered.decision_type == STRATAGEM_DECISION_TYPE
    legal = {
        option.option_id.rsplit(":", 1)[-1]: option
        for option in offered.options
        if source.PYROGENESIS_STRATAGEM_ID in option.option_id
    }
    assert set(legal) == ({"strength", "flux"} if initial_flux else {"strength"})
    assert all("own:subject" in option.option_id for option in legal.values())
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    if not initial_flux:
        with pytest.raises(DecisionError):
            restored.submit_option(
                request_id=offered.request_id,
                option_id=legal["strength"].option_id.removesuffix("strength") + "flux",
                result_id="pyrogenesis:unaffordable",
            )
        assert restored.to_persistence_payload() == saved
    choice = DECLINE_STRATAGEM_WINDOW_OPTION_ID if mode == "decline" else legal[mode].option_id
    result = restored.submit_option(
        request_id=offered.request_id, option_id=choice, result_id="pyrogenesis:answer"
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.payload
    state = restored.lifecycle.state
    assert state is not None
    spent = int(mode == "flux")
    assert (
        state.faction_resource_total(player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND)
        == initial_flux - spent
    )
    assert (
        state.faction_resource_total(player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND)
        == spent
    )
    assert state.command_point_total("owner") == int(mode == "decline")
    transfers = events(restored, "stratagem_faction_resource_transferred")
    assert len(transfers) == spent
    if spent:
        assert transfers[0]["source_rule_id"] == source.PYROGENESIS_SOURCE_ID
    model = battle.units["own:subject"].own_models[0]
    profile = next(
        profile
        for item in restored.lifecycle.config.army_catalog.wargear
        if item.wargear_id in model.wargear_ids
        for profile in item.weapon_profiles
        if profile.profile_id == "000001120:bolt-of-change:witchfire"
    )
    registry = runtime_content_bundle(restored.lifecycle).runtime_modifier_registry
    attack = WeaponProfileModifierContext(
        state=state,
        source_phase=BattlePhase.SHOOTING,
        attacking_unit_instance_id="own:subject",
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id="foe:enemy",
        weapon_profile=profile,
    )
    modified = registry.modified_weapon_profile(attack)
    before = registry.modified_weapon_profile(replace(attack, state=battle.state))
    assert modified.strength.final == before.strength.final + (
        0 if mode == "decline" else 2 + spent
    )
    assert modified.armor_penetration.final == before.armor_penetration.final - spent
    assert (source.PYROGENESIS_SOURCE_ID in modified.source_ids) is (mode != "decline")
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="pyrogenesis")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("target_kind", ["monster", "pair", "decline"])
def test_archagonists_targets_one_monster_or_two_unselected_non_monsters(target_kind: str) -> None:
    definitions = _aura_component_definitions(source.LEGION_OF_EXCESS)
    prince = replace(
        selection(definitions, "000001149", "monster"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:slaanesh"),
        ),
    )
    battle = scene(
        definitions,
        (
            prince,
            selection(definitions, "000001145", "first"),
            selection(definitions, "000001145", "second"),
            selection(definitions, "000001132", "wrong-god"),
        ),
        (selection(definitions, "000001132", "enemy"),),
        phase=BattlePhase.FIGHT,
        detachment_id_by_faction={"chaos-daemons": source.LEGION_OF_EXCESS},
    )
    locate(battle, "own:monster", (Pose.at(12, 18),))
    locate(
        battle,
        "foe:enemy",
        tuple(
            Pose.at(14.5 + 1.5 * (index % 3), 17 + 1.5 * (index // 3))
            for index, _ in enumerate(battle.units["foe:enemy"].own_models)
        ),
    )
    grant_cp(battle.state, player_id="owner", amount=2)
    checkpoint(battle.state, FightPhaseStepKind.FIGHT, engaged_ids=("own:monster", "foe:enemy"))
    anchor(battle)
    offered = request(battle.session.advance_until_decision_or_terminal())
    if offered.decision_type == "select_catalog_any_phase_once_per_battle_ability":
        finite_default(battle.session)
        offered = request(battle.session.advance_until_decision_or_terminal())
    assert offered.decision_type == STRATAGEM_DECISION_TYPE
    choices = tuple(
        option for option in offered.options if source.ARCHAGONISTS_STRATAGEM_ID in option.option_id
    )
    assert choices
    assert all(
        "wrong-god" not in option.option_id
        and ("own:monster" not in option.option_id or ":effect:" not in option.option_id)
        for option in choices
    )
    chosen = DECLINE_STRATAGEM_WINDOW_OPTION_ID
    expected_targets: set[str] = set()
    if target_kind == "monster":
        chosen = next(option.option_id for option in choices if "own:monster" in option.option_id)
        expected_targets = {"own:monster"}
    if target_kind == "pair":
        expected_targets = {"own:first", "own:second"}
        chosen = next(
            option.option_id
            for option in choices
            if all(target in option.option_id for target in expected_targets)
        )
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    status = restored.submit_option(
        request_id=offered.request_id, option_id=chosen, result_id="archagonists:choice"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    state = restored.lifecycle.state
    assert state is not None
    records = tuple(
        row
        for row in state.stratagem_use_records_for_player("owner")
        if row.stratagem_id == source.ARCHAGONISTS_STRATAGEM_ID
    )
    assert len(records) == int(bool(expected_targets))
    if records:
        assert set(records[0].targeted_unit_instance_ids) == expected_targets
        assert set(records[0].affected_unit_instance_ids) == expected_targets
    registry = runtime_content_bundle(restored.lifecycle).runtime_modifier_registry
    for unit_id in ("own:monster", "own:first", "own:second", "own:wrong-god"):
        model = battle.units[unit_id].own_models[0]
        melee = next(
            profile
            for item in definitions.package.army_catalog.wargear
            if item.wargear_id in model.wargear_ids
            for profile in item.weapon_profiles
            if profile.range_profile.kind is RangeProfileKind.MELEE
        )
        terms = registry.wound_roll_modifiers(
            WoundRollModifierContext(
                state=state,
                source_phase=BattlePhase.FIGHT,
                attacking_unit_instance_id=unit_id,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id="foe:enemy",
                weapon_profile=melee,
                strength=4,
                toughness=5,
            )
        )
        assert sum(
            term.operand
            for term in terms
            if term.source_id
            == f"{source.OFFICIAL_PACK_SOURCE_ID}:p130:stratagem:{source.ARCHAGONISTS_STRATAGEM_ID}"
        ) == int(unit_id in expected_targets)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="archagonists")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("monster", "accept"),
    [(True, False), (True, True), (False, True)],
    ids=["monster-decline", "monster-six-dice", "seeker-one-die"],
)
def test_cavalcade_of_blades_uses_native_charge_engagement(monster: bool, accept: bool) -> None:
    battle = _complete_legion_charge(god="slaanesh", command_points=1, monster=monster)
    for _ in range(5):
        offered = request(battle.session.advance_until_decision_or_terminal())
        if offered.decision_type == STRATAGEM_DECISION_TYPE:
            choices = tuple(
                option
                for option in offered.options
                if source.CAVALCADE_OF_BLADES_STRATAGEM_ID in option.option_id
            )
            if choices:
                (choice,) = choices
                break
            assert any("crushing-impact" in option.option_id for option in offered.options)
            battle.session.submit_option(
                request_id=offered.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id="cavalcade:decline-crushing-impact",
            )
            continue
        assert offered.decision_type in {
            "resolve_sequencing_order",
            "select_move_completion_effect",
        }, offered.decision_type
        finite_default(battle.session)
    else:
        raise AssertionError("Cavalcade of Blades did not reach its source Charge window.")
    assert "own:charger" in choice.option_id
    assert "foe:enemy" in choice.option_id
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    with pytest.raises(DecisionError):
        restored.submit_option(
            request_id=offered.request_id,
            option_id=choice.option_id.replace("foe:enemy", "own:charger"),
            result_id="cavalcade:invalid-enemy",
        )
    assert restored.to_persistence_payload() == saved
    status = restored.submit_option(
        request_id=offered.request_id,
        option_id=choice.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="cavalcade:answer",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    state = restored.lifecycle.state
    assert state is not None
    results = events(restored, "cavalcade_of_blades_resolved")
    if accept:
        (result,) = results
        roll = result["roll"]
        assert isinstance(roll, dict)
        faces = DiceRollState.from_payload(cast(DiceRollStatePayload, roll)).current_values
        assert len(faces) == (6 if monster else 1)
        if monster:
            assert result["mortal_wounds"]
        else:
            survivor = battle.units["own:charger"].own_models[0].model_instance_id
            assert result["engaged_model_instance_ids"] == [survivor]
        assert result["mortal_wounds"] == sum(value >= 4 for value in faces)
        assert isinstance(result["application"], dict) == bool(result["mortal_wounds"])
    else:
        assert not results
    assert state.command_point_total("owner") == int(not accept)
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="cavalcade-of-blades")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("mode", ["retreat", "flux_single", "flux_pair", "decline", "unfunded"])
def test_delirium_unmade_live_fight_end_moves_canonical_units_to_reserves(mode: str) -> None:
    definitions = _aura_component_definitions(source.SCINTILLATING_LEGION)

    def prince(suffix: str, god: str) -> UnitMusterSelection:
        return replace(
            selection(definitions, "000001149", suffix),
            mustering_option_selections=(
                MusteringOptionSelection(f"000001149:daemonic-allegiance:{god}"),
            ),
        )

    battle = scene(
        definitions,
        (prince("retreat", "tzeentch"), prince("engaged", "tzeentch"), prince("wrong", "nurgle")),
        (prince("enemy", "nurgle"),),
        phase=BattlePhase.FIGHT,
        active="opponent",
        detachment_id_by_faction={"chaos-daemons": source.SCINTILLATING_LEGION},
    )
    for unit_id, x, y in (
        ("own:retreat", 12, 10),
        ("own:engaged", 16, 18),
        ("own:wrong", 23, 8),
        ("foe:enemy", 18.5, 18),
    ):
        locate(battle, unit_id, (Pose.at(x, y),))
    grant_cp(battle.state, player_id="owner", amount=1)
    starting_flux = int(mode != "unfunded")
    if starting_flux:
        granted = battle.state.gain_faction_resource(
            player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND, amount=1, source_id="scene"
        )
        assert granted is not None
    checkpoint(battle.state, FightPhaseStepKind.END, engaged_ids=())
    anchor(battle)
    for _ in range(5):
        offered = request(battle.session.advance_until_decision_or_terminal())
        if offered.decision_type == STRATAGEM_DECISION_TYPE:
            break
        assert offered.decision_type in {
            "resolve_sequencing_order",
            "select_catalog_any_phase_once_per_battle_ability",
        }, offered.decision_type
        finite_default(battle.session)
    else:
        raise AssertionError("Delirium Unmade did not reach the opponent's Fight-end window.")
    assert offered.actor_id == "owner"
    choices = tuple(
        option.option_id
        for option in offered.options
        if source.DELIRIUM_UNMADE_STRATAGEM_ID in option.option_id
    )
    assert choices
    assert all("own:wrong" not in option and "foe:enemy" not in option for option in choices)
    (standard,) = (option for option in choices if option.endswith("effect_mode:retreat"))
    assert "target:own:retreat" in standard
    assert sum("effect_mode:flux" in option for option in choices) == 4 * starting_flux
    chosen = DECLINE_STRATAGEM_WINDOW_OPTION_ID
    targets: tuple[str, ...] = ()
    if mode == "retreat":
        chosen, targets = standard, ("own:retreat",)
    elif mode == "flux_single":
        chosen = next(
            option for option in choices if option.endswith("own:engaged:effect:effect_mode:flux")
        )
        targets = ("own:engaged",)
    elif mode == "flux_pair":
        chosen = next(
            option
            for option in choices
            if "own:engaged" in option and option.endswith("companion:own:retreat")
        )
        targets = ("own:engaged", "own:retreat")
    saved = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    with pytest.raises(DecisionError):
        session.submit_option(
            request_id=offered.request_id,
            option_id=standard.replace("own:retreat", "own:engaged"),
            result_id="delirium:invalid-engaged-standard",
        )
    assert session.to_persistence_payload() == saved
    status = session.submit_option(
        request_id=offered.request_id, option_id=chosen, result_id="delirium:use"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert state.command_point_total("owner") == int(not targets)
    spent = int(mode in {"flux_single", "flux_pair"})
    transfers = events(session, "stratagem_faction_resource_transferred")
    assert len(transfers) == spent
    if spent:
        (transfer,) = transfers
        assert transfer["source_rule_id"] == source.DELIRIUM_UNMADE_SOURCE_ID
        for key, actor in (("spend", "owner"), ("gain", "opponent")):
            transaction = transfer[key]
            assert isinstance(transaction, dict)
            assert transaction["player_id"] == actor
            assert transaction["applied_amount"] == 1
    # The submission pauses in Command-start sequencing. Flux is gained later in Command abilities.
    assert state.current_battle_phase is BattlePhase.COMMAND
    assert not events(session, "faction_resource_gained")
    assert (
        state.faction_resource_total(player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND)
        == starting_flux - spent
    )
    assert (
        state.faction_resource_total(player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND)
        == spent
    )
    for unit_id in ("own:retreat", "own:engaged", "own:wrong"):
        if unit_id in targets:
            reserve = state.reserve_state_for_unit(unit_id)
            assert reserve is not None
            assert reserve.reserve_kind.value == "strategic_reserves"
            assert reserve.status.value == "in_reserves"
        else:
            assert state.battlefield_state.is_unit_placed(unit_id)
    for _ in range(16):
        next_status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.current_battle_phase is BattlePhase.MOVEMENT:
            break
        decision = request(next_status)
        if decision.decision_type == STRATAGEM_DECISION_TYPE:
            session.submit_option(
                request_id=decision.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id=f"{decision.request_id}:delirium-command-decline",
            )
        else:
            assert decision.decision_type in {
                "resolve_sequencing_order",
                "select_catalog_any_phase_once_per_battle_ability",
            }, decision.to_payload()
            finite_default(session)
    else:
        raise AssertionError("Delirium Unmade follow-up Command phase did not complete.")
    command_gains = events(session, "faction_resource_gained")
    assert [row["source_rule_id"] for row in command_gains] == [
        source.FATES_IN_FLUX_SOURCE_ID
    ] * spent
    assert (
        state.faction_resource_total(player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND)
        == starting_flux
    )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="delirium-unmade")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("phase", "isolated", "accept"),
    [
        (BattlePhase.MOVEMENT, True, True),
        (BattlePhase.MOVEMENT, True, False),
        (BattlePhase.MOVEMENT, False, False),
        (BattlePhase.CHARGE, True, True),
        (BattlePhase.CHARGE, False, False),
    ],
)
def test_avatar_of_perfection_phase_start_scope_and_native_rerolls(
    phase: BattlePhase, isolated: bool, accept: bool
) -> None:
    definitions = _aura_component_definitions(source.LEGION_OF_EXCESS)

    def prince(suffix: str) -> UnitMusterSelection:
        return replace(
            selection(definitions, "000001149", suffix),
            mustering_option_selections=(
                MusteringOptionSelection("000001149:daemonic-allegiance:slaanesh"),
            ),
        )

    bearer = prince("bearer")
    enhancement = next(
        row
        for row in definitions.package.army_catalog.enhancements
        if row.enhancement_id == source.AVATAR_OF_PERFECTION_ENHANCEMENT_ID
    )
    battle = scene(
        definitions,
        (bearer, selection(definitions, "000001145", "neighbor")),
        (prince("enemy"),),
        phase=phase,
        detachment_id_by_faction={"chaos-daemons": source.LEGION_OF_EXCESS},
        own_enhancement_assignments=(
            EnhancementAssignment(
                model_profile_id=bearer.model_profile_selections[0].model_profile_id,
                model_index=1,
                enhancement_id=enhancement.enhancement_id,
                target_unit_selection_id=bearer.unit_selection_id,
                source_id=enhancement.source_id,
            ),
        ),
    )
    locate(battle, "own:bearer", (Pose.at(16.25, 18),))
    locate(
        battle,
        "own:neighbor",
        tuple(
            Pose.at(8.5 - 1.5 * (index // 3), (28 if isolated else 18) + 1.5 * (index % 3))
            for index, _model in enumerate(battle.units["own:neighbor"].own_models)
        ),
    )
    locate(battle, "foe:enemy", (Pose.at(21, 18),))
    anchor(battle)
    session = battle.session
    phase_start_choices: list[tuple[str, str]] = []
    for _ in range(8):
        offered_unit = request(session.advance_until_decision_or_terminal())
        phase_start_choices.append((offered_unit.decision_type, offered_unit.request_id))
        if offered_unit.decision_type not in {
            "resolve_sequencing_order",
            "select_catalog_any_phase_once_per_battle_ability",
            "select_core_ability_instance",
        }:
            break
        finite_default(session)
    else:
        raise AssertionError(
            ("Avatar of Perfection did not reach its phase body", phase_start_choices)
        )
    assert offered_unit.decision_type == (
        "select_movement_unit" if phase is BattlePhase.MOVEMENT else "select_charging_unit"
    )
    for unit_id in ("own:bearer", "own:neighbor"):
        model = battle.units[unit_id].own_models[0]
        for kind in (
            ModifierIgnoreKind.MOVEMENT_CHARACTERISTIC,
            ModifierIgnoreKind.ADVANCE_ROLL,
            ModifierIgnoreKind.CHARGE_ROLL,
            ModifierIgnoreKind.WOUND_ROLL,
        ):
            matches = modifier_ignore_permissions_for_subject(
                state=battle.state,
                ability_index=AbilityCatalogIndex.from_records(()),
                unit_instance_id=unit_id,
                kind=kind,
                model_instance_id=model.model_instance_id,
            )
            assert any(
                row.source_id == source.AVATAR_OF_PERFECTION_SOURCE_ID for row in matches
            ) is (
                isolated and unit_id == "own:bearer" and kind is not ModifierIgnoreKind.WOUND_ROLL
            )
    offered = request(
        session.submit_option(
            request_id=offered_unit.request_id,
            option_id="own:bearer",
            result_id="avatar:unit",
        )
    )
    if phase is BattlePhase.MOVEMENT:
        assert offered.decision_type == "select_movement_action"
        offered = request(
            session.submit_option(
                request_id=offered.request_id, option_id="advance", result_id="avatar:advance"
            )
        )
    if not isolated:
        assert offered.decision_type == (
            "submit_movement_proposal" if phase is BattlePhase.MOVEMENT else "select_charge_targets"
        )
        return
    for _ in range(4):
        if offered.decision_type != "select_modifier_ignores":
            break
        finite_default(session)
        offered = request(session.advance_until_decision_or_terminal())
    assert offered.decision_type == "select_dice_reroll", (
        offered.decision_type,
        [option.option_id for option in offered.options],
    )
    assert isinstance(offered.payload, dict)
    permission = offered.payload["permission"]
    assert isinstance(permission, dict)
    assert source.AVATAR_OF_PERFECTION_SOURCE_ID in str(permission["source_id"])
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    with pytest.raises(DecisionError):
        restored.submit_option(
            request_id=offered.request_id, option_id="reroll:9", result_id="avatar:invalid-die"
        )
    assert restored.to_persistence_payload() == saved
    option = next(
        option.option_id for option in offered.options if option.option_id.startswith("reroll:")
    )
    status = restored.submit_option(
        request_id=offered.request_id,
        option_id=option if accept else "decline",
        result_id="avatar:reroll",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    assert len(events(restored, "dice_reroll_resolved")) == int(accept)
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="avatar-of-perfection")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("accept", [False, True])
def test_seeping_virulence_native_fight_window_and_critical_hit_threshold(accept: bool) -> None:
    definitions = _aura_component_definitions(source.PLAGUE_LEGION)
    unit = selection(definitions, "000001132", "dripping")
    battle = scene(
        definitions,
        (unit, selection(definitions, "000001145", "wrong-god")),
        (selection(definitions, "000001120", "enemy"),),
        phase=BattlePhase.FIGHT,
        detachment_id_by_faction={"chaos-daemons": source.PLAGUE_LEGION},
    )
    subject = battle.units["own:dripping"]
    locate(
        battle,
        "own:dripping",
        tuple(
            Pose.at(13.5 + 1.6 * (index // 3), 18 + 1.6 * (index % 3))
            for index, _model in enumerate(subject.own_models)
        ),
    )
    locate(battle, "foe:enemy", (Pose.at(11, 18),))
    checkpoint(battle.state, FightPhaseStepKind.FIGHT, engaged_ids=("own:dripping", "foe:enemy"))
    grant_cp(battle.state, player_id="owner", amount=1)
    anchor(battle)
    for _ in range(5):
        offered = request(battle.session.advance_until_decision_or_terminal())
        if offered.decision_type == STRATAGEM_DECISION_TYPE:
            break
        assert offered.decision_type in {
            "select_catalog_any_phase_once_per_battle_ability",
            "select_core_ability_instance",
        }
        finite_default(battle.session)
    else:
        raise AssertionError("Seeping Virulence did not reach preselection in Fight.")
    rule = source.SEEPING_VIRULENCE
    (choice,) = (option for option in offered.options if rule.stratagem_id in option.option_id)
    assert "own:dripping" in choice.option_id
    saved = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    with pytest.raises(DecisionError):
        session.submit_option(
            request_id=offered.request_id,
            option_id=choice.option_id.replace("own:dripping", "own:wrong-god"),
            result_id="virulence:invalid",
        )
    assert session.to_persistence_payload() == saved
    outcome = session.submit_option(
        request_id=offered.request_id,
        option_id=choice.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="virulence:use",
    )
    assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome.payload
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(not accept)
    model = subject.own_models[0]
    profile = next(
        profile
        for item in definitions.package.army_catalog.wargear
        if item.wargear_id in model.wargear_ids
        for profile in item.weapon_profiles
        if profile.range_profile.kind is RangeProfileKind.MELEE
    )
    effect = resolve_hit_thresholds(
        HitRollMinimumUnmodifiedSuccessContext(
            state=state,
            source_phase=BattlePhase.FIGHT,
            attacking_unit_instance_id=subject.unit_instance_id,
            attacker_model_instance_id=model.model_instance_id,
            target_unit_instance_id="foe:enemy",
            weapon_profile=profile,
            targeting_rule_ids=(),
            current_minimum_unmodified_success=2,
        )
    )
    assert effect.critical_threshold == (5 if accept else 6)
    assert classify_hit_roll(
        unmodified_roll=5,
        final_roll=2,
        target_number=4,
        thresholds=effect,
        unmodified_success_threshold_active=False,
    ) == (accept, accept)
    assert classify_hit_roll(
        unmodified_roll=4,
        final_roll=4,
        target_number=4,
        thresholds=effect,
        unmodified_success_threshold_active=False,
    ) == (True, False)
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="seeping-virulence")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("phase", "active", "mode"),
    [
        (BattlePhase.SHOOTING, "owner", "both"),
        (BattlePhase.CHARGE, "opponent", "no_mans_land"),
        (BattlePhase.CHARGE, "owner", "decline"),
    ],
)
def test_impossible_eclipse_live_phase_opportunity_restore_and_replay(
    phase: BattlePhase, active: str, mode: str
) -> None:
    definitions = _aura_component_definitions(source.SCINTILLATING_LEGION)
    battle = scene(
        definitions,
        (selection(definitions, "000001120", "caster"),),
        (selection(definitions, "000001120", "enemy"),),
        phase=phase,
        active=active,
        detachment_id_by_faction={"chaos-daemons": source.SCINTILLATING_LEGION},
    )
    locate(battle, "own:caster", (Pose.at(13, 16),))
    locate(battle, "foe:enemy", (Pose.at(20, 16),))
    grant_cp(battle.state, player_id="owner", amount=1)
    funded = int(mode == "both")
    if funded:
        battle.state.gain_faction_resource(
            player_id="owner",
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=funded,
            source_id="eclipse:fixture-flux",
        )
    original = set(shadow_regions_for_player(state=battle.state, player_id="owner"))
    anchor(battle, physical=True)
    for _ in range(8):
        offered = request(battle.session.advance_until_decision_or_terminal())
        choices = {
            option.option_id.rsplit(":", 1)[-1]: option.option_id
            for option in offered.options
            if source.IMPOSSIBLE_ECLIPSE_STRATAGEM_ID in option.option_id
        }
        if choices:
            break
        if offered.decision_type == STRATAGEM_DECISION_TYPE:
            battle.session.submit_option(
                request_id=offered.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id=f"{offered.request_id}:eclipse-decline-unrelated",
            )
            continue
        assert offered.decision_type in {
            "resolve_sequencing_order",
            "select_faction_rule_shooting_phase_start_option",
            "select_catalog_any_phase_once_per_battle_ability",
            "select_core_ability_instance",
        }, offered.decision_type
        finite_default(battle.session)
    else:
        raise AssertionError("Impossible Eclipse did not reach its native phase opportunity.")
    assert offered.actor_id == "owner"
    assert "no_mans_land" in choices
    assert "opponent_deployment_zone" in choices
    assert ("both" in choices) == bool(funded)
    assert all("own:caster" in option for option in choices.values())
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    with pytest.raises(DecisionError):
        restored.submit_option(
            request_id=offered.request_id,
            option_id=choices["no_mans_land"].replace("own:caster", "foe:enemy"),
            result_id="eclipse:illegal-target",
        )
    assert restored.to_persistence_payload() == saved
    choice = DECLINE_STRATAGEM_WINDOW_OPTION_ID if mode == "decline" else choices[mode]
    status = restored.submit_option(
        request_id=offered.request_id,
        option_id=choice,
        result_id="eclipse:answer",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    state = restored.lifecycle.state
    assert state is not None
    assert state.current_battle_phase is phase
    added: set[ShadowRegion] = set()
    if mode != "decline":
        added.add(ShadowRegion.NO_MANS_LAND)
    if mode == "both":
        added.add(ShadowRegion.OPPONENT_DEPLOYMENT_ZONE)
    assert set(shadow_regions_for_player(state=state, player_id="owner")) == original | added
    assert state.command_point_total("owner") == int(mode == "decline")
    assert (
        state.faction_resource_total(player_id="owner", resource_kind=source.FLUX_RESOURCE_KIND)
        == 0
    )
    assert (
        state.faction_resource_total(player_id="opponent", resource_kind=source.FLUX_RESOURCE_KIND)
        == funded
    )
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="impossible-eclipse")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()
    if mode == "both":
        decisions = restored.lifecycle.decision_controller
        historical = historical_battle_shock_context_for_unit(
            state=state,
            decisions=decisions,
            unit_instance_id="foe:enemy",
            active_player_id=active,
            phase=phase,
            reason=BattleShockTestReason.FORCED_BY_STRATAGEM,
        )
        (use_index,) = tuple(
            index
            for index, event in enumerate(historical.event_records)
            if event.event_type == "stratagem_used"
            and isinstance(event.payload, dict)
            and event.payload.get("stratagem_id") == source.IMPOSSIBLE_ECLIPSE_STRATAGEM_ID
        )
        assert impossible_eclipse.historical_regions(historical, "owner") == {
            "no_mans_land",
            "opponent_deployment_zone",
        }
        earlier = replace(historical, boundary_event_index=use_index)
        assert not impossible_eclipse.historical_regions(earlier, "owner")
        assert not impossible_eclipse.historical_regions(historical, "opponent")


def _command_rule_battle_shock_results(
    session: LocalGameSession, source_id: str
) -> tuple[BattleShockResult, ...]:
    records = session.lifecycle.decision_controller.event_log.records
    results: list[BattleShockResult] = []
    for row in events(session, "battle_shock_test_resolved"):
        result = BattleShockResult.from_payload(
            cast(BattleShockResultPayload, row["battle_shock_result"])
        )
        batch = batch_for_resolved_test(records, result)
        if batch is not None and batch.source_id == source_id:
            results.append(result)
    return tuple(results)


@pytest.mark.parametrize("accept", [True, False])
def test_plague_of_woes_follows_its_miasma_result_and_replays(accept: bool) -> None:
    battle = _scene(
        source.ROT_AND_RENEWAL,
        "Rotigus",
        phase=BattlePhase.COMMAND,
        fight_actor="opponent",
        miasma_distance_fixture=25,
        woes_fixture=True,
        starting_cp=0,
    )
    assert battle.state.command_point_total("owner") == 0
    # A distant enemy takes the ordinary test without qualifying as a Miasma target.
    far = battle.units["foe:far"].own_models[0]
    damage = far.current_wounds - (far.initial_wounds - 1) // 2
    decisions = battle.session.lifecycle.decision_controller
    receipt = apply_direct_mortal_wounds_to_unit(
        state=battle.state,
        decisions=decisions,
        application_id="fixture:woes-prior-wounds",
        source_rule_id="fixture:woes-prior-wounds:source",
        source_context={"source_kind": "fixture_preexisting_damage"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=battle.state,
            destroying_player_id="owner",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.COMMAND,
            source_step="fixture_preexisting_damage",
        ),
        target_unit_instance_id="foe:far",
        mortal_wounds=damage,
        dice_manager=DiceRollManager(battle.state.private_rng_seed, event_log=decisions.event_log),
        defender_player_id="opponent",
    )
    assert sum(row.wounds_lost for row in receipt.applications) == damage
    for _ in range(6):
        initial = request(battle.session.advance_until_decision_or_terminal())
        if initial.decision_type == "submit_stratagem_target_proposal":
            assert proposal_from_native_request(initial).stratagem_id == "insane-bravery"
            status = battle.session.submit_parameterized_payload(
                request_id=initial.request_id,
                payload=stratagem_decline_payload(),
                result_id=f"{initial.request_id}:woes-decline-insane-bravery",
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
        elif initial.decision_type == STRATAGEM_DECISION_TYPE:
            if any(source.PLAGUE_OF_WOES_STRATAGEM_ID in row.option_id for row in initial.options):
                break
            battle.session.submit_option(
                request_id=initial.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id=f"{initial.request_id}:woes-decline-unrelated",
            )
        else:
            finite_default(battle.session)
    else:
        raise AssertionError("Plague of Woes did not follow the ordinary Command test.")
    assert initial.actor_id == "owner"
    assert initial.decision_type == STRATAGEM_DECISION_TYPE
    (use,) = (
        option
        for option in initial.options
        if source.PLAGUE_OF_WOES_STRATAGEM_ID in option.option_id
    )
    assert "own:subject" in use.option_id
    assert battle.state.command_point_total("owner") == 1
    assert len(events(battle.session, "command_points_gained")) == 2
    (ordinary,) = events(battle.session, "battle_shock_step_completed")
    assert ordinary["battle_shock_test_count"] == 1
    assert not _command_rule_battle_shock_results(
        battle.session, source.MELANCHOLIC_MIASMA_SOURCE_ID
    )
    initial_save = battle.session.to_persistence_payload()
    with pytest.raises(DecisionError, match="option"):
        battle.session.submit_option(
            request_id=initial.request_id,
            option_id=use.option_id.replace("own:subject", "own:wrong-keyword"),
            result_id="woes:illegal-source",
        )
    assert battle.session.to_persistence_payload() == initial_save
    restored = LocalGameSession.from_persistence_payload(initial_save)
    restored.submit_option(
        request_id=initial.request_id,
        option_id=use.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="woes:opportunity",
    )
    first = restored.advance_until_decision_or_terminal().decision_request
    assert first is not None
    assert first.actor_id == "owner"
    assert first.decision_type == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
    assert {option.option_id for option in first.options} == {
        "chaos_daemons:melancholic_miasma:foe:enemy",
        "chaos_daemons:melancholic_miasma:foe:other",
    }
    restored.submit_option(
        request_id=first.request_id,
        option_id="chaos_daemons:melancholic_miasma:foe:enemy",
        result_id="woes:first-target",
    )
    follow_up = restored.advance_until_decision_or_terminal().decision_request
    (original,) = _command_rule_battle_shock_results(restored, source.MELANCHOLIC_MIASMA_SOURCE_ID)
    assert original.request.unit_instance_id == "foe:enemy"
    assert original.request.player_id == "opponent"
    assert original.request.reason is BattleShockTestReason.FORCED_BY_ARMY_RULE
    state = restored.lifecycle.state
    assert state is not None
    matching_uses = [
        entry
        for entry in state.stratagem_use_records
        if entry.source_id == source.PLAGUE_OF_WOES_SOURCE_ID
    ]
    if not accept:
        assert not matching_uses
        assert not any(
            "chaos_daemons:plague_of_woes" in option.option_id
            for option in (() if follow_up is None else follow_up.options)
        )
    else:
        (record,) = matching_uses
        assert record.command_point_cost == 1
        assert record.active_player_id == "opponent"
        assert follow_up is not None
        assert follow_up.actor_id == "owner"
        assert follow_up.decision_type == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
        assert follow_up.payload == {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "phase": "command",
            "active_player_id": "opponent",
            "actor_may_be_non_active": True,
            "player_id": "owner",
            "faction_id": "chaos-daemons",
            "source_rule_id": source.PLAGUE_OF_WOES_SOURCE_ID,
            CHOICE_HOOK_ID_FIELD: "chaos_daemons:plague_of_woes",
            "stratagem_use_id": record.use_id,
            "source_unit_instance_id": "own:subject",
            "prior_miasma_result_id": original.result_id,
        }
        (option,) = follow_up.options
        assert option.option_id == "chaos_daemons:plague_of_woes:foe:other"
        pending_save = restored.to_persistence_payload()
        with pytest.raises(DecisionError, match="option"):
            restored.submit_option(
                request_id=follow_up.request_id,
                option_id="chaos_daemons:plague_of_woes:foe:enemy",
                result_id="woes:cannot-repeat-target",
            )
        assert restored.to_persistence_payload() == pending_save
        restored = LocalGameSession.from_persistence_payload(pending_save)
        assert restored.to_persistence_payload() == pending_save
        restored.submit_option(
            request_id=follow_up.request_id,
            option_id=option.option_id,
            result_id="woes:follow-up-target",
        )
        assert _command_rule_battle_shock_results(
            restored, source.MELANCHOLIC_MIASMA_SOURCE_ID
        ) == (original,)
        (triggered,) = _command_rule_battle_shock_results(restored, source.PLAGUE_OF_WOES_SOURCE_ID)
        assert triggered.request.unit_instance_id == "foe:other"
        assert triggered.request.player_id == "opponent"
        assert triggered.request.reason is BattleShockTestReason.FORCED_BY_STRATAGEM
        terror = tuple(
            modifier
            for modifier in triggered.modified_roll.modifiers
            if ":daemonic-terror:" in modifier.modifier_id
        )
        (owner_terror,) = terror
        assert owner_terror.modifier_id.endswith(":owner")
        assert owner_terror.operand == -1
        assert triggered.passed == (triggered.total >= triggered.leadership_target)
    completed = restored.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(completed).to_persistence_payload() == completed
    )
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="plague-of-woes")).run()
    assert replay.reproduced_exactly, replay.to_payload()


def test_plague_legion_command_targets_measure_elevation() -> None:
    definitions = _aura_component_definitions(source.PLAGUE_LEGION)
    datasheets = {row.name: row.datasheet_id for row in definitions.package.army_catalog.datasheets}
    prince = replace(
        selection(definitions, datasheets["Daemon Prince of Chaos"], "prince"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    mission = upper_floor_config(player="player-a").mission_setup
    assert mission is not None
    battle = scene(
        definitions,
        (prince,),
        (
            selection(definitions, datasheets["Bloodthirster"], "near"),
            selection(definitions, datasheets["Plaguebearers"], "edge"),
        ),
        phase=BattlePhase.COMMAND,
        active="opponent",
        terrain_features=mission.terrain_features,
        detachment_id_by_faction={"chaos-daemons": source.PLAGUE_LEGION},
    )
    locate(battle, "own:prince", (Pose.at(13, 13, 3),))
    locate(battle, "foe:near", (Pose.at(7.5, 12.5, 3),))
    locate(
        battle,
        "foe:edge",
        tuple(
            Pose.at(23.79 + 1.5 * (index % 3), 13 + 1.5 * (index // 3))
            for index, _model in enumerate(battle.units["foe:edge"].own_models)
        ),
    )
    (bearer,) = placed_alive_geometry_models_for_rules_unit(
        state=battle.state, unit_instance_id="own:prince"
    )
    (near,) = placed_alive_geometry_models_for_rules_unit(
        state=battle.state, unit_instance_id="foe:near"
    )
    edge_models = placed_alive_geometry_models_for_rules_unit(
        state=battle.state, unit_instance_id="foe:edge"
    )
    assert DistanceMeasurementContext.from_models(bearer, near).closest_distance_inches() < 9
    edge_distance = min(
        DistanceMeasurementContext.from_models(bearer, model).closest_distance_inches()
        for model in edge_models
    )
    assert abs(edge_distance - 9.0914) <= 0.01
    anchor(battle)

    session = battle.session
    woes_accepted = False
    for _ in range(6):
        offered = request(session.advance_until_decision_or_terminal())
        if (
            offered.decision_type == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
            and offered.actor_id == "owner"
        ):
            break
        if offered.decision_type == STRATAGEM_DECISION_TYPE:
            woes = [
                option.option_id
                for option in offered.options
                if source.PLAGUE_OF_WOES_STRATAGEM_ID in option.option_id
            ]
            choice = DECLINE_STRATAGEM_WINDOW_OPTION_ID
            if woes:
                assert not woes_accepted
                assert offered.actor_id == "owner"
                (choice,) = woes
                assert "own:prince" in choice
                woes_accepted = True
            session.submit_option(
                request_id=offered.request_id,
                option_id=choice,
                result_id=f"{offered.request_id}:elevated-woes",
            )
        else:
            finite_default(session)
    else:
        raise AssertionError("The same-height enemy never reached the Command target choice.")

    assert woes_accepted
    assert offered.actor_id == "owner"
    (only_legal_target,) = offered.options
    assert only_legal_target.option_id == "chaos_daemons:melancholic_miasma:foe:near"
    session.submit_option(
        request_id=offered.request_id,
        option_id=only_legal_target.option_id,
        result_id="miasma:elevated-valid-target",
    )
    (owned_test,) = (
        test
        for test in _command_rule_battle_shock_results(session, source.MELANCHOLIC_MIASMA_SOURCE_ID)
        if test.request.player_id == "opponent"
    )
    assert owned_test.request.unit_instance_id == "foe:near"
    after = _advance_past_optional_command_stratagems(session)
    assert after.decision_request is None or after.decision_request.decision_type != (
        SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
    )
    assert not _command_rule_battle_shock_results(session, source.PLAGUE_OF_WOES_SOURCE_ID)
    saved = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved


@pytest.mark.parametrize("mode", ["accept", "decline", "unengaged"])
def test_ficklefire_changes_native_engagement_gate_and_replays(mode: str) -> None:
    battle = _scene(
        source.FATEBORNE_NIGHTMARES,
        "Lord of Change",
        phase=BattlePhase.SHOOTING,
        rng_seed_label="ficklefire-engaged-casualty",
        shooting_enemy_x=22.0 if mode == "unengaged" else 18.5,
    )
    if mode == "accept":
        enemy = battle.units["foe:enemy"].own_models[0]
        decisions = battle.session.lifecycle.decision_controller
        prior = apply_direct_mortal_wounds_to_unit(
            state=battle.state,
            decisions=decisions,
            application_id="fixture:ficklefire-prior-wounds",
            source_rule_id="fixture:ficklefire-prior-wounds:source",
            source_context={"source_kind": "fixture_preexisting_damage"},
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=battle.state,
                destroying_player_id="owner",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=BattlePhase.SHOOTING,
                source_step="fixture_preexisting_damage",
            ),
            target_unit_instance_id="foe:enemy",
            mortal_wounds=enemy.current_wounds - 1,
            dice_manager=DiceRollManager(
                battle.state.private_rng_seed, event_log=decisions.event_log
            ),
            defender_player_id="opponent",
        )
        assert sum(row.wounds_lost for row in prior.applications) == enemy.current_wounds - 1
    magicks = request(
        battle.session.advance_until_decision_or_terminal(),
        "select_faction_rule_shooting_phase_start_option",
    )
    offered = request(
        battle.session.submit_option(
            request_id=magicks.request_id,
            option_id=magicks.options[0].option_id,
            result_id="ficklefire:magicks",
        ),
        STRATAGEM_DECISION_TYPE,
    )
    options = tuple(
        option for option in offered.options if source.FICKLEFIRE_STRATAGEM_ID in option.option_id
    )
    if mode == "unengaged":
        assert not options
        return
    (option,) = options
    assert ":own:subject" in option.option_id
    saved = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    with pytest.raises(DecisionError, match="option"):
        session.submit_option(
            request_id=offered.request_id,
            option_id=option.option_id.replace("own:subject", "own:wrong-keyword"),
            result_id="ficklefire:illegal-source",
        )
    assert session.to_persistence_payload() == saved
    next_status = session.submit_option(
        request_id=offered.request_id,
        option_id=option.option_id if mode == "accept" else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="ficklefire:use",
    )
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(mode == "decline")
    choose_unit = request(next_status, "select_shooting_unit")
    choose_type = request(
        session.submit_option(
            request_id=choose_unit.request_id,
            option_id="own:subject",
            result_id="ficklefire:shooter",
        ),
        "select_shooting_type",
    )
    available_types = {choice.option_id for choice in choose_type.options}
    if mode == "decline":
        assert "normal" not in available_types
        assert "close_quarters" in available_types
        assert not events(session, "ficklefire_reflection_resolved")
    else:
        assert "normal" in available_types
        assert "close_quarters" not in available_types
        declaration = request(
            session.submit_option(
                request_id=choose_type.request_id,
                option_id="normal",
                result_id="ficklefire:normal",
            ),
            "submit_shooting_declaration",
        )
        weapon = next(
            row
            for row in weapon_rows(declaration)
            if row["weapon_profile_id"] == "000001120:bolt-of-change:witchfire"
        )
        accepted = session.submit_parameterized_payload(
            request_id=declaration.request_id,
            result_id="ficklefire:declare",
            payload=shooting_payload(declaration, [weapon], ("foe:enemy",)),
        )
        assert accepted.status_kind is not LifecycleStatusKind.INVALID, accepted.payload
        finish_attacks(session)
        (reflected,) = events(session, "ficklefire_reflection_resolved")
        event_log = session.lifecycle.decision_controller.event_log.records
        (casualty,) = (
            event
            for event in event_log
            if event.event_type == "model_destroyed"
            and isinstance(event.payload, dict)
            and event.payload["rules_unit_instance_id"] == "foe:enemy"
        )
        (completed,) = (
            event for event in event_log if event.event_type == "attack_sequence_completed"
        )
        assert reflected["casualty_event_ids"] == [casualty.event_id]
        assert reflected["attack_completed_event_id"] == completed.event_id
        assert reflected["affected_unit_instance_id"] == "own:subject"
        rolled = reflected["roll"]
        assert isinstance(rolled, dict)
        (face,) = cast(list[int], rolled["current_values"])
        assert face >= 5
        assert reflected["mortal_wounds"] == 1
        application = reflected["application"]
        assert isinstance(application, dict)
        hits = application["applications"]
        assert isinstance(hits, list)
        (hit,) = hits
        assert isinstance(hit, dict)
        assert hit["wounds_lost"] == 1
        (resolution,) = (
            item for item in event_log if item.event_type == "ficklefire_reflection_resolved"
        )
        assert event_log.index(casualty) < event_log.index(completed) < event_log.index(resolution)
        completed_save = session.to_persistence_payload()
        assert (
            LocalGameSession.from_persistence_payload(completed_save).to_persistence_payload()
            == completed_save
        )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ficklefire")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("accept", [True, False])
def test_sensory_excruciation_tests_both_sides_within_shadow_and_replays(accept: bool) -> None:
    definitions = _aura_component_definitions(source.LEGION_OF_EXCESS)
    prince = selection(definitions, "000001149", "bearer")
    bearer = replace(
        prince,
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:slaanesh"),
        ),
    )
    enemy = replace(
        selection(definitions, "000001149", "enemy"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    battle = scene(
        definitions,
        (bearer,),
        (enemy, replace(enemy, unit_selection_id="outside")),
        phase=BattlePhase.COMMAND,
        detachment_id_by_faction={"chaos-daemons": source.LEGION_OF_EXCESS},
    )
    locate(battle, "own:bearer", (Pose.at(4, 15),))
    locate(battle, "foe:enemy", (Pose.at(6, 28),))
    locate(battle, "foe:outside", (Pose.at(44, 29),))
    anchor(battle)
    assert {
        unit_id
        for unit_id in battle.units
        if unit_within_shadow_of_chaos(
            state=battle.state, player_id="owner", unit_instance_id=unit_id
        )
    } == {"own:bearer", "foe:enemy"}

    original = battle.units["foe:enemy"].own_models[0]
    decisions = battle.session.lifecycle.decision_controller
    damage = original.current_wounds - (original.initial_wounds - 1) // 2
    burn = apply_direct_mortal_wounds_to_unit(
        state=battle.state,
        decisions=decisions,
        application_id="fixture:sensory-prior-wounds",
        source_rule_id="fixture:sensory-prior-wounds:source",
        source_context={"source_kind": "fixture_preexisting_damage"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=battle.state,
            destroying_player_id="owner",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.COMMAND,
            source_step="fixture_preexisting_damage",
        ),
        target_unit_instance_id="foe:enemy",
        mortal_wounds=damage,
        dice_manager=DiceRollManager(battle.state.private_rng_seed, event_log=decisions.event_log),
        defender_player_id="opponent",
    )
    assert sum(row.wounds_lost for row in burn.applications) == damage
    offered = request(battle.session.advance_until_decision_or_terminal())
    for _ in range(8):
        if offered.decision_type not in {
            "select_catalog_any_phase_once_per_battle_ability",
            "resolve_sequencing_order",
        }:
            break
        finite_default(battle.session)
        offered = request(battle.session.advance_until_decision_or_terminal())
    assert offered.decision_type == STRATAGEM_DECISION_TYPE
    (option,) = (
        choice
        for choice in offered.options
        if source.SENSORY_EXCRUCIATION_STRATAGEM_ID in choice.option_id
    )
    assert offered.actor_id == "owner"
    assert ":own:bearer" in option.option_id
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    with pytest.raises(DecisionError, match="option"):
        restored.submit_option(
            request_id=offered.request_id,
            option_id=option.option_id.replace("own:bearer", "foe:enemy"),
            result_id="sensory:enemy-source",
        )
    assert restored.to_persistence_payload() == saved
    outcome = restored.submit_option(
        request_id=offered.request_id,
        option_id=option.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="sensory:choice",
    )
    assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome.payload
    for _ in range(8):
        pending = outcome.decision_request
        if pending is None or pending.decision_type != "allocate_mortal_wound":
            break
        finite_default(restored)
        outcome = restored.advance_until_decision_or_terminal()

    batches = events(restored, "battle_shock_batch_started")
    shock = [
        BattleShockResult.from_payload(cast(BattleShockResultPayload, row["battle_shock_result"]))
        for row in events(restored, "battle_shock_test_resolved")
        if row["source_kind"] == "rule_battle_shock_batch"
    ]
    if accept:
        (batch,) = batches
        assert batch["source_id"] == source.SENSORY_EXCRUCIATION_SOURCE_ID
        assert batch["target_unit_ids"] == ["foe:enemy", "own:bearer"]
        assert [
            (result.request.unit_instance_id, result.request.player_id) for result in shock
        ] == [
            ("foe:enemy", "opponent"),
            ("own:bearer", "owner"),
        ]
        assert all(
            result.request.reason is BattleShockTestReason.FORCED_BY_STRATAGEM for result in shock
        )
        (penalty,) = tuple(
            modifier
            for outcome in shock
            for modifier in outcome.modified_roll.modifiers
            if modifier.source_id == source.SENSORY_EXCRUCIATION_SOURCE_ID
        )
        assert ":foe:enemy:" in penalty.modifier_id
        assert penalty.operand == -1
    else:
        assert not batches
        assert not shock
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="sensory")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("phase", [BattlePhase.SHOOTING, BattlePhase.FIGHT])
@pytest.mark.parametrize("accept", [True, False])
def test_fever_visions_native_attacks_test_a_hit_target_and_replay(
    phase: BattlePhase,
    accept: bool,
) -> None:
    definitions = _aura_component_definitions(source.PLAGUE_LEGION)
    prince = replace(
        selection(definitions, "000001149", "attacker"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    sheets = {row.name: row.datasheet_id for row in definitions.package.army_catalog.datasheets}
    battle = scene(
        definitions,
        (prince,),
        (
            selection(definitions, sheets["Bloodthirster"], "target"),
            selection(definitions, sheets["Rotigus"], "unhit"),
        ),
        phase=phase,
        detachment_id_by_faction={"chaos-daemons": source.PLAGUE_LEGION},
        rng_seed_label="fever-visions-hit-target",
    )
    locate(battle, "own:attacker", (Pose.at(14, 18),))
    target_x = 22.0
    if phase is BattlePhase.FIGHT:
        facing = Pose.at(0, 0).facing
        attacker_model = battle.units["own:attacker"].own_models[0]
        target_model = battle.units["foe:target"].own_models[0]
        target_x = (
            14.0
            + attacker_model.geometry.base_shape().radius_at_angle(0, facing)
            + target_model.geometry.base_shape().radius_at_angle(180, facing)
            + 1e-9
        )
        checkpoint(
            battle.state, FightPhaseStepKind.FIGHT, engaged_ids=("own:attacker", "foe:target")
        )
    locate(battle, "foe:target", (Pose.at(target_x, 18),))
    locate(battle, "foe:unhit", (Pose.at(50, 34),))
    grant_cp(battle.state, player_id="owner", amount=1)
    anchor(battle)
    offered = request(battle.session.advance_until_decision_or_terminal())
    for _ in range(12):
        if offered.decision_type == STRATAGEM_DECISION_TYPE:
            break
        assert offered.decision_type in {
            "select_catalog_any_phase_once_per_battle_ability",
            "select_core_ability_instance",
            "resolve_sequencing_order",
        }
        finite_default(battle.session)
        offered = request(battle.session.advance_until_decision_or_terminal())
    assert offered.decision_type == STRATAGEM_DECISION_TYPE
    (choice,) = (
        option
        for option in offered.options
        if source.FEVER_VISIONS_STRATAGEM_ID in option.option_id
    )
    assert ":own:attacker" in choice.option_id
    saved = battle.session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    with pytest.raises(DecisionError, match="option"):
        restored.submit_option(
            request_id=offered.request_id,
            option_id=choice.option_id.replace("own:attacker", "foe:target"),
            result_id="fever:wrong-owner",
        )
    assert restored.to_persistence_payload() == saved
    used = restored.submit_option(
        request_id=offered.request_id,
        option_id=choice.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        result_id="fever:use",
    )
    assert used.status_kind is not LifecycleStatusKind.INVALID, used.payload
    state = restored.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(not accept)
    if phase is BattlePhase.FIGHT:
        declaration = select_fight(restored, "own:attacker")
        if declaration.decision_type == "submit_stratagem_target_proposal":
            assert not accept
            assert isinstance(declaration.payload, dict)
            proposal = declaration.payload["proposal_request"]
            assert isinstance(proposal, dict)
            catalog_record = proposal["catalog_record"]
            assert isinstance(catalog_record, dict)
            assert catalog_record["record_id"] == "gw-11e-core-stratagems:core:epic-challenge"
            declaration = request(
                restored.submit_parameterized_payload(
                    request_id=declaration.request_id,
                    result_id="fever:decline-epic-challenge",
                    payload=stratagem_decline_payload(),
                )
            )
        assert declaration.decision_type == "submit_melee_declaration"
        row = next(
            row for row in weapon_rows(declaration) if row["engaged_target_unit_instance_ids"]
        )
    else:
        declaration = shooting_request(restored, "own:attacker")
        (row,) = weapon_rows(declaration)
    attacker = battle.units["own:attacker"].own_models[0]
    profile = next(
        profile
        for gear in definitions.package.army_catalog.wargear
        if gear.wargear_id in attacker.wargear_ids
        for profile in gear.weapon_profiles
        if profile.profile_id == row["weapon_profile_id"]
    )
    registry = runtime_content_bundle(restored.lifecycle).runtime_modifier_registry
    modifiers = registry.hit_roll_modifiers(
        HitRollModifierContext(
            state=state,
            attacking_unit_instance_id="own:attacker",
            attacker_model_instance_id=attacker.model_instance_id,
            target_unit_instance_id="foe:target",
            weapon_profile=profile,
            source_phase=phase,
        )
    )
    fever_modifiers = tuple(
        row for row in modifiers if row.source_id == source.FEVER_VISIONS_SOURCE_ID
    )
    assert tuple(row.operand for row in fever_modifiers) == ((1,) if accept else ())
    sent = (
        declare(restored)
        if phase is BattlePhase.FIGHT
        else restored.submit_parameterized_payload(
            request_id=declaration.request_id,
            result_id="fever:declare",
            payload=shooting_payload(declaration, [row], ("foe:target",)),
        )
    )
    assert sent.status_kind is not LifecycleStatusKind.INVALID, sent.payload
    finish_attacks(restored)
    offered_target = restored.advance_until_decision_or_terminal().decision_request
    if accept:
        assert offered_target is not None
        assert offered_target.decision_type == "select_battle_shock_rule_option"
        assert offered_target.actor_id == "owner"
        (hit_target,) = offered_target.options
        assert hit_target.option_id.endswith(":foe:target")
        during_choice = restored.to_persistence_payload()
        with pytest.raises(DecisionError, match="option"):
            restored.submit_option(
                request_id=offered_target.request_id,
                option_id=hit_target.option_id.replace("foe:target", "foe:unhit"),
                result_id="fever:unhit",
            )
        assert restored.to_persistence_payload() == during_choice
        restored = LocalGameSession.from_persistence_payload(during_choice)
        status = restored.submit_option(
            request_id=offered_target.request_id,
            option_id=hit_target.option_id,
            result_id="fever:hit-target",
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
        (result,) = [
            BattleShockResult.from_payload(
                cast(BattleShockResultPayload, event["battle_shock_result"])
            )
            for event in events(restored, "battle_shock_test_resolved")
            if event["source_kind"] == "rule_battle_shock_batch"
        ]
        assert result.request.unit_instance_id == "foe:target"
        assert result.request.player_id == "opponent"
        assert result.request.reason is BattleShockTestReason.FORCED_BY_STRATAGEM
    else:
        assert (
            offered_target is None
            or offered_target.decision_type != "select_battle_shock_rule_option"
        )
        assert not events(restored, "battle_shock_batch_started")
    restored_save = restored.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(restored_save).to_persistence_payload()
        == restored_save
    )
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="fever")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("mode", ["accept", "no_damage", "decline", "far"])
def test_maggot_maws_links_native_test_and_damage_with_exact_replay(mode: str) -> None:
    definitions = _aura_component_definitions(source.PLAGUE_LEGION)
    definition = next(
        e
        for e in definitions.package.army_catalog.enhancements
        if e.enhancement_id == source.MAGGOT_MAWS_ENHANCEMENT_ID
    )
    bearer = replace(
        selection(definitions, "000001149", "bearer"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    sheets = {row.name: row.datasheet_id for row in definitions.package.army_catalog.datasheets}
    battle = scene(
        definitions,
        (bearer,),
        (selection(definitions, sheets["Bloodthirster"], "enemy"),),
        phase=BattlePhase.SHOOTING,
        detachment_id_by_faction={"chaos-daemons": source.PLAGUE_LEGION},
        rng_seed_label=(
            "maggot-maws-casualty-7" if mode == "accept" else "maggot-maws-failed-then-damage"
        ),
        own_enhancement_assignments=(
            EnhancementAssignment(
                model_profile_id=bearer.model_profile_selections[0].model_profile_id,
                model_index=1,
                enhancement_id=definition.enhancement_id,
                target_unit_selection_id=bearer.unit_selection_id,
                source_id=definition.source_id,
            ),
        ),
    )
    locate(battle, "own:bearer", (Pose.at(14, 18),))
    locate(battle, "foe:enemy", (Pose.at(46 if mode == "far" else 22, 18),))
    anchor(battle)
    status = battle.session.advance_until_decision_or_terminal()
    for _ in range(6):
        choice = status.decision_request
        if choice is None or choice.decision_type not in {
            "select_catalog_any_phase_once_per_battle_ability",
            "select_core_ability_instance",
            "resolve_sequencing_order",
        }:
            break
        finite_default(battle.session)
        status = battle.session.advance_until_decision_or_terminal()
    if mode == "far":
        assert (
            status.decision_request is None
            or status.decision_request.decision_type != "select_battle_shock_rule_option"
        )
        assert not events(battle.session, "battle_shock_batch_started")
        return
    choice = request(status, "select_battle_shock_rule_option")
    assert choice.actor_id == "owner"

    assert len(choice.options) == 2
    enemy = next(option for option in choice.options if option.option_id.endswith(":foe:enemy"))
    decline = next(option for option in choice.options if option.option_id.endswith(":decline"))
    saved = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    with pytest.raises(DecisionError, match="option"):
        session.submit_option(
            request_id=choice.request_id,
            option_id=enemy.option_id.replace("foe:enemy", "own:bearer"),
            result_id="maggot:wrong-side",
        )
    assert session.to_persistence_payload() == saved
    status = session.submit_option(
        request_id=choice.request_id,
        option_id=decline.option_id if mode == "decline" else enemy.option_id,
        result_id="maggot:selection",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == 0
    if mode != "decline":
        (tested,) = events(session, "battle_shock_test_resolved")
        happened = BattleShockResult.from_payload(
            cast(BattleShockResultPayload, tested["battle_shock_result"])
        )
        assert happened.request.unit_instance_id == "foe:enemy"
        assert happened.request.player_id == "opponent"
        assert happened.request.reason is BattleShockTestReason.FORCED_BY_ARMY_RULE
        if mode == "no_damage":
            assert not happened.passed
            assert any(
                modifier.operand == -1 and ":daemonic-terror:" in modifier.modifier_id
                for modifier in happened.modified_roll.modifiers
            )
        assert not events(session, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
        (damage,) = events(session, "maggot_maws_resolved")
        (test_event,) = (
            event
            for event in session.lifecycle.decision_controller.event_log.records
            if event.event_type == "battle_shock_test_resolved"
        )
        assert damage["test_resolved_event_id"] == test_event.event_id
        roll = damage["roll"]
        assert isinstance(roll, dict)
        (face,) = cast(list[int], roll["current_values"])
        assert (face >= 3) is (mode == "accept"), (mode, face, happened.passed)
        assert isinstance(damage["application"], dict) is (mode == "accept")
    else:
        assert not events(session, "battle_shock_batch_started")
        assert not events(session, "maggot_maws_resolved")
    completed = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(completed).to_persistence_payload() == completed
    )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="maggot-maws")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("mode", ["accept", "decline", "monster"])
def test_cankerblight_replaces_only_its_failed_tests_terror(mode: str) -> None:
    definitions = _aura_component_definitions(source.PLAGUE_LEGION)
    definition = next(
        e
        for e in definitions.package.army_catalog.enhancements
        if e.enhancement_id == source.CANKERBLIGHT_ENHANCEMENT_ID
    )
    bearer = replace(
        selection(definitions, "000001149", "bearer"),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    sheets = {row.name: row.datasheet_id for row in definitions.package.army_catalog.datasheets}
    battle = scene(
        definitions,
        (bearer,),
        (
            selection(
                definitions,
                sheets["Bloodthirster" if mode == "monster" else "Bloodcrushers"],
                "enemy",
            ),
        ),
        phase=BattlePhase.COMMAND,
        detachment_id_by_faction={"chaos-daemons": source.PLAGUE_LEGION},
        rng_seed_label=(
            "cankerblight-native-failure-4"
            if mode == "monster"
            else "cankerblight-native-failure-2"
        ),
        own_enhancement_assignments=(
            EnhancementAssignment(
                model_profile_id=bearer.model_profile_selections[0].model_profile_id,
                model_index=1,
                enhancement_id=definition.enhancement_id,
                target_unit_selection_id=bearer.unit_selection_id,
                source_id=definition.source_id,
            ),
        ),
    )
    locate(battle, "own:bearer", (Pose.at(14, 18),))
    locations = (
        (Pose.at(20, 18),)
        if mode == "monster"
        else (Pose.at(20, 18), Pose.at(24, 18), Pose.at(22, 21.5))
    )
    locate(battle, "foe:enemy", locations)
    anchor(battle)
    status = battle.session.advance_until_decision_or_terminal()
    for _ in range(6):
        choice = status.decision_request
        if choice is None or choice.decision_type not in {
            "select_catalog_any_phase_once_per_battle_ability",
            "select_core_ability_instance",
            "resolve_sequencing_order",
        }:
            break
        finite_default(battle.session)
        status = battle.session.advance_until_decision_or_terminal()
    test_choice = request(status, SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE)
    assert test_choice.actor_id == "owner"
    (miasma_target,) = test_choice.options
    original = battle.session.submit_option(
        request_id=test_choice.request_id,
        option_id=miasma_target.option_id,
        result_id="cankerblight:original-test",
    )
    (tested,) = events(battle.session, "battle_shock_test_resolved")
    result = BattleShockResult.from_payload(
        cast(BattleShockResultPayload, tested["battle_shock_result"])
    )
    assert not result.passed, result.total
    assert result.request.player_id == "opponent"
    assert result.request.unit_instance_id == "foe:enemy"
    assert result.request.reason is BattleShockTestReason.FORCED_BY_ARMY_RULE
    for _ in range(4):
        pending = original.decision_request
        if pending is None or pending.decision_type not in {
            "select_catalog_any_phase_once_per_battle_ability",
            "resolve_sequencing_order",
        }:
            break
        finite_default(battle.session)
        original = battle.session.advance_until_decision_or_terminal()
    if mode == "monster":
        assert (
            original.decision_request is None
            or original.decision_request.decision_type != "select_battle_shock_rule_option"
        )
        assert not events(battle.session, "cankerblight_accepted")
        assert events(battle.session, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
        return

    offer = request(original, "select_battle_shock_rule_option")
    assert offer.actor_id == "owner"
    assert isinstance(offer.payload, dict)
    assert offer.payload["battle_shock_result_id"] == result.result_id
    assert offer.payload["tested_player_id"] == "opponent"
    assert not events(battle.session, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
    saved = battle.session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    selected = next(
        option
        for option in offer.options
        if option.option_id.endswith(":use" if mode == "accept" else ":decline")
    )
    choice_result = session.submit_option(
        request_id=offer.request_id,
        option_id=selected.option_id,
        result_id="cankerblight:use",
    )
    assert choice_result.status_kind is not LifecycleStatusKind.INVALID, choice_result.payload
    if mode == "accept":
        pick = request(choice_result, "select_battle_shock_rule_option")
        assert pick.actor_id == "opponent"
        assert len(pick.options) == len(locations)
        candidate = pick.options[-1]
        assert isinstance(candidate.payload, dict)
        model_id = candidate.payload["selected_model_instance_id"]
        pending_save = session.to_persistence_payload()
        with pytest.raises(DecisionError, match="option"):
            session.submit_option(
                request_id=pick.request_id,
                option_id=f"{candidate.option_id}:outside",
                result_id="cankerblight:wrong-model",
            )
        assert session.to_persistence_payload() == pending_save
        session = LocalGameSession.from_persistence_payload(pending_save)
        applied = session.submit_option(
            request_id=pick.request_id,
            option_id=candidate.option_id,
            result_id="cankerblight:chosen-model",
        )
        assert applied.status_kind is not LifecycleStatusKind.INVALID, applied.payload
        (effect,) = events(session, "cankerblight_resolved")
        assert effect["selected_model_instance_id"] == model_id
        assert effect["battle_shock_result_id"] == result.result_id
        (death,) = events(session, "model_destroyed")
        assert death["model_instance_id"] == model_id
        assert death["source_rule_id"] == source.CANKERBLIGHT_SOURCE_ID
        assert not events(session, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
    else:
        for _ in range(6):
            waiting = session.lifecycle.pending_decision_request()
            if waiting is None or waiting.decision_type != "select_mortal_wound_model":
                break
            finite_default(session)
        assert not events(session, "cankerblight_accepted")
        assert not events(session, "cankerblight_resolved")
        (ordinary,) = events(session, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
        assert ordinary["battle_shock_result_id"] == result.result_id
    completed = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(completed).to_persistence_payload() == completed
    )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="cankerblight")).run()
    assert replay.reproduced_exactly, replay.to_payload()
