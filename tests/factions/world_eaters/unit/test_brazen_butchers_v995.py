"""Native source, scope and persistence checks for the two World Eaters detachments."""

import json
from dataclasses import replace
from typing import cast

import pytest
from tests.destruction_occurrence_fixture_helpers import begin_rule_model_destruction_for_fixture
from tests.factions.world_eaters.berzerkers_v995_fixtures import staged_mirror_fight
from tests.factions.world_eaters.brazen_butchers_v995 import (
    muster_request,
    pair_session,
    roster_and_catalog,
)
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.support.section04_fixtures import (
    choose,
    declare_shooting,
    finish_attacks,
    weapon_rows,
)
from tools.generate_berzerkers_development_catalog import (
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import CharacteristicValue
from warhammer40k_core.core.detachment import StratagemDefinition
from warhammer40k_core.core.weapon_profiles import AbilityKind, RangeProfileKind
from warhammer40k_core.engine.army_mustering import validate_roster_legality
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battle_shock import (
    BattleShockTestRequest,
    BattleShockTestRequestPayload,
)
from warhammer40k_core.engine.catalog_modifier_ignore import (
    ModifierIgnoreKind,
    modifier_ignore_permissions_for_subject,
)
from warhammer40k_core.engine.catalog_rule_selected_target_classification import (
    rule_has_post_shoot_hit_target_effect,
)
from warhammer40k_core.engine.catalog_selected_target_history_authority import (
    validate_catalog_selected_target_loaded_source_authority,
)
from warhammer40k_core.engine.damage_allocation import (
    DamageKind,
    DestructionReactionKind,
    DestructionReactionSource,
    apply_damage_to_model,
    model_by_id,
)
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_model
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.modifier_permission_context import ModifierPermissionAttackContext
from warhammer40k_core.engine.movement_keyword_effects import movement_keywords_granted_by_effects
from warhammer40k_core.engine.objective_control import model_objective_control_characteristic
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitFactory
from warhammer40k_core.engine.wargear_selections import WargearSelection
from warhammer40k_core.engine.weapon_abilities import cleave_rule_id, weapon_ability_int_value
from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
from warhammer40k_core.rules.rule_compiler import compile_rule_source_text
from warhammer40k_core.rules.rule_ir import RuleCondition, RuleConditionKind, parameters_from_pairs
from warhammer40k_core.rules.source_data import RuleSourceText
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14 as datasheet_keyword_lexicon,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_brazen_butchers_v995 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as pack,
)

PLAYER = "player-a"
TERMINATORS = "army-a:chaos-terminators-1"
DAEMON_TARGET = "army-b:maulerfiend-1"
CLARITY_FIGHTER = "army-a:maulerfiend-1"
TERROR_TARGET = "army-b:chaos-terminators-1"

SHOOTER = "army-b:forgefiend-1"
RANGED = {
    TERMINATORS: ((59.0, 28.0), (59.0, 29.7), (59.0, 31.4), (57.3, 28.0), (57.3, 29.7)),
    SHOOTER: ((68.0, 29.7),),
}
ENGAGED = {
    TERMINATORS: ((59.0, 28.0), (59.0, 29.7), (59.0, 31.4), (57.3, 28.0), (57.3, 29.7)),
    DAEMON_TARGET: ((61.9, 29.7),),
}
DOUBLE_TERROR = {
    "army-a:maulerfiend-1": ((50.0, 30.0),),
    "army-a:maulerfiend-2": ((55.0, 30.0),),
    TERROR_TARGET: ((52.5, 32.1), (52.5, 33.8), (54.2, 33.8), (50.8, 33.8), (52.5, 35.5)),
}

UPGRADES = (
    pytest.param(source.MURDER_FORGED_ENTITY_ID, "chaos-rhino", "khorne-berzerkers-1", id="entity"),
    pytest.param(source.TALONS_OF_BUTCHERY_ID, "maulerfiend-1", "forgefiend-1", id="talons"),
    pytest.param(
        source.GORE_STAINED_VETERANS_ID, "chaos-terminators-1", "forgefiend-1", id="veterans"
    ),
    pytest.param(
        source.SANCTIFIED_IN_SLAUGHTER_ID, "chaos-terminators-2", "forgefiend-1", id="sanctified"
    ),
)


@pytest.fixture(scope="module")
def opening() -> LocalGameSession:
    session = pair_session()
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.to_payload()
    return session


@pytest.mark.parametrize(
    ("detachment_id", "disposition"),
    [(pack.BRAZEN_ENGINES_ID, "disruption"), (pack.BUTCHERS_OF_KHORNE_ID, "take-and-hold")],
)
def test_october_points_and_catalog_inventory(
    opening: LocalGameSession, detachment_id: str, disposition: str
) -> None:
    state = opening.lifecycle.state
    assert state is not None
    config = opening.lifecycle.config
    detachment = next(
        row for row in config.army_catalog.detachments if row.detachment_id == detachment_id
    )
    assert detachment.detachment_point_cost == 1
    assert detachment.force_disposition_ids == (disposition,)
    assert set(detachment.enhancement_ids) == {
        row.enhancement_id for row in source.upgrade_definitions(detachment_id)
    }
    cards = {card.stratagem_id: card for card in source.STRATAGEMS_BY_DETACHMENT[detachment_id]}
    assert set(detachment.stratagem_ids) == cards.keys()
    bundle = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    for index in bundle.stratagem_indexes_by_player_id.values():
        records = tuple(
            record for record in index.all_records() if record.detachment_id == detachment_id
        )
        assert {record.definition.stratagem_id for record in records} == cards.keys()
        assert all(
            cards[record.definition.stratagem_id].command_point_cost
            == record.definition.command_point_cost
            for record in records
        )
    for army, request in zip(state.army_definitions, config.army_muster_requests, strict=True):
        assert army.roster_legality_report.is_legal
        assert (
            sum(row.points for row in army.unit_points)
            + sum(row.points for row in request.enhancement_point_values)
            == 2_000
        )


@pytest.mark.parametrize(
    ("unit_count", "triple_cannon", "expected_cannons", "expected_cost"),
    [
        pytest.param(1, True, 3, 155, id="one-triple-cannon"),
        pytest.param(2, True, 3, 155, id="two-triple-cannon"),
        pytest.param(1, False, 1, 145, id="mixed-hades"),
    ],
)
def test_forgefiend_mfm_prices_each_ectoplasma_cannon(
    unit_count: int,
    triple_cannon: bool,
    expected_cannons: int,
    expected_cost: int,
) -> None:
    roster, package = roster_and_catalog()
    catalog = package.army_catalog
    request = muster_request(roster, suffix="pricing")
    datasheet_id = "000002638"
    cannon_id = f"{datasheet_id}:ectoplasma-cannon"
    hades_id = f"{datasheet_id}:hades-autocannon"
    forgefiends = tuple(
        selection for selection in request.unit_selections if selection.datasheet_id == datasheet_id
    )[:unit_count]
    head_swap = WargearSelection(
        option_id=f"{datasheet_id}:ectoplasma-cannon-forgefiend-claws:option-2",
        model_profile_id=f"{datasheet_id}:forgefiend",
        wargear_ids=(cannon_id, f"{datasheet_id}:forgefiend-claws"),
    )
    loadout: tuple[WargearSelection, ...] = (head_swap,)
    if triple_cannon:
        arm_swap = WargearSelection(
            option_id=f"{datasheet_id}:ectoplasma-cannons:option-1",
            model_profile_id=head_swap.model_profile_id,
            wargear_ids=(cannon_id,),
        )
        loadout = (*loadout, arm_swap)
    forgefiends = tuple(replace(selection, wargear_selections=loadout) for selection in forgefiends)

    calculation = calculate_mfm_army_points(
        catalog=catalog,
        request=replace(
            request,
            unit_selections=forgefiends,
            points_source_package_id=None,
            unit_points=(),
            enhancement_assignments=(),
            enhancement_point_values=(),
        ),
        source_package=mfm_2026_10.source_package(),
    )
    assert len(calculation.unit_lines) == unit_count
    assert [
        (line.unit_number, line.wargear_points, line.total_points)
        for line in calculation.unit_lines
    ] == [
        (unit_number, expected_cannons * 5, expected_cost)
        for unit_number in range(1, unit_count + 1)
    ]
    assert calculation.total_points == unit_count * expected_cost

    factory = UnitFactory(catalog=catalog, model_geometries=package.model_geometries)
    for selection in forgefiends:
        unit = factory.instantiate_unit(
            army_id=request.army_id,
            selection=selection,
            datasheet=catalog.datasheet_by_id(datasheet_id),
        )
        (model,) = unit.own_models
        assert model.wargear_ids.count(cannon_id) == expected_cannons
        assert model.wargear_ids.count(hades_id) == (0 if triple_cannon else 2)


@pytest.mark.parametrize("unreviewed", ["khorne-daemonkin", "cult-of-blood"])
def test_development_catalog_rejects_unreviewed_selected_detachment(unreviewed: str) -> None:
    roster, _ = roster_and_catalog()
    selection = replace(
        roster.detachment_selection,
        detachment_ids=(pack.BRAZEN_ENGINES_ID, unreviewed),
        enhancement_ids=(),
    )
    unsupported = replace(roster, detachment_selection=selection, enhancement_assignments=())
    with pytest.raises(KeyError, match=unreviewed):
        build_catalog_package(unsupported, retained_source_rows(unsupported))


@pytest.mark.parametrize(("upgrade_id", "unit_id", "invalid_unit_id"), UPGRADES)
def test_upgrade_runtime_and_illegal_bearer(
    opening: LocalGameSession, upgrade_id: str, unit_id: str, invalid_unit_id: str
) -> None:
    checkpoint = opening.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(checkpoint)
    assert session.to_persistence_payload() == checkpoint
    config = session.lifecycle.config
    request = config.army_muster_requests[0]
    assignment = next(
        row for row in request.enhancement_assignments if row.enhancement_id == upgrade_id
    )
    wrong_model = next(
        unit.model_profile_selections[0].model_profile_id
        for unit in request.unit_selections
        if unit.unit_selection_id == invalid_unit_id
    )
    wrong = replace(
        assignment, target_unit_selection_id=invalid_unit_id, model_profile_id=wrong_model
    )
    illegality = validate_roster_legality(
        catalog=config.army_catalog,
        request=replace(
            request,
            enhancement_assignments=tuple(
                wrong if row is assignment else row for row in request.enhancement_assignments
            ),
            enhancement_point_values=tuple(
                replace(row, target_unit_selection_id=invalid_unit_id)
                if row.enhancement_id == upgrade_id
                else row
                for row in request.enhancement_point_values
            ),
        ),
        model_geometries=config.model_geometries,
    )
    assert not illegality.is_legal
    assert any(row.unit_selection_id == invalid_unit_id for row in illegality.violations)
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player(PLAYER)
    assert army is not None
    unit = army.unit_by_id(f"{army.army_id}:{unit_id}")
    runtime = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    if upgrade_id == source.MURDER_FORGED_ENTITY_ID:
        assert source.DAEMON in unit.keywords
        assert all(source.DAEMON in model.keywords for model in unit.own_models)
    elif upgrade_id == source.SANCTIFIED_IN_SLAUGHTER_ID:
        for model in unit.own_models:
            objective_control = model_objective_control_characteristic(
                model,
                state=state,
                unit_instance_id=unit.unit_instance_id,
                battle_shocked=False,
                runtime_modifier_registry=runtime.runtime_modifier_registry,
            )
            assert objective_control.final == 2
    else:
        profile_id = (
            source.MAULERFIEND_FISTS_PROFILE_ID
            if upgrade_id == source.TALONS_OF_BUTCHERY_ID
            else "000002629:accursed-weapon:standard"
        )
        underlying = next(
            profile
            for gear in config.army_catalog.wargear
            for profile in gear.weapon_profiles
            if profile.profile_id == profile_id
        )
        context = WeaponProfileModifierContext(
            state=state,
            source_phase=BattlePhase.FIGHT,
            attacking_unit_instance_id=unit.unit_instance_id,
            attacker_model_instance_id=unit.own_models[0].model_instance_id,
            target_unit_instance_id=DAEMON_TARGET,
            weapon_profile=underlying,
        )
        profile = runtime.runtime_modifier_registry.modified_weapon_profile(context)
        if upgrade_id == source.TALONS_OF_BUTCHERY_ID:
            assert weapon_ability_int_value(profile, AbilityKind.CLEAVE) == 2
        else:
            assert isinstance(profile.skill, CharacteristicValue)
            assert isinstance(underlying.skill, CharacteristicValue)
            assert profile.skill.final == underlying.skill.final - 1


@pytest.mark.parametrize(
    ("upgrade_id", "unit_id"),
    [
        (source.TALONS_OF_BUTCHERY_ID, "maulerfiend-1"),
        (source.GORE_STAINED_VETERANS_ID, "chaos-terminators-1"),
        (source.SANCTIFIED_IN_SLAUGHTER_ID, "chaos-terminators-2"),
    ],
)
def test_upgrade_rejects_roster_selection_without_authenticated_bearer(
    opening: LocalGameSession, upgrade_id: str, unit_id: str
) -> None:
    session = opening.fork()
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player(PLAYER)
    assert army is not None
    unit = army.unit_by_id(f"{army.army_id}:{unit_id}")
    assignment = next(
        row for row in army.enhancement_assignments if row.enhancement_id == upgrade_id
    )
    config = session.lifecycle.config
    bundle = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )

    # The roster selection and points ledger still name this unit. Its selected model is absent.
    missing_bearer = replace(assignment, model_index=len(unit.own_models) + 1)
    drifted_army = replace(
        army,
        enhancement_assignments=tuple(
            missing_bearer if row is assignment else row for row in army.enhancement_assignments
        ),
    )
    state.replace_army_definitions(
        [drifted_army if row is army else row for row in state.army_definitions]
    )
    message = "selected model is absent from source inventory"
    if upgrade_id == source.SANCTIFIED_IN_SLAUGHTER_ID:
        with pytest.raises(GameLifecycleError, match=message):
            model_objective_control_characteristic(
                unit.own_models[0],
                state=state,
                unit_instance_id=unit.unit_instance_id,
                battle_shocked=False,
                runtime_modifier_registry=bundle.runtime_modifier_registry,
            )
        return
    profile_id = (
        source.MAULERFIEND_FISTS_PROFILE_ID
        if upgrade_id == source.TALONS_OF_BUTCHERY_ID
        else "000002629:accursed-weapon:standard"
    )
    profile = next(
        profile
        for gear in config.army_catalog.wargear
        for profile in gear.weapon_profiles
        if profile.profile_id == profile_id
    )
    context = WeaponProfileModifierContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id=unit.unit_instance_id,
        attacker_model_instance_id=unit.own_models[0].model_instance_id,
        target_unit_instance_id=DAEMON_TARGET,
        weapon_profile=profile,
    )
    with pytest.raises(GameLifecycleError, match=message):
        bundle.runtime_modifier_registry.modified_weapon_profile(context)


@pytest.mark.parametrize(
    ("upgrade_id", "unit_id"),
    [
        (source.GORE_STAINED_VETERANS_ID, TERMINATORS),
        (source.SANCTIFIED_IN_SLAUGHTER_ID, "army-a:chaos-terminators-2"),
    ],
)
def test_squad_upgrade_survives_ordinary_champion_casualty(
    opening: LocalGameSession, upgrade_id: str, unit_id: str
) -> None:
    session = staged_mirror_fight(
        opening, fixture_id="butchers-squad-casualty", positions={}, command_points={}
    )
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player(PLAYER)
    assert army is not None
    squad = army.unit_by_id(unit_id)
    assignment = next(
        row for row in army.enhancement_assignments if row.enhancement_id == upgrade_id
    )
    champion = enhancement_bearer_model(army, assignment=assignment)
    assert "CHARACTER" not in champion.keywords
    survivor = next(model for model in squad.own_models if model != champion)
    config = session.lifecycle.config
    registry = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    ).runtime_modifier_registry
    profile = next(
        profile
        for gear in config.army_catalog.wargear
        for profile in gear.weapon_profiles
        if profile.profile_id == "000002629:accursed-weapon:standard"
    )

    def delta(model: ModelInstance) -> int:
        if upgrade_id == source.SANCTIFIED_IN_SLAUGHTER_ID:
            modified = model_objective_control_characteristic(
                model,
                state=state,
                unit_instance_id=unit_id,
                battle_shocked=False,
                runtime_modifier_registry=registry,
            ).final
            base = model_objective_control_characteristic(model, battle_shocked=False).final
            return modified - base
        modified_profile = registry.modified_weapon_profile(
            WeaponProfileModifierContext(
                state=state,
                source_phase=BattlePhase.FIGHT,
                attacking_unit_instance_id=unit_id,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id=DAEMON_TARGET,
                weapon_profile=profile,
            )
        )
        assert isinstance(modified_profile.skill, CharacteristicValue)
        assert isinstance(profile.skill, CharacteristicValue)
        return modified_profile.skill.final - profile.skill.final

    expected_delta = (
        source.SANCTIFIED_IN_SLAUGHTER_OC_DELTA
        if upgrade_id == source.SANCTIFIED_IN_SLAUGHTER_ID
        else source.GORE_STAINED_VETERANS_SKILL_DELTA
    )
    assert delta(survivor) == expected_delta
    result = apply_damage_to_model(
        state=state,
        target_unit_instance_id=unit_id,
        model_instance_id=champion.model_instance_id,
        damage=champion.current_wounds,
        damage_kind=DamageKind.NORMAL,
    )
    assert result.destroyed
    assert state.battlefield_state is not None
    assert champion.model_instance_id in state.battlefield_state.removed_model_ids
    assert model_by_id(state=state, model_instance_id=survivor.model_instance_id).is_alive
    assert delta(survivor) == expected_delta

    for model in squad.own_models:
        if model == champion:
            continue
        assert apply_damage_to_model(
            state=state,
            target_unit_instance_id=unit_id,
            model_instance_id=model.model_instance_id,
            damage=model.current_wounds,
            damage_kind=DamageKind.NORMAL,
        ).destroyed
    assert delta(model_by_id(state=state, model_instance_id=survivor.model_instance_id)) == 0


@pytest.mark.parametrize("retain", [True, False], ids=("retained", "declined"))
def test_talons_follow_authenticated_fight_on_death_until_removal(
    opening: LocalGameSession, retain: bool
) -> None:
    session = staged_mirror_fight(
        opening,
        fixture_id="talons-retained-fight",
        positions={
            CLARITY_FIGHTER: DOUBLE_TERROR[CLARITY_FIGHTER],
            TERROR_TARGET: DOUBLE_TERROR[TERROR_TARGET],
        },
        command_points={},
        active_player="player-b",
    )
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player(PLAYER)
    assert army is not None
    bearer = army.unit_by_id(CLARITY_FIGHTER).own_models[0]
    model_id = bearer.model_instance_id
    retention_id = "fixture:talons-fight-on-death"
    state.record_model_destruction_reaction_sources(
        model_instance_id=model_id,
        sources=(
            DestructionReactionSource(
                source_id=retention_id,
                source_rule_id=retention_id,
                reaction_kind=DestructionReactionKind.FIGHT_ON_DEATH,
            ),
        ),
    )
    config = session.lifecycle.config
    registry = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    ).runtime_modifier_registry
    fists = next(
        profile
        for gear in config.army_catalog.wargear
        for profile in gear.weapon_profiles
        if profile.profile_id == source.MAULERFIEND_FISTS_PROFILE_ID
    )

    def cleave(candidate: GameState) -> int | None:
        profile = registry.modified_weapon_profile(
            WeaponProfileModifierContext(
                state=candidate,
                source_phase=BattlePhase.FIGHT,
                attacking_unit_instance_id=CLARITY_FIGHTER,
                attacker_model_instance_id=model_id,
                target_unit_instance_id=TERROR_TARGET,
                weapon_profile=fists,
            )
        )
        return weapon_ability_int_value(profile, AbilityKind.CLEAVE)

    assert cleave(state) == source.TALONS_OF_BUTCHERY_CLEAVE
    enemy = state.army_definition_for_player("player-b")
    assert enemy is not None
    killer = enemy.unit_by_id(TERROR_TARGET).own_models[0]
    casualty = begin_rule_model_destruction_for_fixture(
        state=state,
        decisions=session.lifecycle.decision_controller,
        model_id=model_id,
        destroying_player_id="player-b",
        source_unit_id=TERROR_TARGET,
        source_model_id=killer.model_instance_id,
    )
    assert casualty.status is not None
    request = casualty.status.decision_request
    assert request is not None
    assert request.decision_type == "select_destruction_reaction"
    assert not model_by_id(state=state, model_instance_id=model_id).is_alive
    assert state.battlefield_state is not None
    assert state.battlefield_state.model_placement_or_none(model_id) is not None
    assert cleave(state) is None

    choose(session, request, retention_id if retain else "decline_destruction_reaction")
    replay_start = None
    for _ in range(60):
        state = session.lifecycle.state
        assert state is not None
        assert state.battlefield_state is not None
        if model_id in state.battlefield_state.removed_model_ids:
            break
        request = pending_request(session)
        if request.actor_id == PLAYER and request.decision_type == "submit_melee_declaration":
            assert retain
            assert not model_by_id(state=state, model_instance_id=model_id).is_alive
            assert cleave(state) == source.TALONS_OF_BUTCHERY_CLEAVE
            replay_start = session.lifecycle.to_payload()
            session = LocalGameSession(GameLifecycle.from_payload(replay_start))
            assert session.lifecycle.to_payload() == replay_start
            restored = session.lifecycle.state
            assert restored is not None
            assert cleave(restored) == source.TALONS_OF_BUTCHERY_CLEAVE
            submit_fixture_request(session, request)
            fight = restored.fight_phase_state
            assert fight is not None
            assert fight.attack_sequence is not None
            (pool,) = tuple(
                pool
                for pool in fight.attack_sequence.attack_pools
                if pool.weapon_profile_id == source.MAULERFIEND_FISTS_PROFILE_ID
            )
            assert cleave_rule_id(source.TALONS_OF_BUTCHERY_CLEAVE) in pool.targeting_rule_ids
        else:
            submit_fixture_request(session, request)
    else:
        pytest.fail("Maulerfiend destruction did not reach final removal.")

    assert cleave(state) is None
    if retain:
        assert replay_start is not None
        artifact = ReplayArtifact.capture(
            artifact_id="talons-retained-fight",
            initial_lifecycle_payload=replay_start,
            final_lifecycle=session.lifecycle,
        )
        replay = ReplayRunner(artifact).run()
        assert replay.reproduced_exactly, replay.diagnostics
    else:
        assert replay_start is None


@pytest.mark.parametrize(("scope", "admitted"), [("turn", True), ("phase", False)])
def test_post_shoot_selected_target_frequency_is_scoped_to_supported_timing(
    scope: str, admitted: bool
) -> None:
    rule = compile_rule_source_text(
        RuleSourceText.from_raw(
            objective_scope=ObjectiveRuleScope.CORE_RULES,
            source_id="test:post-shoot:selected-target",
            raw_text=(
                "In your Shooting phase, after this model has shot, select one enemy unit that "
                "was hit by one or more of those attacks. That unit must take a Battle-shock test."
            ),
        ),
        source_keyword_sequence_parts=(
            datasheet_keyword_lexicon.canonical_datasheet_keyword_sequence_parts()
        ),
    ).rule_ir
    assert rule_has_post_shoot_hit_target_effect(rule)
    (selection,) = (
        clause
        for clause in rule.clauses
        if clause.template_id == "phase17c:selected-target-constraint"
    )
    frequency = RuleCondition(
        kind=RuleConditionKind.FREQUENCY_LIMIT,
        parameters=parameters_from_pairs(
            (
                ("maximum_uses", 1),
                ("scope", scope),
                ("subject", "selected_target_unit"),
            )
        ),
        source_span=selection.source_span,
    )
    scoped_rule = replace(
        rule,
        clauses=tuple(
            replace(clause, conditions=(*clause.conditions, frequency))
            if clause is selection
            else clause
            for clause in rule.clauses
        ),
    )
    assert rule_has_post_shoot_hit_target_effect(scoped_rule) is admitted


@pytest.mark.parametrize("accept", [True, False], ids=("accept", "decline"))
def test_rampaging_terrors_selects_an_enemy_only_once_per_phase(
    opening: LocalGameSession, accept: bool
) -> None:
    session = staged_mirror_fight(
        opening,
        fixture_id="rampaging-terrors",
        positions=DOUBLE_TERROR,
        command_points={},
    )
    initial = session.lifecycle.to_payload()
    offered = 0
    adamantine = False
    for _ in range(24):
        request = pending_request(session)
        if request.decision_type in {
            "select_fight_activation",
            "submit_movement_proposal",
            "submit_melee_declaration",
        }:
            break
        if (
            isinstance(request.payload, dict)
            and request.payload.get("source_rule_id") == (source.RAMPAGING_TERRORS_SOURCE_ID)
            and request.actor_id == PLAYER
        ):
            offered += 1
            assert request.payload["available_target_unit_instance_ids"] == [TERROR_TARGET]
            checkpoint = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(checkpoint)
            with pytest.raises(DecisionError, match="not in the finite action space"):
                session.submit_option(
                    request_id=request.request_id,
                    result_id=f"{request.request_id}:invalid",
                    option_id="unengaged-enemy",
                )
            (option,) = (
                option
                for option in request.options
                if option.option_id.endswith(":decline") != accept
            )
            result = session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:terror",
                option_id=option.option_id,
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID, result.to_payload()
        else:
            if isinstance(request.payload, dict):
                adamantine |= request.payload.get("hook_id") == pack.ADAMANTINE_AVALANCHE_SOURCE_ID
            submit_fixture_request(session, request)
    else:
        pytest.fail("Fight start did not finish.")

    assert adamantine

    assert offered == (1 if accept else 2)
    results = [
        event.payload
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == "catalog_selected_target_battle_shock_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("source_rule_id") == source.RAMPAGING_TERRORS_SOURCE_ID
        and event.payload.get("target_unit_instance_id") == TERROR_TARGET
    ]
    assert len(results) == int(accept)
    if accept:
        (event,) = results
        shock_result = event["battle_shock_result"]
        assert isinstance(shock_result, dict)
        modified = shock_result["modified_roll"]
        assert isinstance(modified, dict)
        raw = modified["unmodified"]
        assert isinstance(raw, dict)
        unmodified = raw["value"]
        assert isinstance(unmodified, int)
        assert shock_result["total"] == unmodified - 1
    artifact = ReplayArtifact.capture(
        artifact_id="rampaging-terrors",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def _forged_engagement_request(
    request: DecisionRequest, *, unused_target: str, distant_target: str | None
) -> DecisionRequest:
    payload = cast(dict[str, JsonValue], request.payload)
    entries = cast(list[dict[str, str]], payload["available_catalog_selected_target_options"])
    (unused_entry,) = (row for row in entries if row["target_unit_instance_id"] == unused_target)
    (unused_option,) = (
        row for row in request.options if row.option_id == unused_entry["option_id"]
    )
    options = tuple(option for option in request.options if option != unused_option)
    rewritten_entries = [row for row in entries if row != unused_entry]
    if distant_target is not None:
        forged_option = replace(
            unused_option,
            option_id=unused_option.option_id.replace(unused_target, distant_target),
            label=f"Select {distant_target}",
            payload=validate_json_value(
                json.loads(json.dumps(unused_option.payload).replace(unused_target, distant_target))
            ),
        )
        options = (*request.options, forged_option)
        rewritten_entries = [
            *entries,
            {"option_id": forged_option.option_id, "target_unit_instance_id": distant_target},
        ]
    rewritten_entries.sort(key=lambda row: row["option_id"])
    return replace(
        request,
        options=tuple(sorted(options, key=lambda option: option.option_id)),
        payload=validate_json_value(
            {
                **payload,
                "available_target_unit_instance_ids": [
                    row["target_unit_instance_id"] for row in rewritten_entries
                ],
                "available_catalog_selected_target_options": rewritten_entries,
            }
        ),
    )


def test_rampaging_terrors_reconstructs_both_engaged_enemies_from_history(
    opening: LocalGameSession,
) -> None:
    second_enemy = "army-b:chaos-terminators-2"
    session = staged_mirror_fight(
        opening,
        fixture_id="rampaging-terrors-history",
        positions={
            CLARITY_FIGHTER: DOUBLE_TERROR[CLARITY_FIGHTER],
            TERROR_TARGET: DOUBLE_TERROR[TERROR_TARGET],
            second_enemy: ((47.5, 27.9), (47.5, 26.2), (45.8, 26.2), (49.2, 26.2), (47.5, 24.5)),
        },
        command_points={},
    )
    initial = session.lifecycle.to_payload()
    for _ in range(24):
        offer = pending_request(session)
        if (
            offer.actor_id == PLAYER
            and isinstance(offer.payload, dict)
            and offer.payload.get("source_rule_id") == source.RAMPAGING_TERRORS_SOURCE_ID
        ):
            break
        submit_fixture_request(session, offer)
    else:
        pytest.fail("Fight start did not offer Rampaging Terrors.")
    assert isinstance(offer.payload, dict)
    assert set(cast(list[str], offer.payload["available_target_unit_instance_ids"])) == {
        TERROR_TARGET,
        second_enemy,
    }
    (accepted,) = (option for option in offer.options if option.label == f"Select {TERROR_TARGET}")
    status = session.submit_option(
        request_id=offer.request_id,
        result_id=f"{offer.request_id}:history",
        option_id=accepted.option_id,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    artifact = ReplayArtifact.capture(
        artifact_id="rampaging-terrors-history",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly

    state = session.lifecycle.state
    assert state is not None
    controller = session.lifecycle.decision_controller
    events = controller.event_log.records
    decisions = controller.records
    (source_decision,) = (row for row in decisions if row.request.request_id == offer.request_id)
    (request_index,) = (
        index
        for index, event in enumerate(events)
        if event.event_type == "battle_shock_test_requested"
        and isinstance(event.payload, dict)
        and event.payload.get("source_rule_id") == source.RAMPAGING_TERRORS_SOURCE_ID
    )
    request_base = cast(dict[str, JsonValue], events[request_index].payload).copy()
    shock = BattleShockTestRequest.from_payload(
        cast(BattleShockTestRequestPayload, request_base.pop("battle_shock_test_request"))
    )
    bundle = build_runtime_content_bundle_for_armies(
        config=session.lifecycle.config, armies=tuple(state.army_definitions)
    )
    for distant_target in (None, SHOOTER):
        forged_request = _forged_engagement_request(
            offer, unused_target=second_enemy, distant_target=distant_target
        )
        forged_record = replace(source_decision, request=forged_request)
        # Keep the request and decision ledger mutually consistent.
        forged_events = tuple(
            replace(event, payload=cast(JsonValue, forged_request.to_payload()))
            if event.event_type == "decision_requested" and event.payload == offer.to_payload()
            else replace(event, payload=cast(JsonValue, forged_record.to_payload()))
            if event.event_type == "decision_recorded"
            and event.payload == source_decision.to_payload()
            else event
            for event in events
        )
        with pytest.raises(GameLifecycleError, match="engagement inventory drifted"):
            validate_catalog_selected_target_loaded_source_authority(
                state=state,
                event_records=forged_events,
                decision_records=tuple(
                    forged_record if row is source_decision else row for row in decisions
                ),
                request_event_index=request_index,
                request=shock,
                source_decision_record=forged_record,
                request_base=request_base,
                runtime_content_bundle=bundle,
            )


@pytest.mark.parametrize(
    ("card_id", "unit_id"),
    [
        (source.APOPLECTIC_CLARITY.stratagem_id, CLARITY_FIGHTER),
        (source.FOCUSED_FEROCITY.stratagem_id, TERMINATORS),
        (source.A_TROPHY_FOR_THE_THRONE.stratagem_id, TERMINATORS),
    ],
)
@pytest.mark.parametrize("accept", [True, False], ids=("accept", "decline"))
def test_fight_card_accept_decline_wrong_target_and_replay(
    opening: LocalGameSession, card_id: str, unit_id: str, accept: bool
) -> None:
    session = staged_mirror_fight(
        opening,
        fixture_id=card_id,
        positions=(
            {unit_id: DOUBLE_TERROR[unit_id], TERROR_TARGET: DOUBLE_TERROR[TERROR_TARGET]}
            if unit_id == CLARITY_FIGHTER
            else ENGAGED
        ),
        command_points={PLAYER: 1},
        active_player="player-b" if unit_id == CLARITY_FIGHTER else PLAYER,
    )
    initial = session.lifecycle.to_payload()
    for _ in range(24):
        request = pending_request(session)
        option_id = f"use-stratagem:{card_id}:target:{unit_id}"
        options = {option.option_id for option in request.options}
        if option_id in options:
            session = _resolve_card(
                session, request, card_id=card_id, unit_id=unit_id, accept=accept
            )
            break
        if DECLINE_STRATAGEM_WINDOW_OPTION_ID in options:
            option = DECLINE_STRATAGEM_WINDOW_OPTION_ID
        elif request.decision_type == "select_faction_rule_fight_phase_start_option":
            option = next(
                (value for value in options if value.endswith(":decline")),
                request.options[0].option_id,
            )
        else:
            submit_fixture_request(session, request)
            continue
        session.submit_option(
            request_id=request.request_id, option_id=option, result_id=f"{request.request_id}:skip"
        )
    else:
        pytest.fail(f"Fight never offered {card_id}.")
    state = session.lifecycle.state
    assert state is not None
    uses = tuple(row for row in state.stratagem_use_records if row.stratagem_id == card_id)
    assert len(uses) == int(accept)
    if accept:
        (use,) = uses
        assert use.targeted_unit_instance_ids == (unit_id,)
        assert use.command_point_cost == 1
        assert any(effect.source_rule_id == use.source_id for effect in state.persisting_effects)
    _assert_fight_effect(session, card_id, unit_id, accept=accept)
    artifact = ReplayArtifact.capture(
        artifact_id=card_id, initial_lifecycle_payload=initial, final_lifecycle=session.lifecycle
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def _assert_fight_effect(
    session: LocalGameSession, card_id: str, unit_id: str, *, accept: bool
) -> None:
    state = session.lifecycle.state
    assert state is not None
    config = session.lifecycle.config
    runtime = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    if card_id == source.APOPLECTIC_CLARITY.stratagem_id:
        _assert_clarity(session, player_id=PLAYER, unit_id=unit_id, accept=accept)
        return
    owner = state.army_definition_for_player(PLAYER)
    assert owner is not None
    attacker = owner.unit_by_id(unit_id).own_models[0].model_instance_id
    weapon = next(
        profile
        for gear in config.army_catalog.wargear
        for profile in gear.weapon_profiles
        if profile.profile_id == "000002629:accursed-weapon:standard"
    )
    registry = runtime.runtime_modifier_registry
    if card_id == source.FOCUSED_FEROCITY.stratagem_id:
        modified = registry.modified_weapon_profile(
            WeaponProfileModifierContext(
                state, BattlePhase.FIGHT, unit_id, attacker, DAEMON_TARGET, weapon
            )
        )
        base_attacks = weapon.attack_profile.fixed_attacks
        assert base_attacks is not None
        assert modified.attack_profile.fixed_attacks == base_attacks + int(accept)
    else:
        for target, valid in ((DAEMON_TARGET, True), (TERROR_TARGET, False)):
            modifiers = registry.wound_roll_modifiers(
                WoundRollModifierContext(
                    state, BattlePhase.FIGHT, unit_id, attacker, target, weapon, 5, 5
                )
            )
            assert tuple(
                modifier.operand
                for modifier in modifiers
                if modifier.source_id == source.A_TROPHY_FOR_THE_THRONE.source_id
            ) == ((1,) if accept and valid else ())


def _assert_clarity(
    session: LocalGameSession, *, player_id: str, unit_id: str, accept: bool
) -> None:
    state = session.lifecycle.state
    assert state is not None
    config = session.lifecycle.config
    runtime = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    phase = state.current_battle_phase
    assert phase is BattlePhase.SHOOTING or phase is BattlePhase.FIGHT
    owner = state.army_definition_for_player(player_id)
    assert owner is not None
    model = owner.unit_by_id(unit_id).own_models[0]
    weapon = next(
        profile
        for gear in config.army_catalog.wargear
        if gear.wargear_id in model.wargear_ids
        for profile in gear.weapon_profiles
        if (profile.range_profile.kind is RangeProfileKind.MELEE) == (phase is BattlePhase.FIGHT)
    )
    context = ModifierPermissionAttackContext(
        attacking_unit_instance_id=unit_id,
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id=TERROR_TARGET if phase is BattlePhase.FIGHT else TERMINATORS,
        subject_role="attacker",
        source_phase=phase,
        weapon_profile=weapon,
        attack_strength=None,
        target_toughness=None,
    )
    for kind in (
        ModifierIgnoreKind.BALLISTIC_SKILL_CHARACTERISTIC,
        ModifierIgnoreKind.WEAPON_SKILL_CHARACTERISTIC,
        ModifierIgnoreKind.HIT_ROLL,
        ModifierIgnoreKind.WOUND_ROLL,
        ModifierIgnoreKind.DAMAGE_ROLL,
    ):
        permissions = modifier_ignore_permissions_for_subject(
            state=state,
            ability_index=runtime.ability_indexes_by_player_id[player_id],
            unit_instance_id=unit_id,
            model_instance_id=model.model_instance_id,
            weapon_profile_id=weapon.profile_id,
            kind=kind,
            attack_context=context,
        )
        assert any(row.source_id == source.APOPLECTIC_CLARITY.source_id for row in permissions) is (
            accept and kind is not ModifierIgnoreKind.DAMAGE_ROLL
        )


def _resolve_card(
    session: LocalGameSession,
    request: DecisionRequest,
    *,
    card_id: str,
    unit_id: str,
    accept: bool,
) -> LocalGameSession:
    checkpoint = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(checkpoint)
    assert session.to_persistence_payload() == checkpoint
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            result_id=f"{request.request_id}:invalid",
            option_id=f"use-stratagem:{card_id}:target:wrong-unit",
        )
    choose(
        session,
        request,
        f"use-stratagem:{card_id}:target:{unit_id}"
        if accept
        else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    )
    return session


@pytest.mark.parametrize(
    ("card", "unit_id"),
    [
        (source.TRAIL_OF_DESTRUCTION, "army-a:maulerfiend-1"),
        (source.APOPLECTIC_CLARITY, SHOOTER),
        (source.WRATH_BEYOND_REASON, TERMINATORS),
    ],
    ids=("trail", "shooting-clarity", "wrath"),
)
@pytest.mark.parametrize("accept", [True, False], ids=("accept", "decline"))
def test_movement_and_shooting_cards(
    opening: LocalGameSession, card: StratagemDefinition, unit_id: str, accept: bool
) -> None:
    moving = card is source.TRAIL_OF_DESTRUCTION
    retaliating = card is source.WRATH_BEYOND_REASON
    owner = PLAYER if moving or retaliating else "player-b"
    session = staged_mirror_fight(
        opening,
        fixture_id=card.stratagem_id,
        positions=RANGED,
        command_points={owner: card.command_point_cost},
        phase=BattlePhase.MOVEMENT if moving else BattlePhase.SHOOTING,
        active_player=PLAYER if moving else "player-b",
    )
    initial = session.lifecycle.to_payload()
    base_damage: int | None = None
    if moving:
        request = pending_request(session)
        assert request.decision_type == "select_movement_unit"
        choose(session, request, unit_id)
        request = pending_request(session)
        if request.decision_type == "select_movement_action":
            choose(session, request, "normal_move")
            request = pending_request(session)
    else:
        request = pending_request(session)
        while request.decision_type in {"start_mission_action", "use_stratagem"}:
            choose(
                session,
                request,
                "continue_to_shooting"
                if request.decision_type == "start_mission_action"
                else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            )
            request = pending_request(session)
        assert request.decision_type == "select_shooting_unit"
        choose(session, request, SHOOTER)
        request = pending_request(session)
        if retaliating:
            assert request.decision_type == "select_shooting_type"
            choose(session, request, "normal")
            request = pending_request(session)
            assert request.decision_type == "submit_shooting_declaration"
            weapon = weapon_rows(request)[0]
            profile = next(
                profile
                for gear in session.lifecycle.config.army_catalog.wargear
                for profile in gear.weapon_profiles
                if profile.profile_id == weapon["weapon_profile_id"]
            )
            base_damage = profile.damage_profile.fixed_damage
            declare_shooting(session, request, [weapon], [TERMINATORS])
            request = pending_request(session)

    assert request.actor_id == owner
    assert f"use-stratagem:{card.stratagem_id}:target:{unit_id}" in {
        item.option_id for item in request.options
    }
    session = _resolve_card(
        session, request, card_id=card.stratagem_id, unit_id=unit_id, accept=accept
    )
    state = session.lifecycle.state
    assert state is not None
    uses = tuple(
        row for row in state.stratagem_use_records if row.stratagem_id == card.stratagem_id
    )
    assert len(uses) == int(accept)
    if accept:
        (use,) = uses
        assert use.targeted_unit_instance_ids == (unit_id,)
        assert use.command_point_cost == card.command_point_cost
    effects = tuple(
        effect for effect in state.persisting_effects if effect.source_rule_id == card.source_id
    )
    if moving:
        keyword_grants = movement_keywords_granted_by_effects(effects, owner_player_id=owner)
        assert keyword_grants == ((source.MOBILE,) if accept else ())
    if card is source.APOPLECTIC_CLARITY:
        _assert_clarity(session, player_id=owner, unit_id=unit_id, accept=accept)
    if retaliating:
        finish_attacks(session)
        assert base_damage is not None
        assert base_damage > 1
        damage_amounts: set[int] = set()
        for event in session.lifecycle.decision_controller.event_log.records:
            if event.event_type != "attack_sequence_step" or not isinstance(event.payload, dict):
                continue
            if event.payload.get("step") != "damage":
                continue
            step = event.payload.get("payload")
            assert isinstance(step, dict)
            damage = step.get("damage_application")
            if isinstance(damage, dict) and damage.get("target_unit_instance_id") == TERMINATORS:
                amount = damage["requested_damage"]
                assert isinstance(amount, int)
                damage_amounts.add(amount)
        assert damage_amounts == {base_damage - int(accept)}
        assert all(effect.source_rule_id != card.source_id for effect in state.persisting_effects)
    artifact = ReplayArtifact.capture(
        artifact_id=card.stratagem_id,
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly
