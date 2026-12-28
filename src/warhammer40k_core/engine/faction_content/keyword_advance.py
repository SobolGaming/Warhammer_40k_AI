"""Install a detachment Advance permission once and check the live recipient at roll time."""

from dataclasses import dataclass

from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.engine.battle_formation_hooks import (
    BattleFormationHookBinding,
    BattleFormationRequestContext,
)
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_views_for_state
from warhammer40k_core.engine.source_backed_rerolls import (
    source_backed_reroll_permission_effect_payload,
)


@dataclass(frozen=True, slots=True)
class KeywordAdvance:
    faction_id: str
    detachment_id: str
    source_id: str
    keyword: str

    def binding(self) -> BattleFormationHookBinding:
        return BattleFormationHookBinding(
            hook_id=f"{self.source_id}:advance",
            source_id=self.source_id,
            request_handler=self.install,
        )

    def install(self, context: BattleFormationRequestContext) -> None:
        state = context.state
        for army in state.army_definitions:
            selection = army.detachment_selection
            if (
                selection.faction_id != self.faction_id
                or self.detachment_id not in selection.detachment_ids
            ):
                continue
            # Include the formation when attached and its physical units after separation.
            recipients = {unit.unit_instance_id for unit in army.units}
            recipients.update(
                view.unit_instance_id
                for view in rules_unit_views_for_state(state=state)
                if view.owner_player_id == army.player_id
            )
            ids = tuple(sorted(recipients))
            permission = RerollPermission(
                source_id=self.source_id,
                timing_window="after_advance_roll",
                owning_player_id=army.player_id,
                eligible_roll_type="advance_roll",
                component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
            )
            effect = PersistingEffect(
                effect_id=f"{self.source_id}:advance:{army.player_id}",
                source_rule_id=self.source_id,
                owner_player_id=army.player_id,
                target_unit_instance_ids=ids,
                started_battle_round=max(1, state.battle_round),
                started_phase=state.current_battle_phase,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload=source_backed_reroll_permission_effect_payload(
                    target_unit_instance_ids=ids,
                    permission=permission,
                    source_payload={"required_unit_keyword": self.keyword},
                ),
            )
            existing = next(
                (v for v in state.persisting_effects if v.effect_id == effect.effect_id), None
            )
            if existing is not None:
                if existing != effect:
                    raise GameLifecycleError("Advance permission changed during battle formations.")
                continue
            state.record_persisting_effect(effect)
            context.decisions.event_log.append(
                "unit_advance_permission_installed",
                {"game_id": state.game_id, "effect": effect.to_payload()},
            )
