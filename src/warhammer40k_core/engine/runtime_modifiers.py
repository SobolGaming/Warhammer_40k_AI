from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Self, cast

from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.modifiers import (
    Modifier,
    ModifierTerm,
    RollModifier,
    RollModifierOperation,
)
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.core.weapon_profiles import WeaponProfile
from warhammer40k_core.core.weapon_skill_modifiers import same_weapon_skill_source
from warhammer40k_core.engine import runtime_binding_validation as _bindings
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    AllocatedAttackDamageModifierBinding,
    AllocatedAttackDamageModifierContext,
)
from warhammer40k_core.engine.attack_gathering_dependencies import (
    AttackGatheringDependency,
    validate_gathering_dependency,
    validate_save_gathering_characteristics,
)
from warhammer40k_core.engine.attack_gathering_wound_rules import (
    WoundGatheringHandler,
    WoundGatheringPredicate,
    validate_wound_gathering_handler,
)
from warhammer40k_core.engine.model_ability_grants import ModelAbilityGrantBinding
from warhammer40k_core.engine.movement_budget_modifiers import (
    MovementBudgetModifierApplication as MovementBudgetModifierApplication,
)
from warhammer40k_core.engine.movement_budget_modifiers import (
    MovementBudgetModifierContext as MovementBudgetModifierContext,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.post_roll_weapon_profile_modifiers import (
    PostRollWeaponProfileModifierBinding,
)
from warhammer40k_core.engine.runtime_characteristic_context import (
    UnitCharacteristicModifierContext as UnitCharacteristicModifierContext,
)
from warhammer40k_core.engine.saves import SaveOption
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.engine.source_backed_rerolls import (
    SourceBackedRerollPermissionContext,
    select_source_backed_reroll_permission_context,
    source_backed_reroll_permission_contexts_for_unit,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookBinding
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.objective_control_selection_scope import (
        ObjectiveControlSelectionScope,
    )
    from warhammer40k_core.engine.shooting_unit_selected_hooks import (
        ShootingUnitSelectedHookRegistry,
    )


type UnitCharacteristicModifierHandler = Callable[
    ["UnitCharacteristicModifierContext"],
    tuple[ModifierTerm, ...],
]
type HistoricalLeadershipModifierHandler = Callable[
    ["HistoricalBattleShockAuthorityContext", int], tuple[ModifierTerm, ...]
]
type HitRollModifierHandler = Callable[["HitRollModifierContext"], int]
type WoundRollModifierHandler = Callable[["WoundRollModifierContext"], int]
type DamageRollModifierHandler = Callable[["DamageRollModifierContext"], int]
type SaveOptionModifierHandler = Callable[
    ["SaveOptionModifierContext"],
    tuple[SaveOption, ...],
]
type MovementBudgetModifierHandler = Callable[
    ["MovementBudgetModifierContext"], tuple[ModifierTerm, ...]
]
type ObjectiveControlModifierHandler = Callable[
    ["ObjectiveControlModifierContext"], tuple[ModifierTerm, ...]
]
type AdvanceRollModifierHandler = Callable[
    ["AdvanceRollModifierContext"],
    tuple[RollModifier, ...],
]
type ChargeRollModifierHandler = Callable[
    ["ChargeRollModifierContext"],
    tuple[RollModifier, ...],
]
type WeaponProfileModifierHandler = Callable[["WeaponProfileModifierContext"], WeaponProfile]
type AttackRerollPermissionHandler = Callable[
    ["AttackRerollPermissionContext"],
    SourceBackedRerollPermissionContext | None,
]
type FailedSaveDamageReplacementHandler = Callable[
    ["FailedSaveDamageReplacementContext"],
    "FailedSaveDamageReplacement | None",
]


@dataclass(frozen=True, slots=True)
class HitRollModifierContext:
    state: GameState
    attacking_unit_instance_id: str
    attacker_model_instance_id: str
    target_unit_instance_id: str
    weapon_profile: WeaponProfile
    source_phase: BattlePhase

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Hit roll modifier state must be GameState.")
        object.__setattr__(
            self,
            "attacking_unit_instance_id",
            _validate_identifier(
                "attacking_unit_instance_id",
                self.attacking_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "attacker_model_instance_id",
            _validate_identifier("attacker_model_instance_id", self.attacker_model_instance_id),
        )
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        if type(self.weapon_profile) is not WeaponProfile:
            raise GameLifecycleError("Hit roll modifier profile must be WeaponProfile.")
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))


@dataclass(frozen=True, slots=True)
class HitRollMinimumUnmodifiedSuccessContext:
    state: GameState
    source_phase: BattlePhase
    attacking_unit_instance_id: str
    attacker_model_instance_id: str
    target_unit_instance_id: str
    weapon_profile: WeaponProfile
    targeting_rule_ids: tuple[str, ...]
    current_minimum_unmodified_success: int

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Hit roll minimum success state must be GameState.")
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))
        object.__setattr__(
            self,
            "attacking_unit_instance_id",
            _validate_identifier(
                "attacking_unit_instance_id",
                self.attacking_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "attacker_model_instance_id",
            _validate_identifier("attacker_model_instance_id", self.attacker_model_instance_id),
        )
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        if type(self.weapon_profile) is not WeaponProfile:
            raise GameLifecycleError("Hit roll minimum success profile must be WeaponProfile.")
        object.__setattr__(
            self,
            "targeting_rule_ids",
            _validate_identifier_tuple(
                "targeting_rule_ids",
                self.targeting_rule_ids,
                min_length=0,
                sort_values=True,
            ),
        )
        object.__setattr__(
            self,
            "current_minimum_unmodified_success",
            _validate_d6_target(
                "current_minimum_unmodified_success",
                self.current_minimum_unmodified_success,
            ),
        )


@dataclass(frozen=True, slots=True)
class WoundRollModifierContext:
    state: GameState
    source_phase: BattlePhase
    attacking_unit_instance_id: str
    attacker_model_instance_id: str
    target_unit_instance_id: str
    weapon_profile: WeaponProfile
    strength: int
    toughness: int

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Wound roll modifier state must be GameState.")
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))
        object.__setattr__(
            self,
            "attacking_unit_instance_id",
            _validate_identifier(
                "attacking_unit_instance_id",
                self.attacking_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "attacker_model_instance_id",
            _validate_identifier(
                "attacker_model_instance_id",
                self.attacker_model_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        if type(self.weapon_profile) is not WeaponProfile:
            raise GameLifecycleError("Wound roll modifier profile must be WeaponProfile.")
        object.__setattr__(self, "strength", _validate_positive_int("strength", self.strength))
        object.__setattr__(self, "toughness", _validate_positive_int("toughness", self.toughness))


@dataclass(frozen=True, slots=True)
class DamageRollModifierContext:
    state: GameState
    source_phase: BattlePhase
    attacking_unit_instance_id: str
    attacker_model_instance_id: str
    target_unit_instance_id: str
    weapon_profile: WeaponProfile
    current_value: int

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Damage roll modifier state must be GameState.")
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))
        object.__setattr__(
            self,
            "attacking_unit_instance_id",
            _validate_identifier(
                "attacking_unit_instance_id",
                self.attacking_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "attacker_model_instance_id",
            _validate_identifier(
                "attacker_model_instance_id",
                self.attacker_model_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        if type(self.weapon_profile) is not WeaponProfile:
            raise GameLifecycleError("Damage roll modifier profile must be WeaponProfile.")
        object.__setattr__(
            self,
            "current_value",
            _validate_positive_int("current_value", self.current_value),
        )


@dataclass(frozen=True, slots=True)
class SaveOptionModifierContext:
    state: GameState
    target_unit_instance_id: str
    save_options: tuple[SaveOption, ...]
    source_phase: BattlePhase | None = None
    attacking_unit_instance_id: str | None = None
    attacker_model_instance_id: str | None = None
    weapon_profile: WeaponProfile | None = None
    allocated_model_instance_id: str | None = None

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Save option modifier state must be GameState.")
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        object.__setattr__(
            self,
            "save_options",
            _validate_save_option_tuple("save_options", self.save_options),
        )
        object.__setattr__(
            self,
            "source_phase",
            None if self.source_phase is None else _battle_phase_from_token(self.source_phase),
        )
        object.__setattr__(
            self,
            "attacking_unit_instance_id",
            _validate_optional_identifier(
                "attacking_unit_instance_id",
                self.attacking_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "attacker_model_instance_id",
            _validate_optional_identifier(
                "attacker_model_instance_id",
                self.attacker_model_instance_id,
            ),
        )
        if self.weapon_profile is not None and type(self.weapon_profile) is not WeaponProfile:
            raise GameLifecycleError("Save option modifier profile must be WeaponProfile.")
        object.__setattr__(
            self,
            "allocated_model_instance_id",
            _validate_optional_identifier(
                "allocated_model_instance_id",
                self.allocated_model_instance_id,
            ),
        )


@dataclass(frozen=True, slots=True)
class ObjectiveControlModifierContext:
    state: GameState
    unit_instance_id: str
    model_instance_id: str
    base_objective_control: int
    current_objective_control: int

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Objective Control modifier state must be GameState.")
        object.__setattr__(
            self,
            "unit_instance_id",
            _validate_identifier("unit_instance_id", self.unit_instance_id),
        )
        object.__setattr__(
            self,
            "model_instance_id",
            _validate_identifier("model_instance_id", self.model_instance_id),
        )
        object.__setattr__(
            self,
            "base_objective_control",
            _validate_non_negative_int("base_objective_control", self.base_objective_control),
        )
        object.__setattr__(
            self,
            "current_objective_control",
            _validate_non_negative_int(
                "current_objective_control",
                self.current_objective_control,
            ),
        )


@dataclass(frozen=True, slots=True)
class AdvanceRollModifierContext:
    state: GameState
    unit_instance_id: str
    current_roll_modifiers: tuple[RollModifier, ...]

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Advance roll modifier state must be GameState.")
        object.__setattr__(
            self,
            "unit_instance_id",
            _validate_identifier("unit_instance_id", self.unit_instance_id),
        )
        object.__setattr__(
            self,
            "current_roll_modifiers",
            _validate_roll_modifier_tuple(
                "current_roll_modifiers",
                self.current_roll_modifiers,
            ),
        )


@dataclass(frozen=True, slots=True)
class ChargeRollModifierContext:
    state: GameState
    unit_instance_id: str
    current_roll_modifiers: tuple[RollModifier, ...]

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Charge roll modifier state must be GameState.")
        object.__setattr__(
            self,
            "unit_instance_id",
            _validate_identifier("unit_instance_id", self.unit_instance_id),
        )
        object.__setattr__(
            self,
            "current_roll_modifiers",
            _validate_roll_modifier_tuple(
                "current_roll_modifiers",
                self.current_roll_modifiers,
            ),
        )


@dataclass(frozen=True, slots=True)
class WeaponProfileModifierContext:
    state: GameState
    source_phase: BattlePhase
    attacking_unit_instance_id: str
    attacker_model_instance_id: str
    target_unit_instance_id: str
    weapon_profile: WeaponProfile

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Weapon profile modifier state must be GameState.")
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))
        object.__setattr__(
            self,
            "attacking_unit_instance_id",
            _validate_identifier(
                "attacking_unit_instance_id",
                self.attacking_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "attacker_model_instance_id",
            _validate_identifier(
                "attacker_model_instance_id",
                self.attacker_model_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        if type(self.weapon_profile) is not WeaponProfile:
            raise GameLifecycleError("Weapon profile modifier profile must be WeaponProfile.")


@dataclass(frozen=True, slots=True)
class AttackRerollPermissionContext:
    state: GameState
    player_id: str
    attacking_unit_instance_id: str
    attacker_model_instance_id: str | None
    target_unit_instance_id: str
    source_phase: BattlePhase
    roll_type: str
    timing_window: str
    weapon_profile: WeaponProfile | None = None
    shooting_type: ShootingType | None = None

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Attack reroll permission state must be GameState.")
        for field_name in (
            "player_id",
            "attacking_unit_instance_id",
            "target_unit_instance_id",
            "roll_type",
            "timing_window",
        ):
            object.__setattr__(
                self,
                field_name,
                _validate_identifier(field_name, getattr(self, field_name)),
            )
        if self.attacker_model_instance_id is not None:
            object.__setattr__(
                self,
                "attacker_model_instance_id",
                _validate_identifier(
                    "attacker_model_instance_id",
                    self.attacker_model_instance_id,
                ),
            )
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))
        if self.weapon_profile is not None and type(self.weapon_profile) is not WeaponProfile:
            raise GameLifecycleError("Attack reroll weapon_profile must be WeaponProfile.")
        if self.shooting_type is not None and type(self.shooting_type) is not ShootingType:
            raise GameLifecycleError("Attack reroll shooting_type must be ShootingType.")


@dataclass(frozen=True, slots=True)
class FailedSaveDamageReplacementContext:
    state: GameState
    attacking_unit_instance_id: str
    attacker_model_instance_id: str
    target_unit_instance_id: str
    allocated_model_instance_id: str
    source_phase: BattlePhase

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Failed-save damage replacement state must be GameState.")
        for field_name in (
            "attacking_unit_instance_id",
            "attacker_model_instance_id",
            "target_unit_instance_id",
            "allocated_model_instance_id",
        ):
            object.__setattr__(
                self,
                field_name,
                _validate_identifier(field_name, getattr(self, field_name)),
            )
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))


@dataclass(frozen=True, slots=True)
class FailedSaveDamageReplacement:
    source_id: str
    source_unit_instance_id: str
    replacement_damage: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        object.__setattr__(
            self,
            "source_unit_instance_id",
            _validate_identifier(
                "source_unit_instance_id",
                self.source_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "replacement_damage",
            _validate_non_negative_int("replacement_damage", self.replacement_damage),
        )


@dataclass(frozen=True, slots=True)
class UnitCharacteristicModifierBinding:
    modifier_id: str
    source_id: str
    handler: UnitCharacteristicModifierHandler
    historical_leadership_handler: HistoricalLeadershipModifierHandler | None = None

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="unit characteristic modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )
        if self.historical_leadership_handler is not None and not callable(
            self.historical_leadership_handler
        ):
            raise GameLifecycleError("Historical Leadership modifier handler must be callable.")


@dataclass(frozen=True, slots=True)
class HitRollModifierBinding:
    modifier_id: str
    source_id: str
    handler: HitRollModifierHandler

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="Hit roll modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class WoundRollModifierBinding:
    modifier_id: str
    source_id: str
    handler: WoundRollModifierHandler
    gathering_handler: WoundGatheringHandler | None = None
    gathering_predicate: WoundGatheringPredicate = WoundGatheringPredicate.ALWAYS

    def __post_init__(self) -> None:
        validate_wound_gathering_handler(self.gathering_handler, self.gathering_predicate)
        _validate_modifier_binding(
            field_prefix="Wound roll modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class DamageRollModifierBinding:
    modifier_id: str
    source_id: str
    handler: DamageRollModifierHandler

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="Damage roll modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class SaveOptionModifierBinding:
    modifier_id: str
    source_id: str
    handler: SaveOptionModifierHandler
    gathering_dependency: AttackGatheringDependency = AttackGatheringDependency.UNKNOWN
    gathering_modified_characteristics: tuple[Characteristic, ...] | None = None

    def __post_init__(self) -> None:
        validate_gathering_dependency(self.gathering_dependency)
        validate_save_gathering_characteristics(self.gathering_modified_characteristics)
        _validate_modifier_binding(
            field_prefix="save option modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class MovementBudgetModifierBinding:
    modifier_id: str
    source_id: str
    handler: MovementBudgetModifierHandler

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="movement budget modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class ObjectiveControlModifierBinding:
    modifier_id: str
    source_id: str
    handler: ObjectiveControlModifierHandler

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="Objective Control modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class AdvanceRollModifierBinding:
    modifier_id: str
    source_id: str
    handler: AdvanceRollModifierHandler

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="advance roll modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class ChargeRollModifierBinding:
    modifier_id: str
    source_id: str
    handler: ChargeRollModifierHandler

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="charge roll modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class WeaponProfileModifierBinding:
    modifier_id: str
    source_id: str
    handler: WeaponProfileModifierHandler
    required_detachment_id: str | None = None

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="weapon profile modifier",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )
        detachment_id = self.required_detachment_id
        if detachment_id is not None:
            detachment_id = _validate_identifier("required_detachment_id", detachment_id)
            object.__setattr__(self, "required_detachment_id", detachment_id)


@dataclass(frozen=True, slots=True)
class AttackRerollPermissionBinding:
    modifier_id: str
    source_id: str
    handler: AttackRerollPermissionHandler

    def __post_init__(self) -> None:
        _validate_modifier_binding(
            field_prefix="attack reroll permission",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class FailedSaveDamageReplacementBinding:
    modifier_id: str
    source_id: str
    handler: FailedSaveDamageReplacementHandler
    gathering_dependency: AttackGatheringDependency = AttackGatheringDependency.UNKNOWN

    def __post_init__(self) -> None:
        validate_gathering_dependency(self.gathering_dependency)
        _validate_modifier_binding(
            field_prefix="failed-save damage replacement",
            modifier_id=self.modifier_id,
            source_id=self.source_id,
            handler=self.handler,
        )


@dataclass(frozen=True, slots=True)
class RuntimeModifierRegistry:
    modifier_permission_indexes: tuple[tuple[str, AbilityCatalogIndex], ...] = ()
    objective_control_selection_scope: ObjectiveControlSelectionScope | None = None
    unit_characteristic_modifier_bindings: tuple[UnitCharacteristicModifierBinding, ...] = ()
    hit_roll_modifier_bindings: tuple[HitRollModifierBinding, ...] = ()
    model_ability_grant_bindings: tuple[ModelAbilityGrantBinding, ...] = ()
    wound_roll_modifier_bindings: tuple[WoundRollModifierBinding, ...] = ()
    damage_roll_modifier_bindings: tuple[DamageRollModifierBinding, ...] = ()
    allocated_attack_damage_modifier_bindings: tuple[
        AllocatedAttackDamageModifierBinding,
        ...,
    ] = ()
    save_option_modifier_bindings: tuple[SaveOptionModifierBinding, ...] = ()
    movement_budget_modifier_bindings: tuple[MovementBudgetModifierBinding, ...] = ()
    objective_control_modifier_bindings: tuple[ObjectiveControlModifierBinding, ...] = ()
    advance_roll_modifier_bindings: tuple[AdvanceRollModifierBinding, ...] = ()
    charge_roll_modifier_bindings: tuple[ChargeRollModifierBinding, ...] = ()
    weapon_profile_modifier_bindings: tuple[WeaponProfileModifierBinding, ...] = ()
    post_roll_weapon_profile_modifier_bindings: tuple[
        PostRollWeaponProfileModifierBinding,
        ...,
    ] = ()
    attack_reroll_permission_bindings: tuple[AttackRerollPermissionBinding, ...] = ()
    failed_save_damage_replacement_bindings: tuple[
        FailedSaveDamageReplacementBinding,
        ...,
    ] = ()

    # Each reaction entry point already receives the owning bundle's modifiers.
    # Carry only automatic selection effects explicitly valid outside Shooting.
    reaction_shooter_hooks: ShootingUnitSelectedHookRegistry | None = None
    leadership_roll_hooks: tuple[BattleShockHookBinding, ...] = ()

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.runtime_modifier_permissions import (
            validate_permission_indexes,
        )

        if self.leadership_roll_hooks:
            from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookRegistry

            ordered = BattleShockHookRegistry.from_bindings(self.leadership_roll_hooks).bindings
            if any(hook.leadership_roll_handler is None for hook in ordered):
                raise GameLifecycleError("Missing Leadership roll handler.")
            object.__setattr__(self, "leadership_roll_hooks", ordered)
        if self.reaction_shooter_hooks is not None:
            from warhammer40k_core.engine.shooting_unit_selected_hooks import (
                ShootingUnitSelectedHookRegistry,
            )

            if type(self.reaction_shooter_hooks) is not ShootingUnitSelectedHookRegistry or any(
                not binding.applies_out_of_phase for binding in self.reaction_shooter_hooks.bindings
            ):
                raise GameLifecycleError("Invalid automatic reaction shooter bindings.")
        validate_permission_indexes(self.modifier_permission_indexes)
        self._bind(
            "unit_characteristic_modifier_bindings",
            self.unit_characteristic_modifier_bindings,
            UnitCharacteristicModifierBinding,
        )
        self._bind(
            "hit_roll_modifier_bindings", self.hit_roll_modifier_bindings, HitRollModifierBinding
        )
        self._bind(
            "model_ability_grant_bindings",
            self.model_ability_grant_bindings,
            ModelAbilityGrantBinding,
        )
        self._bind(
            "wound_roll_modifier_bindings",
            self.wound_roll_modifier_bindings,
            WoundRollModifierBinding,
        )
        self._bind(
            "damage_roll_modifier_bindings",
            self.damage_roll_modifier_bindings,
            DamageRollModifierBinding,
        )
        self._bind(
            "allocated_attack_damage_modifier_bindings",
            self.allocated_attack_damage_modifier_bindings,
            AllocatedAttackDamageModifierBinding,
        )
        self._bind(
            "save_option_modifier_bindings",
            self.save_option_modifier_bindings,
            SaveOptionModifierBinding,
        )
        self._bind(
            "movement_budget_modifier_bindings",
            self.movement_budget_modifier_bindings,
            MovementBudgetModifierBinding,
        )
        self._bind(
            "objective_control_modifier_bindings",
            self.objective_control_modifier_bindings,
            ObjectiveControlModifierBinding,
        )
        self._bind(
            "advance_roll_modifier_bindings",
            self.advance_roll_modifier_bindings,
            AdvanceRollModifierBinding,
        )
        self._bind(
            "charge_roll_modifier_bindings",
            self.charge_roll_modifier_bindings,
            ChargeRollModifierBinding,
        )
        self._bind(
            "weapon_profile_modifier_bindings",
            self.weapon_profile_modifier_bindings,
            WeaponProfileModifierBinding,
        )
        self._bind(
            "post_roll_weapon_profile_modifier_bindings",
            self.post_roll_weapon_profile_modifier_bindings,
            PostRollWeaponProfileModifierBinding,
        )
        self._bind(
            "attack_reroll_permission_bindings",
            self.attack_reroll_permission_bindings,
            AttackRerollPermissionBinding,
        )
        self._bind(
            "failed_save_damage_replacement_bindings",
            self.failed_save_damage_replacement_bindings,
            FailedSaveDamageReplacementBinding,
        )

    def _bind[T: _bindings.RuntimeBindingIdentity](
        self, field: str, bindings: tuple[T, ...], kind: type[T]
    ) -> None:
        values = _bindings.validate_bindings(f"RuntimeModifierRegistry {field}", bindings, kind)
        object.__setattr__(self, field, values)

    @classmethod
    def empty(cls) -> Self:
        return cls()

    def modifier_permission_index(self, player_id: str) -> AbilityCatalogIndex:
        from warhammer40k_core.engine.runtime_modifier_permissions import permission_index_for_owner

        return permission_index_for_owner(self.modifier_permission_indexes, player_id)

    @classmethod
    def from_bindings(
        cls,
        *,
        modifier_permission_indexes: tuple[tuple[str, AbilityCatalogIndex], ...] = (),
        reaction_shooter_hooks: ShootingUnitSelectedHookRegistry | None = None,
        leadership_roll_hooks: tuple[BattleShockHookBinding, ...] = (),
        unit_characteristic_modifier_bindings: tuple[
            UnitCharacteristicModifierBinding,
            ...,
        ] = (),
        hit_roll_modifier_bindings: tuple[HitRollModifierBinding, ...] = (),
        model_ability_grant_bindings: tuple[ModelAbilityGrantBinding, ...] = (),
        wound_roll_modifier_bindings: tuple[WoundRollModifierBinding, ...] = (),
        damage_roll_modifier_bindings: tuple[DamageRollModifierBinding, ...] = (),
        allocated_attack_damage_modifier_bindings: tuple[
            AllocatedAttackDamageModifierBinding,
            ...,
        ] = (),
        save_option_modifier_bindings: tuple[SaveOptionModifierBinding, ...] = (),
        movement_budget_modifier_bindings: tuple[MovementBudgetModifierBinding, ...] = (),
        objective_control_modifier_bindings: tuple[ObjectiveControlModifierBinding, ...] = (),
        advance_roll_modifier_bindings: tuple[AdvanceRollModifierBinding, ...] = (),
        charge_roll_modifier_bindings: tuple[ChargeRollModifierBinding, ...] = (),
        weapon_profile_modifier_bindings: tuple[WeaponProfileModifierBinding, ...] = (),
        post_roll_weapon_profile_modifier_bindings: tuple[
            PostRollWeaponProfileModifierBinding,
            ...,
        ] = (),
        attack_reroll_permission_bindings: tuple[AttackRerollPermissionBinding, ...] = (),
        failed_save_damage_replacement_bindings: tuple[
            FailedSaveDamageReplacementBinding,
            ...,
        ] = (),
    ) -> Self:
        return cls(
            modifier_permission_indexes=modifier_permission_indexes,
            reaction_shooter_hooks=reaction_shooter_hooks,
            leadership_roll_hooks=leadership_roll_hooks,
            unit_characteristic_modifier_bindings=unit_characteristic_modifier_bindings,
            hit_roll_modifier_bindings=hit_roll_modifier_bindings,
            model_ability_grant_bindings=model_ability_grant_bindings,
            wound_roll_modifier_bindings=wound_roll_modifier_bindings,
            damage_roll_modifier_bindings=damage_roll_modifier_bindings,
            allocated_attack_damage_modifier_bindings=(allocated_attack_damage_modifier_bindings),
            save_option_modifier_bindings=save_option_modifier_bindings,
            movement_budget_modifier_bindings=movement_budget_modifier_bindings,
            objective_control_modifier_bindings=objective_control_modifier_bindings,
            advance_roll_modifier_bindings=advance_roll_modifier_bindings,
            charge_roll_modifier_bindings=charge_roll_modifier_bindings,
            weapon_profile_modifier_bindings=weapon_profile_modifier_bindings,
            post_roll_weapon_profile_modifier_bindings=(post_roll_weapon_profile_modifier_bindings),
            attack_reroll_permission_bindings=attack_reroll_permission_bindings,
            failed_save_damage_replacement_bindings=(failed_save_damage_replacement_bindings),
        )

    def all_unit_characteristic_bindings(self) -> tuple[UnitCharacteristicModifierBinding, ...]:
        return self.unit_characteristic_modifier_bindings

    def all_hit_roll_bindings(self) -> tuple[HitRollModifierBinding, ...]:
        return self.hit_roll_modifier_bindings

    def all_wound_roll_bindings(self) -> tuple[WoundRollModifierBinding, ...]:
        return self.wound_roll_modifier_bindings

    def all_damage_roll_bindings(self) -> tuple[DamageRollModifierBinding, ...]:
        return self.damage_roll_modifier_bindings

    def all_allocated_attack_damage_bindings(
        self,
    ) -> tuple[AllocatedAttackDamageModifierBinding, ...]:
        return self.allocated_attack_damage_modifier_bindings

    def all_save_option_bindings(self) -> tuple[SaveOptionModifierBinding, ...]:
        return self.save_option_modifier_bindings

    def all_movement_budget_bindings(self) -> tuple[MovementBudgetModifierBinding, ...]:
        return self.movement_budget_modifier_bindings

    def all_objective_control_bindings(self) -> tuple[ObjectiveControlModifierBinding, ...]:
        return self.objective_control_modifier_bindings

    def all_advance_roll_bindings(self) -> tuple[AdvanceRollModifierBinding, ...]:
        return self.advance_roll_modifier_bindings

    def all_charge_roll_bindings(self) -> tuple[ChargeRollModifierBinding, ...]:
        return self.charge_roll_modifier_bindings

    def all_weapon_profile_bindings(self) -> tuple[WeaponProfileModifierBinding, ...]:
        return self.weapon_profile_modifier_bindings

    def all_attack_reroll_permission_bindings(
        self,
    ) -> tuple[AttackRerollPermissionBinding, ...]:
        return self.attack_reroll_permission_bindings

    def attack_reroll_permission_context(
        self,
        context: AttackRerollPermissionContext,
    ) -> SourceBackedRerollPermissionContext | None:
        return select_source_backed_reroll_permission_context(
            self.attack_reroll_permission_contexts(context)
        )

    def attack_reroll_permission_contexts(
        self,
        context: AttackRerollPermissionContext,
    ) -> tuple[SourceBackedRerollPermissionContext, ...]:
        if type(context) is not AttackRerollPermissionContext:
            raise GameLifecycleError("Attack reroll permissions require a context.")
        return tuple(
            candidate
            for binding in self.attack_reroll_permission_bindings
            if (candidate := binding.handler(context)) is not None
        )

    def failed_save_damage_replacement(
        self,
        context: FailedSaveDamageReplacementContext,
    ) -> FailedSaveDamageReplacement | None:
        if type(context) is not FailedSaveDamageReplacementContext:
            raise GameLifecycleError("Failed-save damage replacements require a context.")
        candidates = tuple(
            candidate
            for binding in self.failed_save_damage_replacement_bindings
            if (candidate := binding.handler(context)) is not None
        )
        if len(candidates) > 1:
            raise GameLifecycleError("Multiple failed-save damage replacements are available.")
        return candidates[0] if candidates else None

    def unit_characteristic_operations(
        self,
        context: UnitCharacteristicModifierContext,
    ) -> tuple[Modifier, ...]:
        from warhammer40k_core.engine.runtime_characteristic_modifiers import (
            runtime_characteristic_operations,
        )

        return runtime_characteristic_operations(
            context=context,
            bindings=self.unit_characteristic_modifier_bindings,
        )

    def objective_control_operations(
        self,
        context: ObjectiveControlModifierContext,
        *,
        value: CharacteristicValue,
    ) -> tuple[Modifier, ...]:
        from warhammer40k_core.engine.runtime_characteristic_modifiers import (
            runtime_objective_control_operations,
        )

        return runtime_objective_control_operations(
            context=context,
            value=value,
            bindings=self.objective_control_modifier_bindings,
        )

    def modified_unit_characteristic(self, context: UnitCharacteristicModifierContext) -> int:
        from warhammer40k_core.engine.runtime_characteristic_modifiers import (
            resolve_runtime_characteristic,
        )

        return resolve_runtime_characteristic(
            context=context, bindings=self.unit_characteristic_modifier_bindings
        ).final

    def hit_roll_modifiers(self, context: HitRollModifierContext) -> tuple[RollModifier, ...]:
        if type(context) is not HitRollModifierContext:
            raise GameLifecycleError("Hit roll modifiers require a context.")
        from warhammer40k_core.engine.attack_hit_modifiers import registered_hit_roll_modifiers

        return registered_hit_roll_modifiers(context, self.hit_roll_modifier_bindings)

    def hit_roll_modifier(self, context: HitRollModifierContext) -> int:
        return sum(modifier.operand for modifier in self.hit_roll_modifiers(context))

    def minimum_unmodified_hit_success(
        self,
        context: HitRollMinimumUnmodifiedSuccessContext,
    ) -> int:
        if type(context) is not HitRollMinimumUnmodifiedSuccessContext:
            raise GameLifecycleError("Hit roll minimum success modifiers require a context.")
        from warhammer40k_core.engine.generic_rule_attack_hooks import (
            generic_rule_minimum_unmodified_hit_success,
        )

        return _validate_d6_target(
            "generic hit roll minimum success",
            generic_rule_minimum_unmodified_hit_success(context),
        )

    def wound_roll_modifiers(self, context: WoundRollModifierContext) -> tuple[RollModifier, ...]:
        if type(context) is not WoundRollModifierContext:
            raise GameLifecycleError("Wound roll modifiers require a context.")
        from warhammer40k_core.engine.runtime_attack_modifiers import (
            registered_wound_roll_modifiers,
        )

        return registered_wound_roll_modifiers(context, self.wound_roll_modifier_bindings)

    def wound_roll_modifier(self, context: WoundRollModifierContext) -> int:
        return sum(modifier.operand for modifier in self.wound_roll_modifiers(context))

    def damage_roll_modifiers(self, context: DamageRollModifierContext) -> tuple[RollModifier, ...]:
        if type(context) is not DamageRollModifierContext:
            raise GameLifecycleError("Damage roll modifiers require a context.")
        from warhammer40k_core.engine.runtime_attack_modifiers import (
            registered_damage_roll_modifiers,
        )

        return registered_damage_roll_modifiers(context, self.damage_roll_modifier_bindings)

    def damage_roll_modifier(self, context: DamageRollModifierContext) -> int:
        return sum(modifier.operand for modifier in self.damage_roll_modifiers(context))

    def allocated_attack_damage_modifiers(
        self,
        context: AllocatedAttackDamageModifierContext,
    ) -> tuple[RollModifier, ...]:
        if type(context) is not AllocatedAttackDamageModifierContext:
            raise GameLifecycleError("Allocated-attack Damage modifiers require a context.")
        from warhammer40k_core.engine.runtime_attack_modifiers import (
            registered_allocated_attack_damage_modifiers,
        )

        return registered_allocated_attack_damage_modifiers(
            context,
            self.allocated_attack_damage_modifier_bindings,
        )

    def allocated_attack_damage_modifier(
        self,
        context: AllocatedAttackDamageModifierContext,
    ) -> int:
        modifiers = self.allocated_attack_damage_modifiers(context)
        if any(item.operation is not RollModifierOperation.ADD for item in modifiers):
            raise GameLifecycleError(
                "Non-additive allocated Damage requires the characteristic stack."
            )
        return sum(modifier.operand for modifier in modifiers)

    def modified_save_options(
        self,
        context: SaveOptionModifierContext,
    ) -> tuple[SaveOption, ...]:
        if type(context) is not SaveOptionModifierContext:
            raise GameLifecycleError("Save option modifiers require a context.")
        from warhammer40k_core.engine.generic_rule_attack_hooks import (
            generic_rule_modified_save_options,
        )

        current = context.save_options
        for binding in self.save_option_modifier_bindings:
            current = _validate_save_option_tuple(
                f"{binding.modifier_id} returned save_options",
                binding.handler(replace(context, save_options=current)),
            )
        return generic_rule_modified_save_options(replace(context, save_options=current))

    def modified_movement_inches(self, context: MovementBudgetModifierContext) -> float:
        current, _applications = self.movement_budget_modifier_trace(context)
        return current

    def movement_budget_modifier_trace(
        self,
        context: MovementBudgetModifierContext,
    ) -> tuple[float, tuple[MovementBudgetModifierApplication, ...]]:
        from warhammer40k_core.engine.movement_budget_modifiers import (
            movement_budget_modifier_trace,
        )

        return movement_budget_modifier_trace(
            context=context,
            bindings=self.movement_budget_modifier_bindings,
        )

    def modified_objective_control(self, context: ObjectiveControlModifierContext) -> int:
        if type(context) is not ObjectiveControlModifierContext:
            raise GameLifecycleError("Objective Control modifiers require a context.")
        value = CharacteristicValue.from_raw(
            Characteristic.OBJECTIVE_CONTROL, context.current_objective_control
        )
        return self.resolve_objective_control(context, value=value).final

    def resolve_objective_control(
        self,
        context: ObjectiveControlModifierContext,
        *,
        value: CharacteristicValue,
    ) -> CharacteristicValue:
        from warhammer40k_core.engine.runtime_characteristic_modifiers import (
            resolve_runtime_objective_control,
        )

        scope = self.objective_control_selection_scope
        if scope is not None and scope.includes(context.model_instance_id):
            return scope.resolve(registry=self, context=context, value=value)
        return resolve_runtime_objective_control(
            context=context,
            value=value,
            bindings=self.objective_control_modifier_bindings,
        )

    def advance_roll_modifiers(
        self,
        context: AdvanceRollModifierContext,
        *,
        apply_selection: bool = True,
    ) -> tuple[RollModifier, ...]:
        if type(context) is not AdvanceRollModifierContext:
            raise GameLifecycleError("Advance roll modifiers require a context.")
        current = context.current_roll_modifiers
        for binding in self.advance_roll_modifier_bindings:
            current = _validate_roll_modifier_tuple(
                f"{binding.modifier_id} returned advance roll modifiers",
                binding.handler(replace(context, current_roll_modifiers=current)),
            )
        from warhammer40k_core.engine.generic_rule_attack_hooks import (
            generic_rule_movement_roll_modifiers,
        )

        current = generic_rule_movement_roll_modifiers(
            replace(context, current_roll_modifiers=current)
        )
        from warhammer40k_core.engine.catalog_modifier_ignore import ModifierIgnoreKind
        from warhammer40k_core.engine.movement_modifier_evaluation import (
            movement_evaluation_ignored_ids,
        )

        if not apply_selection:
            return current
        ignored_ids = frozenset(
            movement_evaluation_ignored_ids(
                state=context.state,
                unit_instance_id=context.unit_instance_id,
                kind=ModifierIgnoreKind.ADVANCE_ROLL,
                modifiers=current,
            )
        )
        return tuple(modifier for modifier in current if modifier.modifier_id not in ignored_ids)

    def leadership_roll_modifiers(
        self, *, state: GameState, unit_instance_id: str, occurrence_id: str
    ) -> tuple[RollModifier, ...]:
        modifiers: list[RollModifier] = []
        for hook in self.leadership_roll_hooks:
            handler = hook.leadership_roll_handler
            if handler is None:
                raise GameLifecycleError("Missing Leadership roll handler.")
            values = _validate_roll_modifier_tuple(
                "Leadership roll modifiers", handler(state, unit_instance_id, occurrence_id)
            )
            if any(value.source_id != hook.source_id for value in values):
                raise GameLifecycleError("Leadership roll modifier source differs from its hook.")
            modifiers.extend(values)
        return _validate_roll_modifier_tuple("Leadership roll modifiers", tuple(modifiers))

    def charge_roll_modifiers(
        self,
        context: ChargeRollModifierContext,
        *,
        apply_selection: bool = True,
    ) -> tuple[RollModifier, ...]:
        if type(context) is not ChargeRollModifierContext:
            raise GameLifecycleError("Charge roll modifiers require a context.")
        from warhammer40k_core.engine.generic_rule_attack_hooks import (
            generic_rule_movement_roll_modifiers,
        )

        current = context.current_roll_modifiers
        for binding in self.charge_roll_modifier_bindings:
            current = _validate_roll_modifier_tuple(
                f"{binding.modifier_id} returned charge roll modifiers",
                binding.handler(replace(context, current_roll_modifiers=current)),
            )
        current = generic_rule_movement_roll_modifiers(
            replace(context, current_roll_modifiers=current)
        )
        from warhammer40k_core.engine.catalog_modifier_ignore import ModifierIgnoreKind
        from warhammer40k_core.engine.movement_modifier_evaluation import (
            movement_evaluation_ignored_ids,
        )

        if not apply_selection:
            return current
        ignored_ids = frozenset(
            movement_evaluation_ignored_ids(
                state=context.state,
                unit_instance_id=context.unit_instance_id,
                kind=ModifierIgnoreKind.CHARGE_ROLL,
                modifiers=current,
            )
        )
        return tuple(modifier for modifier in current if modifier.modifier_id not in ignored_ids)

    def modified_weapon_profile(
        self,
        context: WeaponProfileModifierContext,
    ) -> WeaponProfile:
        if type(context) is not WeaponProfileModifierContext:
            raise GameLifecycleError("Weapon profile modifiers require a context.")
        from warhammer40k_core.engine.generic_rule_attack_hooks import (
            generic_rule_modified_weapon_profile,
        )

        current = context.weapon_profile
        for binding in self.weapon_profile_modifier_bindings:
            updated = _validate_weapon_profile(
                f"{binding.modifier_id} returned weapon profile",
                binding.handler(replace(context, weapon_profile=current)),
            )
            if (
                (updated.skill != current.skill and not updated.skill_modifiers)
                or not same_weapon_skill_source(updated, current)
                or not set(current.skill_modifiers).issubset(updated.skill_modifiers)
            ):
                raise GameLifecycleError("Weapon skill provider discarded source operations.")
            current = updated
        return generic_rule_modified_weapon_profile(replace(context, weapon_profile=current))


def unified_attack_reroll_permission_contexts_for_unit(
    *,
    state: GameState,
    player_id: str,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str | None,
    target_unit_instance_id: str | None,
    source_phase: BattlePhase,
    attack_kind: str,
    roll_type: str,
    registry: RuntimeModifierRegistry,
    weapon_profile: WeaponProfile | None = None,
    shooting_type: ShootingType | None = None,
) -> tuple[SourceBackedRerollPermissionContext, ...]:
    source_backed_contexts = source_backed_reroll_permission_contexts_for_unit(
        state=state,
        player_id=player_id,
        unit_instance_id=attacking_unit_instance_id,
        model_instance_id=attacker_model_instance_id,
        roll_type=roll_type,
        timing_window=roll_type,
        attack_kind=attack_kind,
        target_unit_instance_id=target_unit_instance_id,
    )
    if target_unit_instance_id is None or roll_type.startswith("attack_sequence.save."):
        return source_backed_contexts
    catalog_contexts = registry.attack_reroll_permission_contexts(
        AttackRerollPermissionContext(
            state=state,
            player_id=player_id,
            attacking_unit_instance_id=attacking_unit_instance_id,
            attacker_model_instance_id=attacker_model_instance_id,
            target_unit_instance_id=target_unit_instance_id,
            source_phase=source_phase,
            roll_type=roll_type,
            timing_window=roll_type,
            weapon_profile=weapon_profile,
            shooting_type=shooting_type,
        )
    )
    return (*source_backed_contexts, *catalog_contexts)


def _validate_modifier_binding(
    *,
    field_prefix: str,
    modifier_id: object,
    source_id: object,
    handler: object,
) -> None:
    _validate_identifier(f"{field_prefix} modifier_id", modifier_id)
    _validate_identifier(f"{field_prefix} source_id", source_id)
    if not callable(handler):
        raise GameLifecycleError(f"{field_prefix} handler must be callable.")


def _validate_save_option_tuple(field_name: str, value: object) -> tuple[SaveOption, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError(f"{field_name} must be a tuple.")
    options: list[SaveOption] = []
    for option in cast(tuple[object, ...], value):
        if type(option) is not SaveOption:
            raise GameLifecycleError(f"{field_name} must contain SaveOption values.")
        options.append(option)
    return tuple(options)


def _validate_roll_modifier_tuple(field_name: str, value: object) -> tuple[RollModifier, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError(f"{field_name} must be a tuple.")
    modifiers: list[RollModifier] = []
    seen: set[str] = set()
    for modifier in cast(tuple[object, ...], value):
        if type(modifier) is not RollModifier:
            raise GameLifecycleError(f"{field_name} must contain RollModifier values.")
        if modifier.modifier_id in seen:
            raise GameLifecycleError(f"{field_name} must not duplicate modifier IDs.")
        seen.add(modifier.modifier_id)
        modifiers.append(modifier)
    return tuple(modifiers)


def _validate_weapon_profile(field_name: str, value: object) -> WeaponProfile:
    if type(value) is not WeaponProfile:
        raise GameLifecycleError(f"{field_name} must be a WeaponProfile.")
    return value


def _battle_phase_from_token(token: object) -> BattlePhase:
    if type(token) is BattlePhase:
        return token
    if type(token) is not str:
        raise GameLifecycleError("Runtime modifier BattlePhase must be a BattlePhase.")
    try:
        return BattlePhase(token)
    except ValueError as exc:
        raise GameLifecycleError(f"Unsupported runtime modifier BattlePhase: {token}.") from exc


def _validate_non_negative_int(field_name: str, value: object) -> int:
    integer = _validate_int(field_name, value)
    if integer < 0:
        raise GameLifecycleError(f"{field_name} must not be negative.")
    return integer


def _validate_positive_int(field_name: str, value: object) -> int:
    integer = _validate_int(field_name, value)
    if integer <= 0:
        raise GameLifecycleError(f"{field_name} must be positive.")
    return integer


def _validate_d6_target(field_name: str, value: object) -> int:
    integer = _validate_int(field_name, value)
    if not 2 <= integer <= 6:
        raise GameLifecycleError(f"{field_name} must be between 2 and 6.")
    return integer


def _validate_int(field_name: str, value: object) -> int:
    if type(value) is not int:
        raise GameLifecycleError(f"{field_name} must be an int.")
    return value


_validate_identifier = IdentifierValidator(GameLifecycleError)


def _validate_identifier_tuple(
    field_name: str,
    value: object,
    *,
    min_length: int,
    sort_values: bool,
) -> tuple[str, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError(f"{field_name} must be a tuple.")
    identifiers = tuple(
        _validate_identifier(field_name, item) for item in cast(tuple[object, ...], value)
    )
    if len(identifiers) < min_length:
        raise GameLifecycleError(f"{field_name} must contain at least {min_length} values.")
    if len(set(identifiers)) != len(identifiers):
        raise GameLifecycleError(f"{field_name} must not contain duplicates.")
    if sort_values:
        return tuple(sorted(identifiers))
    return identifiers


def _validate_optional_identifier(field_name: str, value: object | None) -> str | None:
    return None if value is None else _validate_identifier(field_name, value)
