"""Whole-card gates for a physical round-one victim and a unit battle mark."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_clause_is_supported_tracked_target_destroyed_reselect as replacement,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_clause_is_supported_tracked_target_selection as selection,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_tracked_target_supported_attack_roll_pairs_for_clause as pairs,
)
from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
from warhammer40k_core.rules.rule_compiler import compile_normalized_rule_text
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRError, parameter_payload
from warhammer40k_core.rules.text_normalization import normalize_rule_text

VICTIM = "b92b97f82855406fcc500a789d94ae78927d764973c027f3a47e70ec4bb725a2"
MARK = "cc93ec883c7511c0a3497af5afea3bfc2d79aa73c6c774c3a214618c4fd06646"


@pytest.mark.parametrize(
    ("owner", "text", "roll", "physical"),
    [
        (
            VICTIM,
            "At the start of the first battle round, select one unit from your opponent's army "
            "to be this model's victim. Each time this model makes an attack that targets "
            "its victim, "
            "you can re-roll the Wound roll. Each time this model's victim is destroyed, "
            "select one "
            "new enemy unit to be this model's victim.",
            "wound",
            True,
        ),
        (
            MARK,
            "At the start of the battle, select one unit from your opponent's army. Until the end "
            "of the battle, each time a model in this unit makes an attack that targets that unit, "
            "you can re-roll the Hit roll.",
            "hit",
            False,
        ),
    ],
)
def test_tracked_attack_references(owner: str, text: str, roll: str, physical: bool) -> None:
    from warhammer40k_core.rules.tracked_attack_reroll_source import bind_tracked_attack_rerolls

    normalized = normalize_rule_text(text)
    raw = compile_normalized_rule_text(
        source_id="40k-app:v1008:" + owner,
        normalized_text=normalized,
        parsed_tokens=parse_normalized_tokens(normalized),
        source_keyword_sequence_parts=("VEHICLE",),
    )
    assert not raw.is_supported
    rule = bind_tracked_attack_rerolls(raw)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    first, melee, ranged, *rest = rule.clauses
    assert selection(first)
    assert first.trigger
    assert parameter_payload(first.trigger.parameters)["timing_window"] == (
        "battle_round_start" if physical else "start_battle"
    )
    assert parameter_payload(first.effects[0].parameters)["tracked_target_owner"] == (
        "this_model" if physical else "this_unit"
    )
    assert pairs(melee) == (("melee", "attack_sequence." + roll),)
    assert pairs(ranged) == (("ranged", "attack_sequence." + roll),)
    assert [replacement(c) for c in rest] == ([True] if physical else [])
    with pytest.raises(RuleIRError):
        bind_tracked_attack_rerolls(replace(raw, clauses=raw.clauses[:-1]))
    with pytest.raises(RuleIRError):
        bind_tracked_attack_rerolls(
            replace(raw, normalized_text=normalized.replace("opponent's", "ally's"))
        )


def test_start_battle_marks_ignore_non_ir_abilities_on_same_datasheet() -> None:
    from tests.d06_embark_helpers import embark_config
    from tests.shared.category_migration.tracked_targets import (
        _battle_state_with_scenario,
        _tracked_target_catalog_record,
    )
    from warhammer40k_core.engine.abilities import AbilityCatalogIndex
    from warhammer40k_core.engine.catalog_tracked_target_runtime import CatalogTrackedTargetRuntime
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.phase import GameLifecycleStage
    from warhammer40k_core.engine.start_battle_hooks import StartBattleRequestContext

    state = _battle_state_with_scenario()
    state.stage = GameLifecycleStage.SETUP
    state.battle_round = 0
    state.battle_phase_index = None
    state.active_player_id = None
    state.setup_step_index = len(state.setup_sequence) - 1
    base = _tracked_target_catalog_record()
    record = replace(
        base,
        definition=replace(base.definition, handler_id="physical-profile", replay_payload=None),
    )
    runtime = CatalogTrackedTargetRuntime(
        ability_indexes_by_player_id={
            "player-a": AbilityCatalogIndex.from_records((record,)),
            "player-b": AbilityCatalogIndex.from_records(()),
        },
        armies=tuple(state.army_definitions),
    )
    context = StartBattleRequestContext(
        state=state,
        decisions=DecisionController(),
        config=embark_config(player="player-a", elevated=False),
    )
    assert runtime.start_battle_candidates(context) == ()


def test_unit_quarry_keeps_precision_and_both_attack_kinds() -> None:
    from warhammer40k_core.core.weapon_profiles import WeaponKeyword
    from warhammer40k_core.engine.catalog_tracked_target_weapon_grants import (
        tracked_target_weapon_grant_descriptor_for_clause,
    )
    from warhammer40k_core.engine.tracked_targets import TrackedTargetOwnerScope, TrackedTargetRole
    from warhammer40k_core.rules.tracked_attack_reroll_source import bind_tracked_attack_rerolls

    source = "40k-app:v1008:166dc6a9ae7c04bfbeb9cc892eef902ef593c5ce799796e9860210475db8718b"
    normalized = normalize_rule_text(
        "At the start of the battle, select one unit from your opponent's army to be this "
        "unit's quarry. Each time a model in this unit makes an attack that targets its quarry, "
        "that attack has the [Precision] ability and you can re-roll the Hit roll. "
        "This ability can be used even if this unit is embarked within a TRANSPORT."
    )
    raw = compile_normalized_rule_text(
        source_id=source,
        normalized_text=normalized,
        parsed_tokens=parse_normalized_tokens(normalized),
        source_keyword_sequence_parts=("INFANTRY",),
    )
    rule = bind_tracked_attack_rerolls(raw)
    assert RuleIR.from_payload(rule.to_payload()) == rule
    first, melee, ranged, precision = rule.clauses
    assert selection(first)
    assert not replacement(first)
    assert parameter_payload(first.effects[0].parameters)["tracked_target_role"] == "quarry"
    assert pairs(melee) == (("melee", "attack_sequence.hit"),)
    assert pairs(ranged) == (("ranged", "attack_sequence.hit"),)
    grant = tracked_target_weapon_grant_descriptor_for_clause(precision)
    assert grant is not None
    assert grant.owner_scope is TrackedTargetOwnerScope.THIS_UNIT
    assert grant.role is TrackedTargetRole.QUARRY
    assert grant.keyword is WeaponKeyword.PRECISION
    assert grant.weapon_scope == "all"
    for old, new in (
        ("Precision", "Lethal Hits"),
        ("this unit's", "this model's"),
        ("can be used", "cannot be used"),
    ):
        with pytest.raises(RuleIRError):
            bind_tracked_attack_rerolls(replace(raw, normalized_text=normalized.replace(old, new)))


@pytest.mark.parametrize(
    ("owner", "relation", "label", "role"),
    [
        (
            "9388fb06bb6926aa13a420d30b9cea4193d5daf009a0feadef6a1f834f46dccf",
            "from",
            "quarry",
            "quarry",
        ),
        (
            "ec43e572868fdbbb72f57edd620596bc824732d1ad865ec7e9b04de2536cc72e",
            "in",
            "hated foe",
            "prey",
        ),
    ],
)
def test_optional_reselection_is_bound_to_destroyed_model_mark(
    owner: str, relation: str, label: str, role: str
) -> None:
    from tests.shared.category_migration.tracked_targets import (
        _battle_state_with_scenario,
        _tracked_target_catalog_record,
        _tracked_target_destroyed_context,
    )
    from warhammer40k_core.engine.abilities import AbilityCatalogIndex
    from warhammer40k_core.engine.catalog_tracked_target_runtime import CatalogTrackedTargetRuntime
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.tracked_targets import (
        TrackedTargetOwnerScope,
        TrackedTargetRecord,
        TrackedTargetRole,
        apply_select_tracked_target_decision,
        invalid_select_tracked_target_status,
    )
    from warhammer40k_core.rules.tracked_attack_reroll_source import bind_tracked_attack_rerolls

    source = "40k-app:v1008:" + owner
    text = normalize_rule_text(
        f"At the start of the battle, select one unit {relation} "
        f"your opponent's army to be this model's {label}. "
        f"Each time this model makes an attack that targets its {label}, "
        "you can re-roll the Wound roll. "
        f"Each time this model's {label} is destroyed, "
        f"you can select a new unit from your opponent's army to be its {label}."
    )
    rule = bind_tracked_attack_rerolls(
        compile_normalized_rule_text(
            source_id=source,
            normalized_text=text,
            parsed_tokens=parse_normalized_tokens(text),
            source_keyword_sequence_parts=("CHARACTER",),
        )
    )
    first, melee, ranged, last = rule.clauses
    assert selection(first)
    assert first.trigger
    assert parameter_payload(first.trigger.parameters)["timing_window"] == "start_battle"
    assert "optional_reselection" not in parameter_payload(first.effects[0].parameters)
    assert replacement(last)
    assert parameter_payload(last.effects[0].parameters)["optional_reselection"] is True
    assert pairs(melee) == (("melee", "attack_sequence.wound"),)
    assert pairs(ranged) == (("ranged", "attack_sequence.wound"),)
    base = _tracked_target_catalog_record(source_id=source, raw_text=text)
    record = replace(
        base,
        definition=replace(
            base.definition, replay_payload=validate_json_value({"rule_ir": rule.to_payload()})
        ),
    )
    state = _battle_state_with_scenario(beta_unit_count=2)
    caster = state.army_definitions[0].units[0]
    enemy, other = state.army_definitions[1].units
    state.record_tracked_target(
        TrackedTargetRecord(
            record_id="mark:physical",
            source_rule_id=source,
            source_ability_id=record.definition.ability_id,
            source_clause_id=first.clause_id,
            source_effect_index=0,
            owner_player_id="player-a",
            source_unit_instance_id=caster.unit_instance_id,
            source_model_instance_id=caster.own_models[0].model_instance_id,
            owner_scope=TrackedTargetOwnerScope.THIS_MODEL,
            role=TrackedTargetRole(role),
            supported_attack_roll_pairs=pairs(melee) + pairs(ranged),
            target_unit_instance_id=enemy.unit_instance_id,
            target_allegiance="enemy",
            target_lifecycle="until_destroyed",
            selected_battle_round=1,
            selection_request_id="request:first",
            selection_result_id="result:first",
            active=True,
        )
    )
    assert state.battlefield_state
    state.battlefield_state = state.battlefield_state.with_removed_models(enemy.own_model_ids())
    decisions = DecisionController()
    runtime = CatalogTrackedTargetRuntime(
        ability_indexes_by_player_id={"player-a": AbilityCatalogIndex.from_records((record,))},
        armies=tuple(state.army_definitions),
    )
    ctx = _tracked_target_destroyed_context(
        state=state,
        decisions=decisions,
        destroyed_unit_instance_id=enemy.unit_instance_id,
        destroyed_model_instance_id=enemy.own_models[0].model_instance_id,
    )
    runtime.unit_destroyed_handler(ctx)
    (req,) = decisions.queue.pending_requests
    assert [opt.option_id for opt in req.options] == [other.unit_instance_id, "decline_reselection"]
    result = DecisionResult.for_request(
        result_id="result:decline", request=req, selected_option_id="decline_reselection"
    )
    assert isinstance(result.payload, dict)
    before = state.to_payload()
    wrong = replace(
        result, payload={**result.payload, "target_unit_instance_id": other.unit_instance_id}
    )
    assert invalid_select_tracked_target_status(state=state, request=req, result=wrong)
    assert invalid_select_tracked_target_status(state=state, request=req, result=result) is None
    decisions.submit_result(result)
    expired = apply_select_tracked_target_decision(
        state=state, request=req, result=result, decisions_event_log=decisions.event_log
    )
    assert not expired.active
    assert before == state.to_payload()
    assert runtime.unit_destroyed_candidates(ctx) == ()
