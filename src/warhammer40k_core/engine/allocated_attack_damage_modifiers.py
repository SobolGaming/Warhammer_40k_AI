from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.core.modifiers import RollModifierOperation
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.core.weapon_profiles import WeaponProfile
from warhammer40k_core.engine.attack_gathering_dependencies import (
    AttackGatheringDependency,
    validate_gathering_dependency,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.faction_content.activation import RuntimeContentActivation
    from warhammer40k_core.engine.game_state import GameState

type AllocatedAttackDamageModifierHandler = Callable[["AllocatedAttackDamageModifierContext"], int]


@dataclass(frozen=True, slots=True)
class AllocatedAttackDamageModifierContext:
    state: GameState
    source_phase: BattlePhase
    attacking_unit_instance_id: str
    attacker_model_instance_id: str
    target_unit_instance_id: str
    allocated_model_instance_id: str
    weapon_profile: WeaponProfile
    current_value: int

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Allocated-attack Damage modifier state must be GameState.")
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))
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
        if type(self.weapon_profile) is not WeaponProfile:
            raise GameLifecycleError(
                "Allocated-attack Damage modifier profile must be WeaponProfile."
            )
        if type(self.current_value) is not int or self.current_value <= 0:
            raise GameLifecycleError("Allocated-attack Damage current_value must be positive.")


@dataclass(frozen=True, slots=True)
class AllocatedAttackDamageModifierBinding:
    modifier_id: str
    source_id: str
    handler: AllocatedAttackDamageModifierHandler
    gathering_dependency: AttackGatheringDependency = AttackGatheringDependency.UNKNOWN
    operation: RollModifierOperation = RollModifierOperation.ADD
    fixed_divisor: int | None = None

    def __post_init__(self) -> None:
        validate_gathering_dependency(self.gathering_dependency)
        if type(self.operation) is not RollModifierOperation or self.operation not in (
            RollModifierOperation.ADD,
            RollModifierOperation.DIVIDE,
        ):
            raise GameLifecycleError("Allocated Damage requires typed addition or division.")
        _validate_identifier("allocated-attack Damage modifier_id", self.modifier_id)
        _validate_identifier("allocated-attack Damage source_id", self.source_id)
        if self.fixed_divisor is not None and (
            self.operation is not RollModifierOperation.DIVIDE
            or type(self.fixed_divisor) is not int
            or self.fixed_divisor <= 1
        ):
            raise GameLifecycleError("A fixed Damage divisor requires a positive divisive binding.")
        if not callable(self.handler):
            raise GameLifecycleError("Allocated-attack Damage handler must be callable.")


@dataclass(frozen=True, slots=True)
class EnhancementAllocatedDamageModifier:
    """Bind a permanent Damage modifier to the assigned physical bearers."""

    enhancement_id: str
    source_id: str
    delta: int

    def __post_init__(self) -> None:
        _validate_identifier("allocated Damage enhancement_id", self.enhancement_id)
        _validate_identifier("allocated Damage source_id", self.source_id)
        if type(self.delta) is not int or self.delta == 0:
            raise GameLifecycleError(
                "Enhancement allocated Damage delta must be a nonzero integer."
            )

    def bindings_for_activation(
        self, activation: RuntimeContentActivation
    ) -> tuple[AllocatedAttackDamageModifierBinding, ...]:
        bearer_ids = frozenset(
            assignment.bearer_model_instance_id
            for assignment in activation.selected_enhancement_assignments
            if assignment.enhancement_id == self.enhancement_id
        )
        if not bearer_ids:
            return ()

        def apply(context: AllocatedAttackDamageModifierContext) -> int:
            return self.delta if context.allocated_model_instance_id in bearer_ids else 0

        return (
            AllocatedAttackDamageModifierBinding(
                modifier_id=f"{self.source_id}:allocated-damage",
                source_id=self.source_id,
                handler=apply,
                gathering_dependency=AttackGatheringDependency.TARGET_ONLY,
            ),
        )


def _battle_phase_from_token(token: object) -> BattlePhase:
    if type(token) is BattlePhase:
        return token
    if type(token) is not str:
        raise GameLifecycleError("Allocated-attack Damage phase must be a BattlePhase.")
    try:
        return BattlePhase(token)
    except ValueError as exc:
        raise GameLifecycleError(
            f"Unsupported allocated-attack Damage BattlePhase: {token}."
        ) from exc


_validate_identifier = IdentifierValidator(GameLifecycleError)
