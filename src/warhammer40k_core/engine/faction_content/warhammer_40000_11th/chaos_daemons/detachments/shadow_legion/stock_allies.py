"""Stock Thralls' move eligibility and phase-bound Dark Pact rerolls."""

from dataclasses import dataclass

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.advance_eligibility_hooks import (
    AdvanceEligibilityContext,
    AdvanceEligibilityGrant,
    AdvanceEligibilityHookBinding,
)
from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_space_marines import (
    army_rule as pacts,
)
from warhammer40k_core.engine.fall_back_hooks import (
    FallBackEligibilityContext,
    FallBackEligibilityGrant,
    FallBackEligibilityHookBinding,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    shadow_legion_allies_v1008 as allies,
)


@dataclass(frozen=True, slots=True)
class StockAbility:
    slug: str
    name: str

    @property
    def sheet(self) -> str:
        return "csm-v1008:" + self.slug

    @property
    def ability(self) -> str:
        return self.sheet + ":" + self.name

    @property
    def source(self) -> str:
        return "40k-app:v1008:chaos-space-marines:" + self.slug

    def descriptor(self) -> DatasheetAbilityDescriptor:
        (row,) = (
            a
            for item in allies.assemblies().allies
            if item.sheet.datasheet_id == self.sheet
            for a in item.sheet.abilities
            if a.ability_id == self.ability and a.source_id == self.source
        )
        return row

    def component(
        self, state: GameState, owner: str, unit_id: str, attacker: str | None = None
    ) -> str | None:
        from .rule import army_uses_shadow_legion

        if not army_uses_shadow_legion(state=state, player_id=owner):
            return None
        view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        if view.owner_player_id != owner:
            return None
        matches = tuple(
            c.unit for c in view.rules_present_components if c.unit.datasheet_id == self.sheet
        )
        if not matches:
            return None
        if len(matches) != 1:
            raise GameLifecycleError("Duplicate Thrall ability sources.")
        (unit,) = matches
        if tuple(a for a in unit.datasheet_abilities if a.ability_id == self.ability) != (
            self.descriptor(),
        ):
            raise GameLifecycleError("Thrall unit descriptor differs from the enrolled source.")
        if not active_ability_model_ids_for_unit(state=state, unit=unit):
            return None
        if attacker is not None and not any(
            attacker in active_ability_model_ids_for_unit(state=state, unit=c.unit)
            for c in view.rules_present_components
        ):
            return None
        return unit.unit_instance_id


FORMIDABLY_RESILIENT = StockAbility("chaos-lord-in-terminator-armour", "formidably-resilient")
_VETERANS = StockAbility("legionaries", "veterans-of-the-long-war")
_CHOSEN = StockAbility("chosen", "chosen-marauders")
_TERMINATORS = StockAbility("chaos-terminator-squad", "despoilers")


def _moving(context: AdvanceEligibilityContext | FallBackEligibilityContext) -> str | None:
    if (
        context.state.current_battle_phase != BattlePhase.MOVEMENT
        or context.state.active_player_id != context.player_id
        or context.state.battle_round != context.battle_round
    ):
        return None
    return _CHOSEN.component(context.state, context.player_id, context.unit_instance_id)


def _advance(context: AdvanceEligibilityContext) -> AdvanceEligibilityGrant | None:
    component = _moving(context)
    if component is None:
        return None
    return AdvanceEligibilityGrant(
        hook_id=_CHOSEN.ability + ":advance",
        source_id=_CHOSEN.source,
        can_shoot=True,
        can_declare_charge=True,
        replay_payload={"source_ability_id": _CHOSEN.ability, "source_unit_instance_id": component},
    )


def _fallback(context: FallBackEligibilityContext) -> FallBackEligibilityGrant | None:
    component = _moving(context)
    if component is None:
        return None
    return FallBackEligibilityGrant(
        hook_id=_CHOSEN.ability + ":fall-back",
        source_id=_CHOSEN.source,
        can_shoot=True,
        can_declare_charge=True,
        replay_payload={"source_ability_id": _CHOSEN.ability, "source_unit_instance_id": component},
    )


def _despoilers(
    context: AttackRerollPermissionContext,
) -> SourceBackedRerollPermissionContext | None:
    if (
        context.roll_type != "attack_sequence.hit"
        or context.timing_window != context.roll_type
        or context.attacker_model_instance_id is None
        or context.source_phase not in (BattlePhase.SHOOTING, BattlePhase.FIGHT)
    ):
        return None
    component = _TERMINATORS.component(
        context.state,
        context.player_id,
        context.attacking_unit_instance_id,
        context.attacker_model_instance_id,
    )
    if component is None:
        return None
    effect = pacts.active_dark_pact_effect_for_unit(
        context.state,
        unit_instance_id=context.attacking_unit_instance_id,
        phase=context.source_phase,
    )
    if effect is None or effect.source_rule_id != pacts.SHADOW_LEGION_SOURCE_RULE_ID:
        return None
    return SourceBackedRerollPermissionContext(
        permission=RerollPermission(
            source_id=_TERMINATORS.ability,
            timing_window=context.timing_window,
            owning_player_id=context.player_id,
            eligible_roll_type=context.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        source_payload={
            "source_ability_id": _TERMINATORS.ability,
            "source_unit_instance_id": component,
            "effect_id": effect.effect_id,
            "dark_pact_source": effect.source_rule_id,
        },
    )


def advance_binding() -> AdvanceEligibilityHookBinding:
    return AdvanceEligibilityHookBinding(_CHOSEN.ability + ":advance", _CHOSEN.source, _advance)


def fall_back_binding() -> FallBackEligibilityHookBinding:
    return FallBackEligibilityHookBinding(_CHOSEN.ability + ":fall-back", _CHOSEN.source, _fallback)


def hit_binding() -> AttackRerollPermissionBinding:
    return AttackRerollPermissionBinding(_TERMINATORS.ability, _TERMINATORS.source, _despoilers)


def _veterans(
    context: AttackRerollPermissionContext,
) -> SourceBackedRerollPermissionContext | None:
    # The wound dispatcher supplies the phase and physical attacker. Where
    # supplied, an explicit weapon must agree with the melee context.
    if (
        context.roll_type != "attack_sequence.wound"
        or context.timing_window != context.roll_type
        or context.source_phase is not BattlePhase.FIGHT
        or context.attacker_model_instance_id is None
        or (
            context.weapon_profile is not None
            and context.weapon_profile.range_profile.kind is not RangeProfileKind.MELEE
        )
    ):
        return None
    component = _VETERANS.component(
        context.state,
        context.player_id,
        context.attacking_unit_instance_id,
        context.attacker_model_instance_id,
    )
    if component is None:
        return None
    target = rules_unit_view_by_id(
        state=context.state, unit_instance_id=context.target_unit_instance_id
    )
    if target.owner_player_id == context.player_id:
        return None
    return SourceBackedRerollPermissionContext(
        permission=RerollPermission(
            source_id=_VETERANS.ability,
            timing_window=context.timing_window,
            owning_player_id=context.player_id,
            eligible_roll_type=context.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        source_payload={
            "source_ability_id": _VETERANS.ability,
            "source_unit_instance_id": component,
            "conditional_wound_reroll": {
                "reroll_unmodified_values": [1],
                "full_reroll_if_target_within_objective_range": True,
            },
        },
    )


def wound_binding() -> AttackRerollPermissionBinding:
    return AttackRerollPermissionBinding(_VETERANS.ability, _VETERANS.source, _veterans)


_MUTATED = StockAbility("traitor-enforcer", "mutated-bodyguard")
ENFORCER_SHEET = _MUTATED.sheet


def mutated_bodyguard(
    state: GameState, view: RulesUnitView, model_id: str
) -> FeelNoPainSource | None:
    # Use the allocated model's own keywords, never a joined unit's union.
    model = view.model_by_id(model_id)
    if not model.is_alive or "CHARACTER" not in model.keyword_assignment.keywords:
        return None
    source_unit = _MUTATED.component(state, view.owner_player_id, view.unit_instance_id, model_id)
    if source_unit is None:
        return None
    # Match the ordinary rules-present component and the same ability-presence
    # cutoff used by other stock grants, including retained attack sources.
    source = next(
        c.unit for c in view.rules_present_components if c.unit.unit_instance_id == source_unit
    )
    present = active_ability_model_ids_for_unit(state=state, unit=source)
    if not any(
        m.model_profile_id == ENFORCER_SHEET + ":traitor-ogryn" and m.model_instance_id in present
        for m in source.own_models
    ):
        return None
    return FeelNoPainSource(source_id=_MUTATED.ability, threshold=4)
