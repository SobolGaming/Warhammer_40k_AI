"""Detachment grants for physical attackers or rules units against optional rules-unit keywords."""

from dataclasses import dataclass
from typing import Literal

from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.engine.generic_rule_attack_conditions import (
    closest_attack_target_distance_inches,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext


@dataclass(frozen=True, slots=True)
class KeywordAttackOnes:
    faction_id: str
    detachment_id: str
    source_id: str
    attacker_keywords: tuple[str, ...]
    roll: Literal["attack_sequence.hit", "attack_sequence.wound"]
    target_keyword: str | None = None

    keyword_scope: Literal["model", "unit"] = "model"
    mandatory: bool = True
    ranged_target_within_inches: float | None = None
    required_faction_keyword: str | None = None
    requires_objective_range: bool = False

    def binding(self) -> AttackRerollPermissionBinding:
        return AttackRerollPermissionBinding(
            modifier_id=f"{self.source_id}:{self.roll}:ones",
            source_id=self.source_id,
            handler=self.permission,
        )

    def permission(
        self, context: AttackRerollPermissionContext
    ) -> SourceBackedRerollPermissionContext | None:
        if (
            context.roll_type != self.roll
            or context.timing_window != self.roll
            or context.attacker_model_instance_id is None
        ):
            return None
        army = context.state.army_definition_for_player(context.player_id)
        if (
            army is None
            or army.detachment_selection.faction_id != self.faction_id
            or self.detachment_id not in army.detachment_selection.detachment_ids
        ):
            return None
        attacker = rules_unit_view_by_id(
            state=context.state, unit_instance_id=context.attacking_unit_instance_id
        )
        if attacker.owner_player_id != context.player_id:
            return None
        model = attacker.model_by_id(context.attacker_model_instance_id)
        recipient = model if self.keyword_scope == "model" else attacker
        if not model.is_alive or not any(
            k in recipient.keywords or k in recipient.faction_keywords
            for k in self.attacker_keywords
        ):
            return None
        if (
            self.required_faction_keyword is not None
            and self.required_faction_keyword not in recipient.faction_keywords
        ):
            return None
        target = rules_unit_view_by_id(
            state=context.state, unit_instance_id=context.target_unit_instance_id
        )
        if target.owner_player_id == context.player_id or not target.alive_models():
            return None
        if (
            self.target_keyword is not None
            and self.target_keyword not in target.keywords
            and self.target_keyword not in target.faction_keywords
        ):
            return None
        if self.ranged_target_within_inches is not None and (
            context.weapon_profile is None
            or context.weapon_profile.range_profile.kind is not RangeProfileKind.DISTANCE
            or closest_attack_target_distance_inches(
                state=context.state,
                attacking_unit_instance_id=context.attacking_unit_instance_id,
                attacker_model_instance_id=(
                    context.attacker_model_instance_id if self.keyword_scope == "model" else None
                ),
                target_unit_instance_id=context.target_unit_instance_id,
            )
            > self.ranged_target_within_inches
        ):
            return None
        if self.requires_objective_range:
            from warhammer40k_core.engine.attack_sequence_dice_rerolls import (
                _target_unit_within_any_objective_marker_range,
            )

            if not _target_unit_within_any_objective_marker_range(
                state=context.state, target_unit_instance_id=attacker.unit_instance_id
            ):
                return None
        key = (
            "conditional_hit_reroll"
            if self.roll == "attack_sequence.hit"
            else "conditional_wound_reroll"
        )
        return SourceBackedRerollPermissionContext(
            permission=RerollPermission(
                source_id=self.source_id,
                timing_window=self.roll,
                owning_player_id=context.player_id,
                eligible_roll_type=self.roll,
                component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
                mandatory=self.mandatory,
            ),
            source_payload={key: {"reroll_unmodified_values": [1]}},
        )
