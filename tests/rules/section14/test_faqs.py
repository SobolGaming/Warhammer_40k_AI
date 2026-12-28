"""Co-located objective FAQs, source boundary and production policy integration."""

from dataclasses import replace

import pytest

from tests.support.section02_fixtures import Section02Definitions
from tests.support.section13_fixtures import feature
from tests.support.section14_boundaries import boundary_case, move_checkpoint
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.ability_catalog import catalog_ability_records_from_catalog
from warhammer40k_core.engine.attack_sequence_dice_rerolls import (
    _conditional_wound_full_reroll_applies,
)
from warhammer40k_core.engine.catalog_datasheet_rule_runtime import CatalogDatasheetRuleRuntime
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext
from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
from warhammer40k_core.rules.source_data import RuleSourceText


@pytest.mark.parametrize("scope", list(ObjectiveRuleScope))
def test_faq58_marker_alias_is_applied_only_at_non_core_source_boundary(
    scope: ObjectiveRuleScope,
) -> None:
    raw = "This unit is within range of an objective marker you control."
    source = RuleSourceText.from_raw(
        source_id="constructed:s14:alias", raw_text=raw, objective_scope=scope
    )
    assert ("objective marker" not in source.normalized_text) is (
        scope is ObjectiveRuleScope.NON_CORE_RULES
    )
    assert source.raw_text == raw
    assert RuleSourceText.from_payload(source.to_payload()) == source


@pytest.mark.parametrize("terrain", [False, True])
@pytest.mark.parametrize("within", [False, True])
def test_faq43_and_58_native_infractor_producer_reaches_actual_objective_reroll_gate(
    section14_definitions: Section02Definitions,
    terrain: bool,
    within: bool,
) -> None:
    state, unit, enemy = boundary_case(
        section14_definitions, sheet="000004080", phase=BattlePhase.FIGHT
    )
    assert state.mission_setup is not None
    assert state.battlefield_state is not None
    marker = state.mission_setup.objective_markers[0]
    x = marker.x_inches + (0 if within else 12)
    move_checkpoint(state, enemy, x, marker.y_inches)
    if terrain:
        declared = feature(x=marker.x_inches, y=marker.y_inches, width=8, depth=8)
        state.mission_setup = replace(state.mission_setup, terrain_features=(declared,))
        state.replace_battlefield_state(
            replace(state.battlefield_state, terrain_features=(declared,))
        )
    records = tuple(
        r
        for r in catalog_ability_records_from_catalog(section14_definitions.package.army_catalog)
        if r.definition.source_id in {a.source_id for a in unit.datasheet_abilities}
    )
    runtime = CatalogDatasheetRuleRuntime(
        {
            "owner": AbilityCatalogIndex.from_records(records),
            "opponent": AbilityCatalogIndex.from_records(()),
        },
        tuple(state.army_definitions),
    )
    ctx = AttackRerollPermissionContext(
        state=state,
        player_id="owner",
        attacking_unit_instance_id=unit.unit_instance_id,
        attacker_model_instance_id=unit.own_model_ids()[0],
        target_unit_instance_id=enemy.unit_instance_id,
        source_phase=BattlePhase.FIGHT,
        roll_type="attack_sequence.wound",
        timing_window="attack_sequence.wound",
    )
    permissions = tuple(
        p for b in runtime.attack_reroll_permission_bindings() if (p := b.handler(ctx)) is not None
    )
    assert len(permissions) == 1
    conditional = permissions[0].source_payload["conditional_wound_reroll"]
    assert isinstance(conditional, dict)
    assert conditional["full_reroll_if_target_within_objective_range"] is True
    assert (
        _conditional_wound_full_reroll_applies(
            state=state,
            conditional=conditional,
            target_unit_instance_id=enemy.unit_instance_id,
            attacker_keywords=unit.keywords,
        )
        is within
    )


@pytest.mark.parametrize(
    ("owner", "roll", "enemy"),
    [
        ("75dfed1a44bc372bb479b5a1451cf12f8baf82ea003cd6e092fc95f48953e98b", "Wound", False),
        ("313cd8bddc4d35296917d7a86b6999c413fd18c5cecc563cd8e36a94ec007d4e", "Wound", False),
        ("5d2a16130ce95ccaedd479e1474accaaee1c5118922b155e2ee04cbb3885658e", "Wound", True),
        ("61bf098ec19d5c76be0e5c91e3d461aafc27cbf15fb030ec4b522fc87ec3a756", "Hit", True),
        ("8322b1bbbc24dcb0d61f8a085468b7d445143cd6b0487665a7f82917ffd695ae", "Hit", False),
        ("a0f57d7356063866a758c4be56d167a91a1e900f2879ad35ea2262a98966b366", "Wound", True),
    ],
)
def test_unit_objective_reroll_instead(
    owner: str, roll: str, enemy: bool, section14_definitions: Section02Definitions
) -> None:
    from typing import cast

    from warhammer40k_core.engine.abilities import (
        GENERIC_RULE_IR_ABILITY_HANDLER_ID,
        AbilityCatalogRecord,
        AbilityDefinition,
        AbilitySourceKind,
        AbilityTimingDescriptor,
    )
    from warhammer40k_core.engine.attack_sequence import (
        attack_sequence_hit_roll_spec,
        attack_sequence_wound_roll_spec,
    )
    from warhammer40k_core.engine.attack_sequence_dice_rerolls import (
        _source_backed_hit_permission_for_attack,
        _source_backed_wound_permission_for_attack,
    )
    from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
        passive_hit_reroll_descriptor_for_clause,
    )
    from warhammer40k_core.engine.dice import DiceRollManager
    from warhammer40k_core.engine.event_log import JsonValue
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind
    from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
    from warhammer40k_core.rules.rule_compiler import compile_normalized_rule_text
    from warhammer40k_core.rules.rule_ir import RuleIR

    target_phrase = (
        "lf the target"
        if owner == "75dfed1a44bc372bb479b5a1451cf12f8baf82ea003cd6e092fc95f48953e98b"
        else "If the target of that attack"
    )
    qualifier = "an enemy unit " if enemy else ""
    text = (
        f"Each time a model in this unit makes an attack, re-roll a {roll} roll of 1. "
        f"{target_phrase} is {qualifier}within range of an objective marker, "
        f"you can re-roll the {roll} roll instead."
    )

    def compile_text(body: str) -> RuleIR:
        return compile_normalized_rule_text(
            source_id=f"40k-app:v1008:{owner}",
            normalized_text=body,
            parsed_tokens=parse_normalized_tokens(body),
            source_keyword_sequence_parts=("INFANTRY",),
        )

    ir = compile_text(text)
    assert RuleIR.from_payload(ir.to_payload()) == ir
    (clause,) = ir.clauses
    assert passive_hit_reroll_descriptor_for_clause(clause)
    for changed in (
        text.replace("marker,", "marker you control,"),
        text.replace("instead.", "as well."),
    ):
        assert all(
            passive_hit_reroll_descriptor_for_clause(c) is None
            for c in compile_text(changed).clauses
        )
    state, unit, target = boundary_case(
        section14_definitions, sheet="000004080", phase=BattlePhase.FIGHT
    )
    assert state.mission_setup is not None
    marker = state.mission_setup.objective_markers[0]
    record = AbilityCatalogRecord(
        record_id=owner,
        definition=AbilityDefinition(
            ability_id=owner,
            name="Unit reroll",
            source_id=ir.source_id,
            when_descriptor="Attack",
            effect_descriptor="Re-roll",
            restrictions_descriptor="Objective",
            timing=AbilityTimingDescriptor(trigger_kind=TimingTriggerKind.DURING_PHASE),
            handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
            replay_payload={"rule_ir": cast(JsonValue, ir.to_payload())},
        ),
        source_kind=AbilitySourceKind.DATASHEET,
        datasheet_id=unit.datasheet_id,
    )
    runtime = CatalogDatasheetRuleRuntime(
        {
            "owner": AbilityCatalogIndex.from_records((record,)),
            "opponent": AbilityCatalogIndex.from_records(()),
        },
        tuple(state.army_definitions),
    )
    (binding,) = runtime.attack_reroll_permission_bindings()
    kind = "attack_sequence." + roll.lower()
    ctx = AttackRerollPermissionContext(
        state=state,
        player_id="owner",
        attacking_unit_instance_id=unit.unit_instance_id,
        attacker_model_instance_id=unit.own_model_ids()[0],
        target_unit_instance_id=target.unit_instance_id,
        source_phase=BattlePhase.FIGHT,
        roll_type=kind,
        timing_window=kind,
    )
    assert binding.handler(replace(ctx, attacking_unit_instance_id=target.unit_instance_id)) is None
    spec = attack_sequence_hit_roll_spec if roll == "Hit" else attack_sequence_wound_roll_spec
    for within in (False, True):
        move_checkpoint(state, target, marker.x_inches + (0 if within else 12), marker.y_inches)
        grant = binding.handler(ctx)
        assert grant is not None
        for face in range(1, 7):
            dice = DiceRollManager("objective").roll_fixed(
                spec(
                    weapon_profile_id="objective",
                    attack_context_id="objective",
                    attacker_player_id="owner",
                ),
                (face,),
            )
            if roll == "Hit":
                permission = _source_backed_hit_permission_for_attack(
                    state=state,
                    permission_context=grant,
                    roll_state=dice,
                    target_unit_instance_id=target.unit_instance_id,
                )
            else:
                permission = _source_backed_wound_permission_for_attack(
                    state=state,
                    permission_context=grant,
                    roll_state=dice,
                    target_unit_instance_id=target.unit_instance_id,
                    attacker_keywords=unit.keywords,
                )
            assert (permission is not None) is (within or face == 1)
            if permission is not None:
                assert permission.mandatory is (not within)
