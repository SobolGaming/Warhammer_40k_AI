"""Focused native Cult choices using the engine's finite options and paid handlers."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    config_for_cult,
    play_cult,
)
from tests.support.cross_worker_fixture_cache import load_or_build_json_fixture

from warhammer40k_core.core.detachment import StratagemDefinition as Card
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.core_stratagem_effects import effect_kind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.event_log import JsonValue, canonical_json
from warhammer40k_core.engine.faction_content.stratagem_handlers import StratagemHandlerRegistry
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    reactions,
    rule,
    stratagems,
)
from warhammer40k_core.engine.fight_order import FightPhaseState
from warhammer40k_core.engine.fights_first import FightsFirstRegistry
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext
from warhammer40k_core.engine.stratagems import (
    DESTROYED_TARGET_UNIT_CONTEXT_KEY,
    SELECTED_TARGET_UNIT_CONTEXT_KEY,
    StratagemEligibilityContext,
    StratagemUseRecord,
    create_stratagem_use_decision_request,
    stratagem_use_options,
)
from warhammer40k_core.engine.stratagems_apply import apply_stratagem_decision
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)

A = "player-a"
B = "player-b"
J = "cult-a:jakhals"
G = "cult-a:goremongers"
P = "cult-a:angron"
ENEMY = "cult-b:angron"


@pytest.fixture(scope="session")
def opening(tmp_path_factory: pytest.TempPathFactory, pytestconfig: pytest.Config) -> str:
    """Share only the default first-choice snapshot within this test run."""

    def build() -> str:
        session = play_cult(stop_after_first_choice=True)
        state = session.lifecycle.state
        assert state is not None
        assert state.current_battle_phase is BattlePhase.COMMAND
        return canonical_json(state.to_payload())

    def restore(raw: JsonValue) -> str:
        assert isinstance(raw, str)
        return raw

    source = Path(__file__)
    return load_or_build_json_fixture(
        key="cult-of-blood-default-first-choice-v1",
        source_files=(
            source,
            source.parents[1] / "cult_of_blood_battle_smoke.py",
            source.parents[1] / "berzerkers_battle_smoke.py",
            source.parents[3] / "deployment_submission_helpers.py",
        ),
        tmp_path_factory=tmp_path_factory,
        pytestconfig=pytestconfig,
        build_payload=build,
        restore_value=restore,
    )


@pytest.fixture
def state(opening: str) -> GameState:
    copy = GameState.from_payload(json.loads(opening))
    assert copy.current_battle_phase is BattlePhase.COMMAND
    copy.gain_command_points(
        player_id=A,
        amount=5,
        source_id="test:budget",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    return copy


def options(
    state: GameState, card: Card, trigger: JsonValue = None
) -> tuple[StratagemEligibilityContext, tuple[DecisionOption, ...]]:
    row = stratagems.record(card)
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=A,
        trigger_kind=row.definition.timing.trigger_kind,
        timing_window_id="test:window",
        trigger_payload=trigger,
    )
    return context, stratagem_use_options(state=state, catalog_records=(row,), context=context)


def pay(state: GameState, card: Card, token: str, trigger: JsonValue = None) -> StratagemUseRecord:
    context, choices = options(state, card, trigger)
    request = create_stratagem_use_decision_request(state=state, context=context, options=choices)
    return pay_request(state, card, token, request, DecisionController())


def pay_request(
    state: GameState,
    card: Card,
    token: str,
    request: DecisionRequest,
    decisions: DecisionController,
    *,
    config: GameConfig | None = None,
) -> StratagemUseRecord:
    if config is None:
        config = config_for_cult()
    assert config.army_catalog is not None
    (choice,) = (option for option in request.options if token in option.option_id)
    decisions.request_decision(request)
    result = DecisionResult(
        f"result:{card.stratagem_id}",
        request.request_id,
        request.decision_type,
        A,
        choice.option_id,
        choice.payload,
    )
    decisions.submit_result(result)
    before = state.command_point_total(A)
    use = apply_stratagem_decision(
        state=state,
        result=result,
        decisions=decisions,
        ruleset_descriptor=config.ruleset_descriptor,
        army_catalog=config.army_catalog,
        stratagem_handler_registry=StratagemHandlerRegistry.from_bindings(
            stratagems.runtime_contribution().stratagem_handler_bindings
        ),
    )
    assert use.effects_resolved
    assert use.command_point_transaction_id
    assert state.command_point_total(A) == before - card.command_point_cost
    return use


def fight(state: GameState) -> None:
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    state.replace_fight_phase_state(
        FightPhaseState.start(
            battle_round=1,
            active_player_id=A,
            policy=state.runtime_ruleset_descriptor().fight_policy,
            engaged_at_fight_step_start_unit_ids=(),
            fights_first_registry=FightsFirstRegistry.from_state(state),
        )
    )


def attack(state: GameState) -> AttackRerollPermissionContext:
    return AttackRerollPermissionContext(
        state, A, J, None, ENEMY, BattlePhase.FIGHT, "attack_sequence.hit", "attack_sequence.hit"
    )


def test_brazen_idol_independent_of_army_history(state: GameState) -> None:
    assert rule.active(state, J, cult.RAGE)
    assert len(options(state, cult.BRAZEN)[1]) == 3
    pay(state, cult.BRAZEN, cult.BLOOD)
    for source_id in (rule.HOOK, cult.BRAZEN.source_id):
        (effect,) = (e for e in state.persisting_effects if e.source_rule_id == source_id)
        assert effect_kind(effect) == source_id
    assert not rule.active(state, J, cult.RAGE)
    assert rule.active(state, J, cult.BLOOD)
    assert not options(state, cult.BRAZEN)[1]
    assert cult.BLOOD in dict(rule.available_idols(state, A, 2))
    assert cult.RAGE not in dict(rule.available_idols(state, A, 2))
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.phase_start(battle_round=2, phase=BattlePhase.COMMAND, player_id=A)
    )
    assert not rule.active(state, J, cult.BLOOD)


def test_fail_and_horde_reject_unengaged(state: GameState) -> None:
    assert not options(state, cult.FAIL)[1]
    fight(state)
    assert not options(state, cult.HORDE)[1]
    assert len(options(state, cult.FAIL)[1]) == 2
    pay(state, cult.FAIL, J)
    hit = attack(state)
    improved = reactions.fail_reroll(hit)
    assert improved is not None
    assert not improved.permission.mandatory
    assert "conditional_hit_reroll" not in improved.source_payload
    assert reactions.fail_reroll(replace(hit, attacking_unit_instance_id=G)) is None
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.phase_end(battle_round=1, phase=BattlePhase.FIGHT, player_id=A)
    )
    assert reactions.fail_reroll(hit) is None


def test_shadow_requires_selection_and_rejects_own_shooting(state: GameState) -> None:
    trigger: JsonValue = {SELECTED_TARGET_UNIT_CONTEXT_KEY: [G]}
    assert not options(state, cult.SHADOW, trigger)[1]
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    assert not options(state, cult.SHADOW, trigger)[1]
    fight(state)
    assert not options(state, cult.SHADOW)[1]
    assert len(options(state, cult.SHADOW, trigger)[1]) == 1
    pay(state, cult.SHADOW, G, trigger)
    effect = next(e for e in state.persisting_effects if e.source_rule_id == cult.SHADOW.source_id)
    assert isinstance(effect.effect_payload, dict)
    assert effect.effect_payload["attack_threshold"] == 5
    assert effect.effect_payload["threshold"] == 5


def destroy(state: GameState, unit_id: str) -> None:
    army, enemy = state.army_definitions
    units = tuple(
        replace(u, own_models=tuple(replace(m, wounds_remaining=0) for m in u.own_models))
        if u.unit_instance_id == unit_id
        else u
        for u in army.units
    )
    state.replace_army_definitions([replace(army, units=units), enemy])


def test_drawn_replacement_has_new_identity_and_full_strength(state: GameState) -> None:
    destroy(state, J)
    trigger: JsonValue = {
        DESTROYED_TARGET_UNIT_CONTEXT_KEY: [J],
        "destruction_event_id": "destroyed:1",
    }
    before = state.army_definitions[0].units
    pay(state, cult.DRAWN, J, trigger)
    (new,) = (u for u in state.army_definitions[0].units if u not in before)
    restored = GameState.from_payload(state.to_payload())
    assert restored.reserve_state_for_unit(new.unit_instance_id) == state.reserve_state_for_unit(
        new.unit_instance_id
    )
    assert restored.army_definitions[0].unit_points == state.army_definitions[0].unit_points
    assert new.unit_instance_id != J
    assert "JAKHALS" in new.keywords
    assert len(new.alive_own_models()) == 10
    assert state.reserve_state_for_unit(new.unit_instance_id) is not None
    assert set(new.own_model_ids()).isdisjoint(
        m.model_instance_id for u in before for m in u.own_models
    )


def test_vengeance_tracks_only_killer(state: GameState) -> None:
    fight(state)
    destroy(state, P)
    trigger: JsonValue = {
        DESTROYED_TARGET_UNIT_CONTEXT_KEY: [P],
        "destruction_event_id": "destroyed:1",
        "killer_unit_instance_id": ENEMY,
        "killer_components": [ENEMY],
    }
    pay(state, cult.VENGEANCE, P, trigger)
    (effect,) = (
        e for e in state.persisting_effects if e.source_rule_id == cult.VENGEANCE.source_id
    )
    assert effect_kind(effect) == cult.VENGEANCE.source_id
    hit = attack(state)
    assert reactions.vengeance_reroll(hit) is not None
    assert (
        reactions.vengeance_reroll(replace(hit, target_unit_instance_id="cult-b:goremongers"))
        is None
    )
    assert reactions.vengeance_reroll(replace(hit, attacking_unit_instance_id=P)) is None


def assign_for_mechanic(state: GameState, enhancement: str) -> None:
    """Exercise model effects on the native 100mm Monster fixture, outside roster legality."""
    from warhammer40k_core.engine.army_mustering import EnhancementAssignment
    from warhammer40k_core.engine.enhancement_effects import (
        EnhancementEffectRegistry,
        apply_enhancement_effects,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
        enhancements,
    )
    from warhammer40k_core.engine.roster_points import RosterEnhancementPointValue
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

    army, other = state.army_definitions
    emitter = army.source_unit_by_id(P)
    row = next(
        x
        for f in mfm_2026_12.source_package().factions
        if f.faction_id == cult.FACTION
        for d in f.detachments
        if d.detachment_id == cult.DETACHMENT
        for x in d.enhancements
        if x.enhancement_id == enhancement
    )
    bearer = emitter.own_models[0]
    modified = replace(
        army,
        detachment_selection=replace(army.detachment_selection, enhancement_ids=(enhancement,)),
        enhancement_assignments=(
            EnhancementAssignment(bearer.model_profile_id, 1, enhancement, "angron", row.source_id),
        ),
        enhancement_point_values=(
            RosterEnhancementPointValue(enhancement, "angron", row.points, row.source_id),
        ),
    )
    state.replace_army_definitions([modified, other])
    apply_enhancement_effects(
        state=state,
        decisions=DecisionController(),
        registry=EnhancementEffectRegistry.from_bindings(
            enhancements.runtime_contribution().enhancement_effect_bindings
        ),
    )


def test_form_monster_effects_only(state: GameState) -> None:
    from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue

    model = state.army_definitions[0].source_unit_by_id(P).own_models[0]
    before = model.characteristic(Characteristic.TOUGHNESS)
    assign_for_mechanic(state, cult.FORM)
    after = (
        state.army_definitions[0]
        .source_unit_by_id(P)
        .own_models[0]
        .characteristic(Characteristic.TOUGHNESS)
    )
    assert isinstance(before, CharacteristicValue)
    assert isinstance(after, CharacteristicValue)
    assert after.final == before.final + 1
    assert any(
        s.threshold == 5 and s.source_id.startswith(cult.FORM_SOURCE)
        for s in state.feel_no_pain_sources_for_model(model_instance_id=model.model_instance_id)
    )


def move_one(state: GameState, unit_id: str, x: float, y: float) -> None:
    from warhammer40k_core.geometry.pose import Pose

    field = state.battlefield_state
    assert field is not None
    before = field.unit_placement_by_id(unit_id)
    (model,) = before.model_placements
    updated = replace(before, model_placements=(replace(model, pose=Pose.at(x, y)),))
    state.replace_battlefield_state(field.with_unit_placement(updated))


def test_fail_checks_friendly_titanic_distance_for_the_paid_unit() -> None:
    from math import isclose

    from tests.factions.world_eaters.cult_of_blood_battle_smoke import cult_titanic_pose
    from tests.support.faction_batch01 import unit_placement

    from warhammer40k_core.engine.army_mustering import muster_army
    from warhammer40k_core.engine.battlefield_state import (
        BattlefieldRuntimeState,
        PlacedArmy,
        UnitPlacement,
    )
    from warhammer40k_core.engine.phase import GameLifecycleStage
    from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit

    config = config_for_cult(titanic=True)
    assert config.army_catalog is not None
    mission = config.mission_setup
    assert mission is not None
    state = GameState.from_config(config)
    placed: list[PlacedArmy] = []
    for req in config.army_muster_requests:
        army = muster_army(
            catalog=config.army_catalog, request=req, model_geometries=config.model_geometries
        )
        state.record_army_definition(army)
        lord = army.source_unit_by_id(f"{army.army_id}:khorne-lord-of-skulls")
        assert lord.datasheet_id == "000002642"
        placements: list[UnitPlacement] = []
        for unit in army.units:
            poses = tuple(
                cult_titanic_pose(i, army.player_id, model.model_instance_id)
                for i, model in enumerate(unit.own_models)
            )
            placements.append(unit_placement(army.army_id, army.player_id, unit, poses))
        placed.append(PlacedArmy(army.army_id, army.player_id, tuple(placements)))
    state.record_battlefield_state(
        BattlefieldRuntimeState(
            config.game_id,
            mission.battlefield_width_inches,
            mission.battlefield_depth_inches,
            placed_armies=tuple(placed),
            terrain_features=mission.terrain_features,
        )
    )
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.active_player_id = A
    state.battle_round = 1
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    friendly = "cult-a:khorne-lord-of-skulls"
    enemy = "cult-b:khorne-lord-of-skulls"
    move_one(state, enemy, 17.8, 50.5)
    state.gain_command_points(
        player_id=A,
        amount=1,
        source_id="test:budget",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    context, choices = options(state, cult.FAIL)
    request = create_stratagem_use_decision_request(state=state, context=context, options=choices)
    pay_request(state, cult.FAIL, J, request, DecisionController(), config=config)
    hit = replace(attack(state), target_unit_instance_id=enemy)
    models = present_geometry_models_for_rules_unit(state=state, unit_instance_id=J)

    def gap(unit_id: str) -> float:
        (model,) = present_geometry_models_for_rules_unit(state=state, unit_instance_id=unit_id)
        return min(m.range_to(model) for m in models)

    assert gap(P) > 6
    assert 0 < gap(enemy) < 1
    assert isclose(gap(friendly), 8.999)
    improved = reactions.fail_reroll(hit)
    assert improved is not None
    assert not improved.permission.mandatory
    assert "conditional_hit_reroll" not in improved.source_payload
    assert reactions.fail_reroll(replace(hit, player_id=B)) is None

    # Only change the friendly hull's fixture position. The opposing Titanic stays engaged.
    move_one(state, friendly, 4.398, 55.5)
    assert isclose(gap(friendly), 9.001)
    assert 0 < gap(enemy) < 1
    ordinary = reactions.fail_reroll(hit)
    assert ordinary is not None
    assert ordinary.permission.mandatory
    assert ordinary.source_payload["conditional_hit_reroll"] == {"reroll_unmodified_values": [1]}


def test_chosen_extends_idol_but_not_printed_distance(state: GameState) -> None:
    # The nearest Goremonger is at (14.5,55). Move the emitter just beyond 6 inches.
    move_one(state, P, 4.5, 55)
    assert not rule.active(state, G, cult.RAGE)
    assign_for_mechanic(state, cult.CHOSEN)
    assert rule.active(state, G, cult.RAGE)
    assert not reactions.near_idol(state, G)
    fight(state)
    pay(state, cult.SHADOW, G, {SELECTED_TARGET_UNIT_CONTEXT_KEY: [G]})
    effect = next(e for e in state.persisting_effects if e.source_rule_id == cult.SHADOW.source_id)
    assert isinstance(effect.effect_payload, dict)
    assert effect.effect_payload["attack_threshold"] == 6


def test_redeploy_shares_three_choices_across_both_keywords(state: GameState) -> None:
    from warhammer40k_core.engine.catalog_prebattle_redeploy import (
        catalog_redeploy_permission_for_view,
    )
    from warhammer40k_core.engine.phase import SetupStep
    from warhammer40k_core.engine.prebattle_records import (
        PreBattleActionKind,
        PreBattleActionRecord,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    assign_for_mechanic(state, cult.SLAUGHTER)

    def allowed(unit_id: str) -> bool:
        view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        grant = catalog_redeploy_permission_for_view(state=state, player_id=A, view=view)
        if grant is None:
            return False
        assert grant.maximum_units == 3
        assert grant.ignore_strategic_reserves_limit
        assert grant.allow_strategic_reserves
        return True

    assert not allowed(P)
    assert allowed(J)
    assert allowed(G)
    for i, player in enumerate((B, A, A, A)):
        assert allowed(G)
        state.record_prebattle_action(
            PreBattleActionRecord(
                action_id=f"test-action-{i}",
                game_id=state.game_id,
                player_id=player,
                setup_step=SetupStep.REDEPLOY_UNITS,
                action_kind=PreBattleActionKind.REDEPLOY_TO_STRATEGIC_RESERVES
                if i % 2
                else PreBattleActionKind.REDEPLOY,
                source_rule_id=cult.SLAUGHTER_SOURCE,
                request_id=f"test-request-{i}",
                result_id=f"test-result-{i}",
                unit_instance_id=f"test:redeploy:{i}",
            )
        )
    assert not allowed(J)
    assert not allowed(G)


def test_horde_measures_individual_models_against_engaged_enemy(state: GameState) -> None:
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.fight_resolution import (
        melee_target_unit_ids,
        melee_targeting_permission_sources_for_model_target,
    )

    move_one(state, ENEMY, 14.5, 51.65)
    fight(state)
    pay(state, cult.HORDE, G)
    scenario = battlefield_scenario_for_state(state=state)
    assert ENEMY in melee_target_unit_ids(
        scenario=scenario,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        unit_instance_id=G,
        state=state,
    )
    outcomes = tuple(
        cult.HORDE.source_id
        in melee_targeting_permission_sources_for_model_target(
            scenario=scenario,
            target_unit_instance_id=ENEMY,
            attacker_model_instance_id=m.model_instance_id,
            state=state,
            source_decision_result_id="fight:1",
        )
        for m in state.army_definitions[0].source_unit_by_id(G).own_models
    )
    assert any(outcomes)
    assert not all(outcomes)


def test_destruction_windows_require_attribution_and_correct_component(state: GameState) -> None:
    from warhammer40k_core.engine.destruction_provenance import (
        DestructionSourceKind,
        ModelDestructionAttribution,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedContext

    fight(state)

    def destruction(unit_id: str, killer: str | None, player: str = B) -> UnitDestroyedContext:
        source = ModelDestructionAttribution.for_non_attack(
            destroying_player_id=player,
            source_kind=DestructionSourceKind.ABILITY,
            source_rules_unit_instance_id=killer,
            source_model_instance_id=None,
        )
        data = validate_json_value(source.to_payload())
        assert isinstance(data, dict)
        return UnitDestroyedContext(
            state,
            DecisionController(),
            BattlePhase.FIGHT,
            "event:1",
            data,
            player,
            unit_id,
            A,
            A,
            allows_self_destruction=player == A,
        )

    assert not reactions.vengeance_candidates(destruction(P, ENEMY))
    destroy(state, P)
    assert not reactions.vengeance_candidates(destruction(P, None))
    assert not reactions.vengeance_candidates(destruction(P, J, A))
    assert not reactions.drawn_candidates(destruction(P, ENEMY))
    (offer,) = reactions.vengeance_candidates(destruction(P, ENEMY))
    assert offer.request_template is not None
    assert len(offer.request_template.options) == 2
    destroy(state, J)
    assert not reactions.vengeance_candidates(destruction(J, ENEMY))
    (offer,) = reactions.drawn_candidates(destruction(J, J, A))
    assert offer.request_template is not None
    assert len(offer.request_template.options) == 2


def test_drawn_waits_for_last_attached_model() -> None:
    opening_session = play_cult(stop_after_first_choice=True, attached_jakhals=True)
    state = opening_session.lifecycle.state
    assert state is not None
    from warhammer40k_core.engine.primary_turn_start_event_integrity import (
        validate_turn_start_recorded_events,
    )

    # The casualty scenario has its own queue. Preserve native setup history for
    # muster and turn-start authentication without changing the live facade.
    history = opening_session.lifecycle.decision_controller.to_payload()
    decisions = DecisionController.from_payload(
        {
            "queue": DecisionController().queue.to_payload(),
            "event_log": history["event_log"],
            "records": history["records"],
        }
    )
    state = GameState.from_payload(state.to_payload())
    check_attached_replacement(state, decisions)
    validate_turn_start_recorded_events(
        state=state, event_records=decisions.event_log.records, decision_records=decisions.records
    )


def check_attached_replacement(state: GameState, decisions: DecisionController) -> None:
    from tests.generic_modifier_helpers import generic_effect

    from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
    from warhammer40k_core.engine.unit_destroyed_hooks import (
        UnitDestroyedContext,
        unit_destruction_completion_events_for_phase,
    )

    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.gain_command_points(
        player_id=A,
        amount=2,
        source_id="test:budget",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    state.command_step_state = None
    completed: tuple[tuple[str, dict[str, JsonValue]], ...] = ()
    formation = next(r for r in state.starting_attached_unit_records if r.player_id == A)
    members = dict(formation.starting_model_instance_ids_by_component)
    unit_id = formation.attached_unit_instance_id
    (leader,) = formation.leader_unit_instance_ids
    for model_id in (*members[J], *members[leader]):
        effect_id = f"constructed:cult:{model_id}"
        state.record_persisting_effect(
            generic_effect(
                effect_id=effect_id,
                owner_player_id=B,
                target_unit_instance_ids=(unit_id,),
                target_kind="selected_unit",
                effect_kind="set_contextual_status",
                parameters={"status": "s19_destruction_liability"},
            )
        )
        result = destroy_model_with_rule_reactions(
            state=state,
            decisions=decisions,
            model_instance_id=model_id,
            rules_unit_instance_id=unit_id,
            destroying_player_id=B,
            source_rule_id="constructed:cult:destruction",
            source_effect_ids=(effect_id,),
            source_phase=BattlePhase.SHOOTING,
            source_step="cult:rule-casualty",
            source_result_id=effect_id,
            completion_event_type="cult_casualty_completed",
            completion_event_payload={},
        )
        assert result.status is None
        completed = unit_destruction_completion_events_for_phase(
            state=state, event_log=decisions.event_log, completed_phase=BattlePhase.SHOOTING
        )
        if model_id in members[J]:
            assert not completed
            assert not options(
                state,
                cult.DRAWN,
                {DESTROYED_TARGET_UNIT_CONTEXT_KEY: [J], "destruction_event_id": effect_id},
            )[1]
    assert len(completed) == 1
    event_id, payload = completed[0]
    assert payload["target_unit_instance_id"] == unit_id
    context = UnitDestroyedContext(
        state, decisions, BattlePhase.SHOOTING, event_id, payload, B, unit_id, A, A
    )
    from warhammer40k_core.engine.timing_rule_candidates import resolve_timing_rule_candidates
    from warhammer40k_core.engine.unit_destruction_sequencing import unit_destruction_timing_context

    request = resolve_timing_rule_candidates(
        decisions=decisions,
        context=unit_destruction_timing_context(context),
        discover=lambda: reactions.drawn_candidates(context),
        next_request_id=state.next_decision_request_id,
    )
    assert isinstance(request, DecisionRequest)
    before = state.army_definitions[0].units
    pay_request(state, cult.DRAWN, J, request, decisions)
    (new,) = (u for u in state.army_definitions[0].units if u not in before)
    assert len(new.alive_own_models()) == len(members[J])
    assert "BATTLELINE" in new.keywords
    assert "CHARACTER" not in new.keywords
    assert "ATTACHED_UNIT" not in new.keywords
    for model in new.own_models:
        assert "runtime-attached-unit:bodyguard" not in model.source_ids
        assert "runtime-attached-unit:bodyguard" not in model.keyword_assignment.source_ids
    assert set(new.own_model_ids()).isdisjoint((*members[J], *members[leader]))
    restored = GameState.from_payload(state.to_payload())
    assert restored.reserve_state_for_unit(new.unit_instance_id) is not None

    from warhammer40k_core.engine.army_muster_consistency import validate_mustered_army_consistency
    from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle
    from warhammer40k_core.engine.primary_reserve_entry_lifecycle_integrity import (
        validate_primary_reserve_entry_lifecycle_integrity,
    )

    config = config_for_cult(bodyguard="jakhals")
    bundle = build_runtime_content_bundle(config)
    events = decisions.event_log.records
    records = decisions.records
    validate_mustered_army_consistency(
        state=restored, config=config, event_records=events, decision_records=records
    )
    validate_primary_reserve_entry_lifecycle_integrity(
        state=restored,
        event_records=events,
        decision_records=records,
        stratagem_indexes_by_player_id=bundle.stratagem_indexes_by_player_id,
    )

    restored.battle_round += 1
    validate_primary_reserve_entry_lifecycle_integrity(
        state=restored,
        event_records=events,
        decision_records=records,
        stratagem_indexes_by_player_id=bundle.stratagem_indexes_by_player_id,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError

    with pytest.raises(GameLifecycleError, match="one applied handler"):
        validate_mustered_army_consistency(
            state=restored,
            config=config,
            event_records=tuple(
                ev for ev in events if ev.event_type != "stratagem_handler_applied"
            ),
            decision_records=records,
        )
