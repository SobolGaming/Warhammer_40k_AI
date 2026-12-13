"""Focused native Cult choices using the engine's finite options and paid handlers."""

from dataclasses import replace

import pytest
from tests.factions.world_eaters.integration.test_cult_of_blood_two_rounds import (
    config_for_cult,
    play_cult,
)

from warhammer40k_core.core.detachment import StratagemDefinition as Card
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.stratagem_handlers import StratagemHandlerRegistry
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    reactions,
    rule,
    stratagems,
)
from warhammer40k_core.engine.fight_order import FightPhaseState
from warhammer40k_core.engine.fights_first import FightsFirstRegistry
from warhammer40k_core.engine.game_state import GameState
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


@pytest.fixture(scope="module")
def opening() -> GameState:
    session = play_cult(stop_after_first_choice=True)
    state = session.lifecycle.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.COMMAND
    return state


@pytest.fixture
def state(opening: GameState) -> GameState:
    copy = GameState.from_payload(opening.to_payload())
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
    config = config_for_cult()
    assert config.army_catalog is not None
    context, choices = options(state, card, trigger)
    (choice,) = (option for option in choices if token in option.option_id)
    decisions = DecisionController()
    request = create_stratagem_use_decision_request(state=state, context=context, options=choices)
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
    assert reactions.fail_reroll(hit) is not None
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
