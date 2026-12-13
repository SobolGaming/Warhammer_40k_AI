"""Staged v1008 implementation of the Shadow Legion Penumbral Puppetry erratum."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace

from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.common import canonical_keyword
from warhammer40k_core.engine.faction_rule_execution import default_faction_rule_ir_resolver
from warhammer40k_core.engine.model_ability_grants import (
    ModelAbilityGrantBinding,
    ModelAbilityGrantContext,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_effects import rules_unit_effect_applications
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import placed_alive_rules_unit_views
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    ShootingUnitSelectedContext,
    ShootingUnitSelectedEffectGrant,
    ShootingUnitSelectedHookBinding,
)
from warhammer40k_core.rules.rule_ir import RuleIR

RULES_OVERLAY_ID = "candidate:40k-app:v1008:shadow-legion"
SOURCE_ID = "faction-app:chaos-daemons:detachment:shadow-legion:penumbral-puppetry:v1008"
COVERAGE_ID = "phase17e:chaos-daemons:shadow-legion:rule"
_PREDECESSOR_HASH = "c1b6d002f3d138a539fa515c4d97a3f5c9e2767a85f3ce8be8413238b907365a"
_OLD_RANGED_CLAUSE_ID = (
    f"gw-11e-phase17e-faction-coverage-2026-27:{COVERAGE_ID}:source-text:effect:002"
)
_HOOK_ID = f"{SOURCE_ID}:enemy-unit-selected"
_EFFECT_KIND = "penumbral_puppetry_v1008"
_KEYWORDS = frozenset(("SHADOW LEGION", "TZEENTCH"))


def resolve_rule_ir(coverage_descriptor_id: str) -> RuleIR:
    rule = default_faction_rule_ir_resolver(coverage_descriptor_id)
    if coverage_descriptor_id != COVERAGE_ID:
        return rule
    if rule.ir_hash() != _PREDECESSOR_HASH:
        raise GameLifecycleError("Penumbral Puppetry v1008 predecessor RuleIR drifted.")
    return replace(
        rule,
        clauses=tuple(
            clause for clause in rule.clauses if clause.clause_id != _OLD_RANGED_CLAUSE_ID
        ),
    )


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=RULES_OVERLAY_ID,
        shooting_unit_selected_hook_bindings=(
            ShootingUnitSelectedHookBinding(_HOOK_ID, SOURCE_ID, _grant_stealth),
        ),
        model_ability_grant_bindings=(
            ModelAbilityGrantBinding(f"{SOURCE_ID}:stealth", SOURCE_ID, "core-stealth", _model_ids),
        ),
    )


def _grant_stealth(
    context: ShootingUnitSelectedContext,
) -> tuple[ShootingUnitSelectedEffectGrant, ...]:
    state = context.state
    if (
        state.current_battle_phase is not BattlePhase.SHOOTING
        or state.active_player_id != context.player_id
        or state.out_of_phase_shooting_state is not None
    ):
        return ()
    shooter_models = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=context.unit_instance_id
    )
    if not shooter_models:
        return ()

    targets: defaultdict[str, list[str]] = defaultdict(list)
    for view in placed_alive_rules_unit_views(state=state):
        if view.owner_player_id == context.player_id or not _KEYWORDS.issubset(
            canonical_keyword(keyword) for keyword in view.keywords
        ):
            continue
        army = state.army_definition_for_player(view.owner_player_id)
        if army is None or "shadow-legion" not in army.detachment_selection.detachment_ids:
            continue
        target_models = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=view.unit_instance_id
        )
        if target_models and all(
            shooter.range_to(target) > 12 for shooter in shooter_models for target in target_models
        ):
            targets[view.owner_player_id].append(view.unit_instance_id)

    return tuple(
        ShootingUnitSelectedEffectGrant(
            hook_id=_HOOK_ID,
            source_id=SOURCE_ID,
            unit_instance_id=context.unit_instance_id,
            persisting_effect=PersistingEffect(
                effect_id=f"{context.result_id}:{_EFFECT_KIND}:{owner_id}",
                source_rule_id=SOURCE_ID,
                owner_player_id=owner_id,
                target_unit_instance_ids=tuple(sorted(target_ids)),
                started_battle_round=context.battle_round,
                started_phase=BattlePhase.SHOOTING,
                expiration=EffectExpiration.end_phase(
                    battle_round=context.battle_round,
                    phase=BattlePhase.SHOOTING,
                    player_id=context.player_id,
                ),
                effect_payload={
                    "effect_kind": _EFFECT_KIND,
                    "shooting_unit_instance_id": context.unit_instance_id,
                    "selection_result_id": context.result_id,
                },
            ),
        )
        for owner_id, target_ids in sorted(targets.items())
    )


def _model_ids(context: ModelAbilityGrantContext) -> tuple[str, ...]:
    state = context.state
    phase = state.shooting_phase_state
    if (
        state.current_battle_phase is not BattlePhase.SHOOTING
        or phase is None
        or state.out_of_phase_shooting_state is not None
    ):
        return ()

    for application in rules_unit_effect_applications(state, context.target.unit_instance_id):
        effect = application.effect
        payload = effect.effect_payload
        if (
            effect.source_rule_id != SOURCE_ID
            or effect.started_battle_round != phase.battle_round
            or effect.owner_player_id != context.target.owner_player_id
            or effect.expiration.player_id != phase.active_player_id
            or not isinstance(payload, dict)
            or payload.get("effect_kind") != _EFFECT_KIND
        ):
            continue
        selection = phase.active_selection
        sequence = phase.attack_sequence
        shooter_id = payload.get("shooting_unit_instance_id")
        if (
            selection is not None
            and selection.unit_instance_id == shooter_id
            and selection.result_id == payload.get("selection_result_id")
        ) or (
            sequence is not None
            and sequence.attacking_unit_instance_id == shooter_id
            and sequence.attacks_resolved_event_id is None
        ):
            return tuple(
                model.model_instance_id
                for model in context.target.own_models
                if model.is_alive or model.model_instance_id in context.target.retained_model_ids
            )
    return ()
