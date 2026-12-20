"""December Thrall leader effects from the printed physical bearer in an attached unit."""

from dataclasses import dataclass

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.attack_gathering_dependencies import AttackGatheringDependency
from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_leading_source_unit_applies,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AdvanceRollModifierBinding,
    AdvanceRollModifierContext,
    ChargeRollModifierBinding,
    ChargeRollModifierContext,
    HitRollModifierBinding,
    HitRollModifierContext,
    SaveOptionModifierBinding,
    SaveOptionModifierContext,
    WoundRollModifierBinding,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.save_modifier_operations import (
    save_options_with_invulnerable_characteristic,
)
from warhammer40k_core.engine.saves import SaveOption
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_thralls_2026_12 as thralls,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    shadow_legion_allies_v1008 as allies,
)


@dataclass(frozen=True, slots=True)
class _LeadingGrant:
    slug: str
    profile: str
    ability: str

    @property
    def sheet(self) -> str:
        return thralls.SORCERER_ID if self.slug == "sorcerer" else "csm-v1008:" + self.slug

    @property
    def rule(self) -> str:
        return self.sheet + ":" + self.ability

    @property
    def source(self) -> str:
        return "40k-app:v1008:chaos-space-marines:" + self.slug

    def authority(self) -> DatasheetAbilityDescriptor:
        if self.sheet == thralls.SORCERER_ID:
            sheet = thralls.component()[0]
        else:
            (sheet,) = tuple(
                a.sheet for a in allies.assemblies().allies if a.sheet.datasheet_id == self.sheet
            )
        (grant,) = tuple(
            a for a in sheet.abilities if a.ability_id == self.rule and a.source_id == self.source
        )
        return grant

    def applies(self, state: GameState, unit_id: str, model_id: str | None = None) -> bool:
        view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        if not view.is_attached_rules_unit:
            return False
        for component in view.rules_present_components:
            owner = component.unit
            if component.role not in {"leader", "support"} or owner.datasheet_id != self.sheet:
                continue
            grants = tuple(a for a in owner.datasheet_abilities if a.ability_id == self.rule)
            # The legacy Sorcerer can share a numeric id without the December source.
            if self.sheet == thralls.SORCERER_ID and not any(
                a.source_id == self.source for a in owner.datasheet_abilities
            ):
                continue
            if grants != (self.authority(),):
                raise GameLifecycleError("December allied leader descriptor drift.")
            if not conditional_leading_source_unit_applies(
                state=state,
                rules_unit_instance_id=unit_id,
                source_unit_instance_id=owner.unit_instance_id,
            ):
                continue
            active = active_ability_model_ids_for_unit(state=state, unit=owner)
            if not any(
                m.model_profile_id == self.sheet + ":" + self.profile
                and m.model_instance_id in active
                for m in owner.own_models
            ):
                continue
            if model_id is None:
                return True
            return any(
                m.model_instance_id == model_id
                and (m.is_alive or model_id in view.retained_model_ids)
                for m in view.own_models
            )
        return False


_ZEALOTRY = _LeadingGrant("dark-apostle", "dark-apostle", "dark-zealotry")
_DAEMONKIN = _LeadingGrant("master-of-possession", "master-of-possession", "daemonkin")
_FLOCK = _LeadingGrant("dark-commune", "cult-demagogue", "faithful-flock")
_PRESCIENCE = _LeadingGrant("sorcerer", "sorcerer", "prescience")


def _zealotry(context: WoundRollModifierContext | WoundGatheringContext) -> int:
    return int(
        context.weapon_profile.range_profile.kind is RangeProfileKind.MELEE
        and _ZEALOTRY.applies(
            context.state, context.attacking_unit_instance_id, context.attacker_model_instance_id
        )
    )


def _daemonkin(
    context: AdvanceRollModifierContext | ChargeRollModifierContext,
) -> tuple[RollModifier, ...]:
    mods = context.current_roll_modifiers
    if not _DAEMONKIN.applies(context.state, context.unit_instance_id):
        return mods
    bonus = RollModifier(_DAEMONKIN.rule, 1, source_id=_DAEMONKIN.source)
    if any(m.modifier_id == bonus.modifier_id for m in mods):
        raise GameLifecycleError("Daemonkin bonus already present.")
    return (*mods, bonus)


def _flock(context: SaveOptionModifierContext) -> tuple[SaveOption, ...]:
    if (
        not context.save_options
        or context.allocated_model_instance_id is None
        or not _FLOCK.applies(
            context.state, context.target_unit_instance_id, context.allocated_model_instance_id
        )
    ):
        return context.save_options
    return save_options_with_invulnerable_characteristic(
        context.save_options, target_number=5, source_id=_FLOCK.source, only_if_better=True
    )


def _prescience(context: HitRollModifierContext) -> int:
    return -int(_PRESCIENCE.applies(context.state, context.target_unit_instance_id))


def zealotry() -> WoundRollModifierBinding:
    return WoundRollModifierBinding(
        _ZEALOTRY.rule, _ZEALOTRY.source, _zealotry, gathering_handler=_zealotry
    )


def prescience() -> HitRollModifierBinding:
    return HitRollModifierBinding(_PRESCIENCE.rule, _PRESCIENCE.source, _prescience)


def flock() -> SaveOptionModifierBinding:
    return SaveOptionModifierBinding(
        _FLOCK.rule,
        _FLOCK.source,
        _flock,
        gathering_dependency=AttackGatheringDependency.TARGET_ONLY,
        gathering_modified_characteristics=(Characteristic.INVULNERABLE_SAVE,),
    )


def daemonkin_advance() -> AdvanceRollModifierBinding:
    return AdvanceRollModifierBinding(_DAEMONKIN.rule, _DAEMONKIN.source, _daemonkin)


def daemonkin_charge() -> ChargeRollModifierBinding:
    return ChargeRollModifierBinding(_DAEMONKIN.rule, _DAEMONKIN.source, _daemonkin)
