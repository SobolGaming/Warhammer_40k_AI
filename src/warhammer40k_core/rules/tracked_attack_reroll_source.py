"""Lower complete, mandatory enemy marks into existing selection and attack IR."""

from dataclasses import replace

from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleIRError,
    RuleParameter,
    RuleParameterValue,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
    RuleUnsupportedReason,
    parameter_payload,
    parameters_from_pairs,
)
from warhammer40k_core.rules.rule_templates import (
    REROLL_PERMISSION_TEMPLATE_ID,
    TRACKED_TARGET_SELECTION_TEMPLATE_ID,
)

_PHYSICAL = (
    "At the start of the first battle round, select one unit from your opponent's army "
    "to be this model's victim. Each time this model makes an attack that targets its victim, "
    "you can re-roll the Wound roll. Each time this model's victim is destroyed, select one "
    "new enemy unit to be this model's victim."
)
_UNIT = (
    "At the start of the battle, select one unit from your opponent's army. Until the end "
    "of the battle, each time a model in this unit makes an attack that targets that unit, "
    "you can re-roll the Hit roll."
)


_QUARRY = (
    "At the start of the battle, select one unit from your opponent's army to be this "
    "unit's quarry. Each time a model in this unit makes an attack that targets its quarry, "
    "that attack has the [Precision] ability and you can re-roll the Hit roll. "
    "This ability can be used even if this unit is embarked within a TRANSPORT."
)


_MODEL_QUARRY = (
    "At the start of the battle, select one unit from your opponent's army to be this "
    "model's quarry. Each time this model makes an attack that targets its quarry, you can "
    "re-roll the Wound roll. Each time this model's quarry is destroyed, you can select a "
    "new unit from your opponent's army to be its quarry."
)
_HATED_FOE = (
    "At the start of the battle, select one unit in your opponent's army to be this model's "
    "hated foe. Each time this model makes an attack that targets its hated foe, you can "
    "re-roll the Wound roll. Each time this model's hated foe is destroyed, you can select "
    "a new unit from your opponent's army to be its hated foe."
)


def _params(**fields: RuleParameterValue) -> tuple[RuleParameter, ...]:
    return parameters_from_pairs(tuple(sorted(fields.items())))


def _selection(
    clause: RuleClause, *, physical: bool, replacement: bool, role: str, optional_reselection: bool
) -> RuleClause:
    span = clause.source_span
    owner = "this_model" if physical else "this_unit"
    template = TRACKED_TARGET_SELECTION_TEMPLATE_ID
    target = RuleTargetSpec(RuleTargetKind.ENEMY_UNIT, span)
    conditions: tuple[RuleCondition, ...] = ()
    if replacement:
        trigger = RuleTrigger(
            RuleTriggerKind.UNIT_DESTROYED,
            span,
            _params(
                destroyed_unit_kind="unit",
                timing_window="tracked_target_destroyed",
                tracked_target_owner=owner,
                tracked_target_role=role,
            ),
        )
        conditions = (
            RuleCondition(
                RuleConditionKind.TARGET_CONSTRAINT,
                span,
                _params(
                    gate_subject="destroyed_unit",
                    relationship="tracked_target_destroyed",
                    target_reference="tracked_target",
                    tracked_target_owner=owner,
                    tracked_target_role=role,
                ),
            ),
        )
    elif physical and not optional_reselection:
        trigger = RuleTrigger(
            RuleTriggerKind.TIMING_WINDOW,
            span,
            _params(
                edge="start",
                phase="battle_round",
                battle_round=1,
                timing_window="battle_round_start",
            ),
        )
    else:
        template = "phase17c:start-battle-tracked-target-selection"
        trigger = RuleTrigger(
            RuleTriggerKind.TIMING_WINDOW,
            span,
            _params(
                edge="start",
                owner="controlling_player",
                phase="battle",
                subject=owner,
                timing_window="start_battle",
            ),
        )
    effect = RuleEffectSpec(
        RuleEffectKind.SELECT_TRACKED_TARGET,
        span,
        _params(
            replacement=replacement,
            selection_kind="select_one",
            target_allegiance="enemy",
            target_lifecycle="until_destroyed",
            target_scope="enemy_unit",
            tracked_target_owner=owner,
            tracked_target_role=role,
        ),
    )
    if replacement and optional_reselection:
        effect = replace(
            effect,
            parameters=_params(**parameter_payload(effect.parameters), optional_reselection=True),
        )
    return RuleClause(
        clause.clause_id, span, trigger, conditions, target, (effect,), template_id=template
    )


def _attack(clause: RuleClause, *, physical: bool, axis: str, role: str) -> RuleClause:
    owner = "this_model" if physical else "this_unit"
    actor = "this_model" if physical else "model_in_this_models_unit"
    roll = "wound" if physical else "hit"
    span = clause.source_span
    trigger = RuleTrigger(
        RuleTriggerKind.DICE_ROLL,
        span,
        _params(
            actor=actor,
            attack_kind=axis,
            roll_type=roll,
            target_reference="tracked_target",
            timing_window=f"attack_sequence.{roll}",
            tracked_target_owner=owner,
            tracked_target_role=role,
        ),
    )
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        span,
        _params(
            actor=actor,
            attack_kind=axis,
            gate_subject="attack_target",
            relationship="attack_targets_tracked_target",
            target_reference="tracked_target",
            tracked_target_owner=owner,
            tracked_target_role=role,
        ),
    )
    effect = RuleEffectSpec(
        RuleEffectKind.REROLL_PERMISSION,
        span,
        _params(
            roll_type=roll,
            target_reference="tracked_target",
            tracked_target_owner=owner,
            tracked_target_role=role,
        ),
    )
    return RuleClause(
        f"{clause.clause_id}:{axis}",
        span,
        trigger,
        (gate,),
        clause.target,
        (effect,),
        template_id=REROLL_PERMISSION_TEMPLATE_ID,
    )


def _quarry_precision(clause: RuleClause) -> RuleClause:
    span = clause.source_span
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        span,
        _params(
            gate_subject="attack_target",
            relationship="attack_targets_tracked_target",
            target_reference="tracked_target",
            tracked_target_owner="this_unit",
            tracked_target_role="quarry",
        ),
    )
    grant = RuleEffectSpec(
        RuleEffectKind.GRANT_WEAPON_ABILITY,
        span,
        _params(
            target_reference="tracked_target",
            tracked_target_owner="this_unit",
            tracked_target_role="quarry",
            weapon_scope="all",
            weapon_ability="Precision",
        ),
    )
    return RuleClause(
        f"{clause.clause_id}:weapon-precision",
        span,
        None,
        (gate,),
        clause.target,
        (grant,),
        template_id="phase17c:tracked-target-weapon-ability-grant",
    )


def bind_tracked_attack_rerolls(rule: RuleIR) -> RuleIR:
    """Bind compulsory marks. Optional reselection requires separate decline authority."""
    optional = rule.normalized_text in (_MODEL_QUARRY, _HATED_FOE)
    physical = optional or rule.normalized_text == _PHYSICAL
    quarry = rule.normalized_text == _QUARRY
    role = "quarry" if quarry or rule.normalized_text == _MODEL_QUARRY else "prey"
    if (not physical and not quarry and rule.normalized_text != _UNIT) or len(rule.clauses) != (
        3 if physical or quarry else 2
    ):
        raise RuleIRError("Expected an exact mandatory enemy mark and its attack permissions.")
    first, attack, *tail = rule.clauses
    if (
        " ".join(c.source_span.text for c in rule.clauses) != rule.normalized_text
        or first.effects
        or any(c.effects for c in tail)
        or any(d.reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE for d in rule.diagnostics)
        or attack.target is None
        or attack.target.kind
        is not (RuleTargetKind.THIS_MODEL if physical else RuleTargetKind.THIS_UNIT)
        or len(attack.effects) != 1
        or attack.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
        or parameter_payload(attack.effects[0].parameters)
        != {"roll_type": "wound" if physical else "hit"}
    ):
        raise RuleIRError("Unexpected target ownership or attack scope.")
    return replace(
        rule,
        diagnostics=(),
        clauses=(
            _selection(
                first,
                physical=physical,
                replacement=False,
                role=role,
                optional_reselection=optional,
            ),
            *(
                _attack(attack, physical=physical, axis=axis, role=role)
                for axis in ("melee", "ranged")
            ),
            *((_quarry_precision(attack),) if quarry else ()),
            *(
                _selection(
                    c, physical=True, replacement=True, role=role, optional_reselection=optional
                )
                for c in tail
                if physical
            ),
        ),
    )
