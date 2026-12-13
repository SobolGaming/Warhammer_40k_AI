"""Constructed grants exercise shared owners. No live datasheet admission."""

from dataclasses import replace

import pytest

from tests.support.section02_fixtures import LORD_EXULTANT, RANGERS, Section02Definitions
from tests.support.section07_fixtures import boundary_state
from tests.support.section08_fixtures import damage_to_count
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.battle_round_hooks import (
    BattleRoundStartHookRegistry,
    BattleRoundStartRequestContext,
)
from warhammer40k_core.engine.command_leadership import CommandLeadership
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.stratagem_catalog import (
    eleventh_edition_core_stratagem_catalog_records,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import (
    StratagemCostModifierContext,
    StratagemCostModifierRegistry,
)
from warhammer40k_core.engine.stratagems import (
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemTargetKind,
    StratagemUseRecord,
)


def _grant(name: str, clause: str) -> DatasheetAbilityDescriptor:
    identity = name.split(" (")[0].replace(" ", "-")
    return DatasheetAbilityDescriptor(
        ability_id=f"constructed:{identity}",
        name=name,
        source_id=f"test:command:{identity}",
        support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        effect_description=clause,
    )


COMMANDER = _grant(
    "Strategic Commander",
    "At the start of the battle round, if a model with this ability is your WARLORD, gain 1CP.",
)
LEADER = _grant(
    "Tactical Leader (Once per battle round, per army)",
    "When you target this unit with a core stratagem, that use is -1 CP.",
)
RULES = CommandLeadership(
    tactical_source_rule_id=LEADER.source_id,
    strategic_commander=(COMMANDER,),
    tactical_leader=(LEADER,),
)


def _state(definitions: Section02Definitions, sheet: str, *, warlord: bool = True) -> GameState:
    state = boundary_state(definitions, datasheet_id=sheet)
    army = next(a for a in state.army_definitions if a.player_id == "owner")
    unit = army.units[0]
    first = unit.own_models[0]
    if warlord:
        keys = first.keyword_assignment
        first = replace(
            first,
            keyword_assignment=replace(keys, keywords=tuple(sorted({*keys.keywords, "WARLORD"}))),
        )
    unit = replace(
        unit,
        own_models=(first, *unit.own_models[1:]),
        datasheet_abilities=(*unit.datasheet_abilities, COMMANDER, LEADER),
    )
    state.army_definitions[state.army_definitions.index(army)] = replace(army, units=(unit,))
    return state


@pytest.mark.parametrize("sheet", [LORD_EXULTANT, RANGERS])
@pytest.mark.parametrize("status", ["alive", "dead", "non_warlord"])
def test_round_start_only_living_warlord(
    section08_definitions: Section02Definitions, sheet: str, status: str
) -> None:
    state = _state(section08_definitions, sheet, warlord=status != "non_warlord")
    registry = BattleRoundStartHookRegistry.from_bindings(
        RULES.round_bindings(tuple(state.army_definitions))
    )
    if status == "dead":
        damage_to_count(state, 0)
    decisions = DecisionController()
    context = BattleRoundStartRequestContext(state, decisions)
    assert registry.next_request_for(context) is None
    assert registry.next_request_for(context) is None
    assert state.command_point_total("owner") == int(status == "alive")
    assert state.command_point_total("opponent") == 0
    registry.validate_history(state=state, decisions=decisions)
    state.active_player_id = "opponent"
    with pytest.raises(GameLifecycleError, match="first player turn"):
        BattleRoundStartRequestContext(state, decisions)


@pytest.mark.parametrize("sheet", [LORD_EXULTANT, RANGERS])
def test_targeted_core_discount_once_per_army(
    section08_definitions: Section02Definitions, sheet: str
) -> None:
    state = _state(section08_definitions, sheet)
    army = next(a for a in state.army_definitions if a.player_id == "owner")
    unit_id = army.units[0].unit_instance_id
    second = section08_definitions.unit(
        LORD_EXULTANT, identity="zzz-second-bearer", army_id=army.army_id
    )
    second = replace(second, datasheet_abilities=(*second.datasheet_abilities, LEADER))
    unrelated = section08_definitions.unit(RANGERS, identity="unrelated", army_id=army.army_id)
    state.army_definitions[state.army_definitions.index(army)] = replace(
        army, units=(*army.units, second, unrelated)
    )
    registry = StratagemCostModifierRegistry.from_bindings(
        RULES.cost_bindings(tuple(state.army_definitions))
    )
    assert len(registry.bindings) == 1
    definition = next(
        r.definition
        for r in eleventh_edition_core_stratagem_catalog_records()
        if not r.disabled
        and r.definition.target_spec.target_kind is StratagemTargetKind.FRIENDLY_UNIT
        and r.definition.command_point_cost == 1
    )
    assert state.current_battle_phase is not None
    eligibility = StratagemEligibilityContext(
        state.game_id,
        "owner",
        state.battle_round,
        state.current_battle_phase,
        state.active_player_id,
        definition.timing.trigger_kind,
    )
    target = StratagemTargetBinding(StratagemTargetKind.FRIENDLY_UNIT, "owner", unit_id)
    context = StratagemCostModifierContext(state, definition, eligibility, target, None, 1)
    result = registry.modified_command_point_cost_with_sources(context)
    assert result.command_point_cost == 0
    assert registry.modified_command_point_cost(replace(context, base_command_point_cost=0)) == 0
    assert (
        registry.modified_command_point_cost(
            replace(context, definition=replace(definition, source_id="test:non-core"))
        )
        == 1
    )
    assert registry.modified_command_point_cost(replace(context, target_binding=None)) == 1
    assert (
        registry.modified_command_point_cost(
            replace(
                context,
                target_binding=replace(target, target_unit_instance_id=unrelated.unit_instance_id),
            )
        )
        == 1
    )
    other = (
        next(a for a in state.army_definitions if a.player_id == "opponent")
        .units[0]
        .unit_instance_id
    )
    assert (
        registry.modified_command_point_cost(
            replace(
                context,
                target_binding=replace(
                    target, target_player_id="opponent", target_unit_instance_id=other
                ),
            )
        )
        == 1
    )
    # A different bearer consumed this army's allowance earlier in this round.
    prior = StratagemUseRecord(
        use_id="use:other",
        player_id="owner",
        stratagem_id=definition.stratagem_id,
        source_id=definition.source_id,
        battle_round=state.battle_round,
        phase=eligibility.phase,
        active_player_id=state.active_player_id,
        timing_window_id=None,
        request_id="request",
        result_id="result",
        selected_option_id="selected",
        target_binding=replace(target, target_unit_instance_id=second.unit_instance_id),
        targeted_unit_instance_ids=(second.unit_instance_id,),
        affected_unit_instance_ids=(second.unit_instance_id,),
        command_point_cost=0,
        command_point_transaction_id=None,
        handler_id=definition.handler_id,
        command_point_modifier_ids=result.modifier_ids,
        command_point_modifier_source_ids=result.source_ids,
    )
    state.record_stratagem_use(prior)
    assert registry.modified_command_point_cost(context) == 1
    state.battle_round += 1
    later = replace(
        context, eligibility_context=replace(eligibility, battle_round=state.battle_round)
    )
    assert registry.modified_command_point_cost(later) == 0
    damage_to_count(state, 0)
    assert registry.modified_command_point_cost(later) == 1


def test_unbound_and_drifted_grants(section08_definitions: Section02Definitions) -> None:
    state = boundary_state(section08_definitions)
    assert not RULES.round_bindings(tuple(state.army_definitions))
    assert not RULES.cost_bindings(tuple(state.army_definitions))
    state = _state(section08_definitions, LORD_EXULTANT)
    for wrong in (
        replace(LEADER, name="Tactical Leader (Once per battle round, per model)"),
        replace(LEADER, effect_description=LEADER.effect_description.replace("core ", "")),
    ):
        with pytest.raises(GameLifecycleError, match="descriptor drift"):
            replace(RULES, tactical_leader=(wrong,)).cost_bindings(tuple(state.army_definitions))


def test_commander_cap_and_history(section08_definitions: Section02Definitions) -> None:
    from warhammer40k_core.engine.command_points import CommandPointSourceKind

    state = _state(section08_definitions, LORD_EXULTANT)
    state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="test:prior",
        source_kind=CommandPointSourceKind.OTHER,
    )
    registry = BattleRoundStartHookRegistry.from_bindings(
        RULES.round_bindings(tuple(state.army_definitions))
    )
    decisions = DecisionController()
    context = BattleRoundStartRequestContext(state, decisions)
    assert registry.next_request_for(context) is None
    assert state.command_point_total("owner") == 1
    registry.validate_history(state=state, decisions=decisions)
    event = next(
        row for row in decisions.event_log.records if row.event_type == "command_points_gain_capped"
    )
    assert isinstance(event.payload, dict)
    event.payload["requested_amount"] = 2
    with pytest.raises(GameLifecycleError, match="gain history drift"):
        registry.validate_history(state=state, decisions=decisions)
