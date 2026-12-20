"""Snapshot the beneficiaries of a shooting selection until that shooter has shot."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.common import canonical_keyword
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


@dataclass(frozen=True, slots=True)
class SelectedShooterStealth:
    source_id: str
    effect_kind: str
    target_keywords: frozenset[str]
    detachment_id: str | None
    aura_radius: int | None
    opponent_shooting_phase_only: bool

    @property
    def hook_id(self) -> str:
        return f"{self.source_id}:enemy-unit-selected"

    def contribution(self, contribution_id: str) -> RuntimeContentContribution:
        return RuntimeContentContribution(
            contribution_id=contribution_id,
            shooting_unit_selected_hook_bindings=(
                ShootingUnitSelectedHookBinding(
                    self.hook_id,
                    self.source_id,
                    self.grant,
                    applies_out_of_phase=not self.opponent_shooting_phase_only,
                ),
            ),
            model_ability_grant_bindings=(
                ModelAbilityGrantBinding(
                    f"{self.source_id}:stealth", self.source_id, "core-stealth", self.model_ids
                ),
            ),
        )

    def grant(
        self, context: ShootingUnitSelectedContext
    ) -> tuple[ShootingUnitSelectedEffectGrant, ...]:
        state = context.state
        phase = state.current_battle_phase
        if self.opponent_shooting_phase_only and (
            phase is not BattlePhase.SHOOTING
            or state.active_player_id != context.player_id
            or state.out_of_phase_shooting_state is not None
        ):
            return ()
        if phase is None or state.active_player_id is None:
            raise GameLifecycleError("Selected shooter requires an active phase.")
        shooter_models = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=context.unit_instance_id
        )
        if not shooter_models:
            return ()
        views = tuple(
            v
            for v in placed_alive_rules_unit_views(state=state)
            if v.owner_player_id != context.player_id
        )
        aura_sources = tuple(
            (v.owner_player_id, model)
            for v in views
            if self.aura_radius is not None
            and any(
                ability.source_id == self.source_id
                for component in v.components
                for ability in component.unit.datasheet_abilities
            )
            for model in placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=v.unit_instance_id
            )
        )
        if self.aura_radius is not None and not aura_sources:
            return ()
        targets: defaultdict[str, list[str]] = defaultdict(list)
        for view in views:
            if not self.target_keywords.issubset(
                canonical_keyword(k) for k in (*view.keywords, *view.faction_keywords)
            ):
                continue
            if self.detachment_id is not None:
                army = state.army_definition_for_player(view.owner_player_id)
                if (
                    army is None
                    or self.detachment_id not in army.detachment_selection.detachment_ids
                ):
                    continue
            models = placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=view.unit_instance_id
            )
            if not models or any(
                shooter.range_to(target) <= 12 for shooter in shooter_models for target in models
            ):
                continue
            radius = self.aura_radius
            if radius is not None and not any(
                owner == view.owner_player_id and source.range_to(target) <= radius
                for owner, source in aura_sources
                for target in models
            ):
                continue
            targets[view.owner_player_id].append(view.unit_instance_id)
        return tuple(
            ShootingUnitSelectedEffectGrant(
                hook_id=self.hook_id,
                source_id=self.source_id,
                unit_instance_id=context.unit_instance_id,
                persisting_effect=PersistingEffect(
                    effect_id=f"{context.result_id}:{self.effect_kind}:{owner_id}",
                    source_rule_id=self.source_id,
                    owner_player_id=owner_id,
                    target_unit_instance_ids=tuple(sorted(target_ids)),
                    started_battle_round=context.battle_round,
                    started_phase=phase,
                    expiration=EffectExpiration.end_phase(
                        battle_round=context.battle_round,
                        phase=phase,
                        player_id=state.active_player_id,
                    ),
                    effect_payload={
                        "effect_kind": self.effect_kind,
                        "shooting_unit_instance_id": context.unit_instance_id,
                        "selection_result_id": context.result_id,
                    },
                ),
            )
            for owner_id, target_ids in sorted(targets.items())
        )

    def model_ids(self, context: ModelAbilityGrantContext) -> tuple[str, ...]:
        state = context.state
        phase = state.shooting_phase_state
        reaction = state.out_of_phase_shooting_state
        if reaction is not None:
            if self.opponent_shooting_phase_only:
                return ()
            shooter_id = reaction.selected_unit_instance_id
            result_id: str | None = reaction.source_decision_result_id
            sequence = reaction.attack_sequence
        elif phase is not None and state.current_battle_phase is BattlePhase.SHOOTING:
            selection = phase.active_selection
            sequence = phase.attack_sequence
            if selection is not None:
                shooter_id = selection.unit_instance_id
                result_id = selection.result_id
            elif sequence is not None:
                shooter_id = sequence.attacking_unit_instance_id
                result_id = None
            else:
                return ()
        else:
            return ()
        if sequence is not None and sequence.attacks_resolved_event_id is not None:
            return ()
        for application in rules_unit_effect_applications(state, context.target.unit_instance_id):
            effect = application.effect
            payload = effect.effect_payload
            if (
                effect.source_rule_id == self.source_id
                and effect.started_battle_round == state.battle_round
                and effect.started_phase == state.current_battle_phase
                and effect.owner_player_id == context.target.owner_player_id
                and effect.expiration.player_id == state.active_player_id
                and isinstance(payload, dict)
                and payload.get("effect_kind") == self.effect_kind
                and payload.get("shooting_unit_instance_id") == shooter_id
                and (result_id is None or payload.get("selection_result_id") == result_id)
            ):
                return tuple(
                    m.model_instance_id
                    for m in context.target.own_models
                    if m.is_alive or m.model_instance_id in context.target.retained_model_ids
                )
        return ()


def prince_contribution() -> RuntimeContentContribution:
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import chaos_daemons_december

    return SelectedShooterStealth(
        source_id=chaos_daemons_december.SOURCE_ID,
        effect_kind="prince_of_darkness_v1008",
        target_keywords=frozenset(("LEGIONES DAEMONICA",)),
        detachment_id=None,
        aura_radius=6,
        opponent_shooting_phase_only=False,
    ).contribution(chaos_daemons_december.SOURCE_ID)
