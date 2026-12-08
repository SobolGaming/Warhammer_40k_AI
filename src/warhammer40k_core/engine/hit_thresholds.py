"""Source-linked hit thresholds, with absolute shooting-mode failure floors."""

from __future__ import annotations

from dataclasses import dataclass

from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.hit_failure_faces import (
    EXACT_HIT_FAILURE_STATUS,
    ExactHitFailure,
)
from warhammer40k_core.engine.interpreted_dice import CriticalRollThreshold
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.runtime_modifiers import HitRollMinimumUnmodifiedSuccessContext
from warhammer40k_core.engine.weapon_abilities import FIRE_OVERWATCH_RULE_ID, SNAP_SHOOTING_RULE_ID
from warhammer40k_core.rules.rule_ir import RuleEffectKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    core_critical_hits_2026_09 as sources,
)


@dataclass(frozen=True, slots=True)
class HitThresholds:
    minimum_success: int
    critical_threshold: int
    source_ids: tuple[str, ...]
    critical_is_threshold: bool
    success_requires_exact: bool
    failure_faces: tuple[ExactHitFailure, ...] = ()


def resolve_hit_thresholds(
    context: HitRollMinimumUnmodifiedSuccessContext,
    *,
    ability_indexes: tuple[tuple[str, AbilityCatalogIndex], ...] = (),
) -> HitThresholds:
    from warhammer40k_core.engine.catalog_self_hit_thresholds import catalog_self_hit_thresholds
    from warhammer40k_core.engine.generic_rule_attack_hooks import (
        _matching_generic_attack_effects,
        _required_int_parameter,  # pyright: ignore[reportPrivateUsage]
        _required_string_parameter,  # pyright: ignore[reportPrivateUsage]
        _roll_type_matches,
        generic_rule_modifier_source_id,
    )

    if type(context) is not HitRollMinimumUnmodifiedSuccessContext:
        raise GameLifecycleError("Hit thresholds require HitRollMinimumUnmodifiedSuccessContext.")
    minimum = context.current_minimum_unmodified_success
    critical = 6
    critical_is_threshold = False
    source_ids: set[str] = {sources.CRITICAL_SUCCESS_SOURCE_ID}
    failure_faces: set[ExactHitFailure] = set()
    snap_ids = {FIRE_OVERWATCH_RULE_ID, SNAP_SHOOTING_RULE_ID}
    is_snap = bool(snap_ids.intersection(context.targeting_rule_ids))
    success_requires_exact = is_snap
    if is_snap:
        source_ids.add(sources.SNAP_CRITICAL_SOURCE_ID)
        source_ids.add(sources.SNAP_NO_CRITICAL_SOURCE_ID)
    for effect in _matching_generic_attack_effects(
        state=context.state,
        attacking_unit_instance_id=context.attacking_unit_instance_id,
        attacker_model_instance_id=context.attacker_model_instance_id,
        target_unit_instance_id=context.target_unit_instance_id,
        source_phase=context.source_phase,
        weapon_profile=context.weapon_profile,
        effect_kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
        legacy_attacker_role_allowed=lambda _candidate: True,
        legacy_target_role_allowed=lambda _candidate: False,
    ):
        status = _required_string_parameter(effect.parameters, key="status")
        if status not in {
            "minimum_unmodified_hit_success",
            "critical_hit_threshold",
            EXACT_HIT_FAILURE_STATUS,
        }:
            continue
        if not _roll_type_matches(effect.parameters, expected="hit"):
            continue
        if not _targeting_rule_gate_applies(
            effect.parameters, targeting_rule_ids=context.targeting_rule_ids
        ):
            continue
        if status == EXACT_HIT_FAILURE_STATUS:
            failure_faces.add(
                ExactHitFailure(
                    face=_required_int_parameter(effect.parameters, key="face"),
                    source_id=generic_rule_modifier_source_id(effect),
                )
            )
            continue
        # A source-compiled Snap/Overwatch gate supplies explicit permission.
        gate = effect.parameters.get("required_targeting_rule_id")
        if is_snap and not (type(gate) is str and gate in snap_ids):
            continue
        value = _required_int_parameter(
            effect.parameters,
            key="critical_threshold"
            if status == "critical_hit_threshold"
            else "minimum_unmodified_success",
        )
        if not 2 <= value <= 6:
            raise GameLifecycleError("Hit threshold must be between 2 and 6.")
        # A critical-only grant cannot supply hit permission when critical hits
        # are forbidden. Explicit hit-success permissions remain independent.
        if is_snap and status == "critical_hit_threshold":
            continue
        source_ids.add(generic_rule_modifier_source_id(effect))
        success_requires_exact = False
        if status == "critical_hit_threshold":
            critical_is_threshold = True
            critical = min(critical, value)
        else:
            minimum = min(minimum, value)
    if not is_snap:
        for contribution in catalog_self_hit_thresholds(context, ability_indexes=ability_indexes):
            critical = min(critical, contribution.critical_threshold)
            critical_is_threshold = True
            source_ids.add(contribution.source_id)
    # Indirect Shooting's stated failed faces remain failures. Critical hits
    # bypass the ordinary skill comparison, never that absolute failure floor.
    return HitThresholds(
        minimum,
        max(minimum, critical),
        tuple(sorted(source_ids)),
        critical_is_threshold,
        success_requires_exact,
        tuple(sorted(failure_faces)),
    )


def classify_hit_roll(
    *,
    unmodified_roll: int,
    final_roll: int,
    target_number: int,
    thresholds: HitThresholds,
    unmodified_success_threshold_active: bool,
) -> tuple[bool, bool]:
    """One hit classification for execution and persisted hit validation."""
    if any(failure.face == unmodified_roll for failure in thresholds.failure_faces):
        return False, False
    critical_rule = CriticalRollThreshold(
        thresholds.critical_threshold, thresholds.critical_is_threshold
    )
    snap = sources.SNAP_NO_CRITICAL_SOURCE_ID in thresholds.source_ids
    critical = not snap and critical_rule.matches(unmodified_roll)
    meets_minimum = (
        unmodified_roll == thresholds.minimum_success
        if thresholds.success_requires_exact
        else unmodified_roll >= thresholds.minimum_success
    )
    successful = critical or (
        meets_minimum
        and (snap or unmodified_success_threshold_active or final_roll >= target_number)
    )
    return successful, critical


def _targeting_rule_gate_applies(
    parameters: dict[str, JsonValue], *, targeting_rule_ids: tuple[str, ...]
) -> bool:
    required_rule = parameters.get("required_targeting_rule_id")
    if required_rule is None:
        return True
    if (
        type(required_rule) is not str
        or not required_rule.strip()
        or required_rule != required_rule.strip()
    ):
        raise GameLifecycleError("Generic RuleIR required_targeting_rule_id must be an identifier.")
    return required_rule in targeting_rule_ids
