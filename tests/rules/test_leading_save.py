from dataclasses import replace
from typing import cast

import pytest

from tests.charge_endpoint_helpers import attached_charge_session
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogIndex,
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
)
from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
    invulnerable_save_descriptor_for_clause,
)
from warhammer40k_core.engine.catalog_datasheet_rule_runtime import CatalogDatasheetRuleRuntime
from warhammer40k_core.engine.damage_allocation import DamageKind, apply_damage_to_model
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.runtime_modifiers import SaveOptionModifierContext
from warhammer40k_core.engine.saves import SaveKind
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
from warhammer40k_core.rules.rule_ir import RuleIR, RuleTargetKind
from warhammer40k_core.rules.rule_parser import parse_rule_ir
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14 as lexicon,
)


def parse(text: str) -> RuleIR:
    return parse_rule_ir(
        source_id="test:conditional-save",
        parsed_text=parse_normalized_tokens(text),
        source_keyword_sequence_parts=lexicon.canonical_datasheet_keyword_sequence_parts(),
    )


@pytest.mark.parametrize(
    ("subject", "value"),
    [
        pytest.param("this model", 4, id="4"),
        pytest.param("this model", 5, id="5"),
        ("the bearer", 5),
        ("the bearer", 6),
    ],
)
def test_leading_save_requires_exact_relationship(subject: str, value: int) -> None:
    ir = parse(
        f"While {subject} is leading a unit, models in that unit have a {value}+ invulnerable save."
    )
    assert ir.is_supported
    (clause,) = ir.clauses
    assert clause.target is not None
    assert clause.target.kind == RuleTargetKind.SELECTED_UNIT
    assert RuleIR.from_payload(ir.to_payload()) == ir
    d = invulnerable_save_descriptor_for_clause(clause)
    assert d is not None
    assert d.target_number == value
    assert d.requires_source_leading
    assert d.requires_equipped_bearer is (subject == "the bearer")
    assert invulnerable_save_descriptor_for_clause(replace(clause, conditions=())) is None
    assert (
        invulnerable_save_descriptor_for_clause(
            replace(clause, target=replace(clause.target, kind=RuleTargetKind.THIS_MODEL))
        )
        is None
    )


@pytest.mark.parametrize(
    "text",
    [
        "While the bearer is leading a unit, models in that unit have a 6+ invulnerable save "
        "against melee attacks.",
        "Models in that unit have a 5+ invulnerable save.",
        "While this model is leading a unit, models in that unit have a 5+ invulnerable save "
        "against ranged attacks.",
        "While this model is leading a unit, models in that unit have a 7+ invulnerable save.",
    ],
)
def test_other_scopes_do_not_bind(text: str) -> None:
    assert all(invulnerable_save_descriptor_for_clause(c) is None for c in parse(text).clauses)


@pytest.mark.parametrize(
    ("subject", "equipped", "gear"),
    [
        pytest.param("this model", False, True, id="False"),
        pytest.param("this model", True, True, id="True"),
        ("the bearer", False, True),
        ("the bearer", True, True),
        ("the bearer", False, False),
    ],
)
def test_leading_save_is_bound_to_its_current_bearer(
    subject: str, equipped: bool, gear: bool
) -> None:
    state = attached_charge_session().lifecycle.state
    assert state is not None
    army, enemy = state.army_definitions
    (group,) = army.attached_units
    unit = next(u for u in army.units if u.unit_instance_id in group.leader_unit_instance_ids)
    (bearer,) = unit.own_models
    guard = next(u for u in army.units if u.unit_instance_id == group.bodyguard_unit_instance_id)
    ir = parse(
        f"While {subject} is leading a unit, models in that unit have a 5+ invulnerable save."
    )
    record = AbilityCatalogRecord(
        record_id="test:crest",
        definition=AbilityDefinition(
            ability_id="test:crest:save",
            name="Leader save",
            source_id=ir.source_id,
            when_descriptor="While leading",
            effect_descriptor="5+ invulnerable save",
            restrictions_descriptor="Equipped bearer",
            timing=AbilityTimingDescriptor(trigger_kind=TimingTriggerKind.DURING_PHASE),
            handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
            replay_payload={"rule_ir": cast(JsonValue, ir.to_payload())},
        ),
        source_kind=AbilitySourceKind.WARGEAR if gear else AbilitySourceKind.DATASHEET,
        datasheet_id=unit.datasheet_id,
        wargear_id=bearer.wargear_ids[0] if equipped else "test:absent" if gear else None,
    )
    indexes = {
        army.player_id: AbilityCatalogIndex.from_records((record,)),
        enemy.player_id: AbilityCatalogIndex.from_records(()),
    }
    bindings = CatalogDatasheetRuleRuntime(
        ability_indexes_by_player_id=indexes, armies=(army, enemy)
    ).save_option_modifier_bindings()
    if not equipped:
        assert not bindings
        return
    (binding,) = bindings
    ctx = SaveOptionModifierContext(
        state=state,
        target_unit_instance_id=group.attached_unit_instance_id,
        allocated_model_instance_id=guard.own_models[0].model_instance_id,
        save_options=(),
    )
    (option,) = binding.handler(ctx)
    assert option.save_kind == SaveKind.INVULNERABLE
    assert option.target_number == 5
    assert option.source_rule_ids == (ir.source_id,)
    assert not binding.handler(
        replace(ctx, allocated_model_instance_id=enemy.units[0].own_models[0].model_instance_id)
    )
    # Keep the same starting formation for the opposite casualty order.
    baseline = state.to_payload()
    assert apply_damage_to_model(
        state=state,
        target_unit_instance_id=group.attached_unit_instance_id,
        model_instance_id=bearer.model_instance_id,
        damage=bearer.current_wounds,
        damage_kind=DamageKind.NORMAL,
    ).destroyed
    assert not binding.handler(ctx)

    survivors = GameState.from_payload(baseline)
    for model in guard.own_models:
        assert apply_damage_to_model(
            state=survivors,
            target_unit_instance_id=group.attached_unit_instance_id,
            model_instance_id=model.model_instance_id,
            damage=model.current_wounds,
            damage_kind=DamageKind.NORMAL,
        ).destroyed
    for snapshot in (survivors, GameState.from_payload(survivors.to_payload())):
        (restored,) = CatalogDatasheetRuleRuntime(
            ability_indexes_by_player_id=indexes, armies=tuple(snapshot.army_definitions)
        ).save_option_modifier_bindings()
        assert restored.handler(
            replace(ctx, state=snapshot, allocated_model_instance_id=bearer.model_instance_id)
        ) == (option,)
        assert not restored.handler(replace(ctx, state=snapshot))
