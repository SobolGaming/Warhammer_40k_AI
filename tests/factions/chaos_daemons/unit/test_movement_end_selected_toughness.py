"""Typed selection and timing contracts only. No datasheet, RNG or fixture state."""

from dataclasses import dataclass, replace

from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.catalog_selected_target_pair_support import (
    clause_is_movement_end_selected_target_selection,
    movement_end_selected_target_effect_clauses_after,
    selected_target_effect_uses_unit_context,
)
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.rule_duration_execution import expiration_for_duration
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleParameter,
    RuleParameterValue,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
)


@dataclass(frozen=True)
class _Calendar:
    turn_order: tuple[str, ...]
    player_ids: tuple[str, ...] = ("a", "b")
    battle_phase_sequence: tuple[BattlePhaseKind, ...] = tuple(BattlePhaseKind)


@dataclass(frozen=True)
class _MovementEnd:
    state: _Calendar
    player_id: str = "a"
    active_player_id: str = "a"
    battle_round: int = 1
    phase: BattlePhaseKind = BattlePhaseKind.MOVEMENT


def _parameters(**items: RuleParameterValue) -> tuple[RuleParameter, ...]:
    return tuple(RuleParameter(key, value) for key, value in sorted(items.items()))


def _selection(*additional: RuleParameter) -> RuleClause:
    span = TextSpan("select", 0, 6)
    timing = _parameters(
        edge="end",
        owner="active_player",
        phase="movement",
        subject="this_model",
        timing_window="movement_phase_end",
    )
    return RuleClause(
        clause_id="test:selection",
        source_span=span,
        template_id="phase17c:selected-target-constraint",
        trigger=RuleTrigger(RuleTriggerKind.TIMING_WINDOW, span, (*timing, *additional)),
        target=RuleTargetSpec(RuleTargetKind.ENEMY_UNIT, span, _parameters(allegiance="enemy")),
        conditions=(
            RuleCondition(
                RuleConditionKind.DISTANCE_PREDICATE,
                span,
                _parameters(
                    distance_inches=12.0,
                    negated=False,
                    object_kind="model",
                    object_reference="this",
                    predicate="within",
                    qualifier=None,
                    range_kind="numeric_range",
                ),
            ),
        ),
    )


def _modifier() -> RuleClause:
    span = TextSpan("modify", 0, 6)
    return RuleClause(
        clause_id="test:effect",
        source_span=span,
        target=RuleTargetSpec(RuleTargetKind.SELECTED_UNIT, span),
        effects=(
            RuleEffectSpec(
                RuleEffectKind.MODIFY_CHARACTERISTIC,
                span,
                _parameters(characteristic="toughness", delta=-1),
            ),
        ),
        duration=RuleDuration(
            RuleDurationKind.UNTIL_TIMING_ENDPOINT,
            span,
            _parameters(
                boundary="start", endpoint="phase", owner="self", phase="movement", relative="next"
            ),
        ),
    )


def test_optional_selection_must_be_explicit_and_well_typed() -> None:
    assert clause_is_movement_end_selected_target_selection(_selection())
    assert clause_is_movement_end_selected_target_selection(
        _selection(RuleParameter("optional", True))
    )
    for value in (False, 1, "true", None):
        assert not clause_is_movement_end_selected_target_selection(
            _selection(RuleParameter("optional", value))
        )
    assert not clause_is_movement_end_selected_target_selection(
        _selection(RuleParameter("foreign", True))
    )


def test_selected_unit_toughness_uses_source_next_movement() -> None:
    pick = _selection(RuleParameter("optional", True))
    effect = _modifier()
    assert movement_end_selected_target_effect_clauses_after((pick, effect), 0) == (effect,)
    assert selected_target_effect_uses_unit_context(clause=effect, effect=effect.effects[0])
    assert effect.duration is not None
    for order in (("a", "b"), ("b", "a")):
        assert expiration_for_duration(
            duration=effect.duration, context=_MovementEnd(_Calendar(order))
        ) == EffectExpiration.start_phase(
            battle_round=2, phase=BattlePhaseKind.MOVEMENT, player_id="a"
        )
    assert movement_end_selected_target_effect_clauses_after((pick, _selection(), effect), 0) == ()
    for key, value in (
        ("phase", "command"),
        ("owner", "opponent"),
        ("boundary", "end"),
        ("relative", "current"),
    ):
        altered = replace(
            effect,
            duration=replace(
                effect.duration,
                parameters=tuple(
                    replace(p, value=value) if p.key == key else p
                    for p in effect.duration.parameters
                ),
            ),
        )
        assert movement_end_selected_target_effect_clauses_after((pick, altered), 0) == ()
    for bad in (
        _parameters(characteristic="toughness", delta=True),
        _parameters(characteristic="toughness", delta=-1, weapon_scope="ranged"),
        _parameters(characteristic="toughness", delta=-1, attack_role="target"),
    ):
        altered = replace(effect, effects=(replace(effect.effects[0], parameters=bad),))
        assert movement_end_selected_target_effect_clauses_after((pick, altered), 0) == ()
