from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, cast

from warhammer40k_core.core.modifiers import ModifierTerm
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.advance_eligibility_hooks import (
    AdvanceEligibilityContext,
    AdvanceEligibilityGrant,
)
from warhammer40k_core.engine.attack_gathering_dependencies import (
    AttackGatheringDependency,
    validate_gathering_dependency,
)
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    AttackSequenceCompletedCandidateHandler,
    AttackSequenceCompletedHandler,
)
from warhammer40k_core.engine.battle_formation_hooks import (
    BattleFormationRequestContext,
    BattleFormationResultContext,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.effects import PersistingEffect
from warhammer40k_core.engine.enhancement_effects import EnhancementEffectContext
from warhammer40k_core.engine.fight_phase_start_hooks import (
    FightPhaseStartRequestContext,
    FightPhaseStartResultContext,
)
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FightUnitSelectedContext,
    FightUnitSelectedGrant,
)
from warhammer40k_core.engine.generic_rule_advance_move_abilities import (
    GenericRuleAdvanceMoveAbility,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationHandler,
)
from warhammer40k_core.engine.movement_end_surge_hooks import (
    MovementEndSurgeContext,
    MovementEndSurgeGrant,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.reserve_arrival_hooks import (
    ReserveArrivalDistanceContext,
    ReserveArrivalDistanceGrant,
)
from warhammer40k_core.engine.runtime_modifiers import (
    ObjectiveControlModifierContext,
    SaveOptionModifierContext,
    WeaponProfileModifierHandler,
)
from warhammer40k_core.engine.saves import SaveOption
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    ShootingUnitSelectedContext,
    ShootingUnitSelectedGrant,
)
from warhammer40k_core.engine.sticky_objective_control import (
    PhaseEndObjectiveControlContext,
    StickyObjectiveControlState,
)
from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
    StratagemCostChoiceRequestContext,
    StratagemCostChoiceResultContext,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierContext
from warhammer40k_core.engine.target_restriction_hooks import (
    ShootingTargetRestrictionContext,
    TargetRestriction,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndRequestContext, TurnEndResultContext
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedContext
from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_execution_2026_27,
)

_Phase17FExecutionRecord = faction_execution_2026_27.Phase17FExecutionRecord


class GenericRuleAbilityHookFamily(StrEnum):
    ADVANCE_MOVE = "advance_move"
    ADVANCE_ELIGIBILITY = "advance_eligibility"
    SHOOTING_TARGET_RESTRICTION = "shooting_target_restriction"
    SHOOTING_UNIT_SELECTED_GRANT = "shooting_unit_selected_grant"
    FIGHT_UNIT_SELECTED_GRANT = "fight_unit_selected_grant"
    ATTACK_SEQUENCE_COMPLETED = "attack_sequence_completed"
    MORTAL_WOUND_FEEL_NO_PAIN_CONTINUATION = "mortal_wound_feel_no_pain_continuation"
    WEAPON_PROFILE_MODIFIER = "weapon_profile_modifier"
    MOVEMENT_END_SURGE = "movement_end_surge"
    PHASE_END_OBJECTIVE_CONTROL = "phase_end_objective_control"
    BATTLE_FORMATION = "battle_formation"
    ENHANCEMENT_EFFECT = "enhancement_effect"
    OBJECTIVE_CONTROL_MODIFIER = "objective_control_modifier"
    STRATAGEM_COST_CHOICE = "stratagem_cost_choice"
    STRATAGEM_COST_MODIFIER = "stratagem_cost_modifier"
    SAVE_OPTION_MODIFIER = "save_option_modifier"
    UNIT_DESTROYED = "unit_destroyed"
    TURN_END = "turn_end"
    FIGHT_PHASE_START = "fight_phase_start"
    RESERVE_ARRIVAL_DISTANCE = "reserve_arrival_distance"


@dataclass(frozen=True, slots=True)
class GenericRuleAbilitySource:
    record: _Phase17FExecutionRecord
    rule_ir: RuleIR

    def __post_init__(self) -> None:
        if type(self.record) is not _Phase17FExecutionRecord:
            raise GameLifecycleError("Generic RuleIR ability source requires execution record.")
        if type(self.rule_ir) is not RuleIR:
            raise GameLifecycleError("Generic RuleIR ability source requires RuleIR.")
        _validate_record_rule_ir_hash(record=self.record, rule_ir=self.rule_ir)


type GenericRuleHookIdBuilder = Callable[[GenericRuleAbilitySource], str]
type GenericRuleModifierIdBuilder = Callable[[GenericRuleAbilitySource], str]
type AdvanceTargetUnitIdBuilder = Callable[[AdvanceEligibilityContext], str]
type AdvanceContextPredicate = Callable[
    [AdvanceEligibilityContext, GenericRuleAbilitySource, tuple[PersistingEffect, ...]],
    bool,
]
type AdvanceGrantBuilder = Callable[
    [AdvanceEligibilityContext, GenericRuleAbilitySource, tuple[PersistingEffect, ...]],
    AdvanceEligibilityGrant,
]
type ShootingTargetRestrictionTargetUnitIdBuilder = Callable[
    [ShootingTargetRestrictionContext], str
]
type ShootingTargetRestrictionContextPredicate = Callable[
    [ShootingTargetRestrictionContext, GenericRuleAbilitySource, tuple[PersistingEffect, ...]],
    bool,
]
type ShootingTargetRestrictionBuilder = Callable[
    [ShootingTargetRestrictionContext, GenericRuleAbilitySource, tuple[PersistingEffect, ...]],
    TargetRestriction,
]
type ShootingUnitSelectedTargetUnitIdBuilder = Callable[[ShootingUnitSelectedContext], str]
type ShootingUnitSelectedContextPredicate = Callable[
    [ShootingUnitSelectedContext, GenericRuleAbilitySource, tuple[PersistingEffect, ...]],
    bool,
]
type ShootingUnitSelectedGrantBuilder = Callable[
    [ShootingUnitSelectedContext, GenericRuleAbilitySource, tuple[PersistingEffect, ...]],
    ShootingUnitSelectedGrant,
]
type FightUnitSelectedTargetUnitIdBuilder = Callable[[FightUnitSelectedContext], str]
type FightUnitSelectedContextPredicate = Callable[
    [FightUnitSelectedContext, GenericRuleAbilitySource, tuple[PersistingEffect, ...]],
    bool,
]
type FightUnitSelectedGrantBuilder = Callable[
    [FightUnitSelectedContext, GenericRuleAbilitySource, tuple[PersistingEffect, ...]],
    FightUnitSelectedGrant,
]
type MovementEndSurgeContextPredicate = Callable[
    [MovementEndSurgeContext, GenericRuleAbilitySource],
    bool,
]
type MovementEndSurgeGrantBuilder = Callable[
    [MovementEndSurgeContext, GenericRuleAbilitySource],
    tuple[MovementEndSurgeGrant, ...],
]
type PhaseEndObjectiveControlContextPredicate = Callable[
    [PhaseEndObjectiveControlContext, GenericRuleAbilitySource],
    bool,
]
type PhaseEndObjectiveControlStateBuilder = Callable[
    [PhaseEndObjectiveControlContext, GenericRuleAbilitySource],
    tuple[StickyObjectiveControlState, ...],
]
type BattleFormationRequestBuilder = Callable[
    [BattleFormationRequestContext, GenericRuleAbilitySource],
    DecisionRequest | None,
]
type BattleFormationResultBuilder = Callable[
    [BattleFormationResultContext, GenericRuleAbilitySource],
    bool,
]
type EnhancementEffectContextPredicate = Callable[
    [EnhancementEffectContext, GenericRuleAbilitySource],
    bool,
]
type EnhancementEffectBuilder = Callable[
    [EnhancementEffectContext, GenericRuleAbilitySource],
    tuple[object, ...],
]
type ObjectiveControlModifierContextPredicate = Callable[
    [ObjectiveControlModifierContext, GenericRuleAbilitySource],
    bool,
]
type ObjectiveControlModifierBuilder = Callable[
    [ObjectiveControlModifierContext, GenericRuleAbilitySource],
    tuple[ModifierTerm, ...],
]
type StratagemCostChoiceRequestBuilder = Callable[
    [StratagemCostChoiceRequestContext, GenericRuleAbilitySource],
    DecisionRequest | None,
]
type StratagemCostChoiceResultBuilder = Callable[
    [StratagemCostChoiceResultContext, GenericRuleAbilitySource],
    bool,
]
type StratagemCostModifierContextPredicate = Callable[
    [StratagemCostModifierContext, GenericRuleAbilitySource],
    bool,
]
type StratagemCostModifierBuilder = Callable[
    [StratagemCostModifierContext, GenericRuleAbilitySource],
    ModifierTerm | None,
]
type SaveOptionModifierContextPredicate = Callable[
    [SaveOptionModifierContext, GenericRuleAbilitySource],
    bool,
]
type SaveOptionModifierBuilder = Callable[
    [SaveOptionModifierContext, GenericRuleAbilitySource],
    tuple[SaveOption, ...],
]
type UnitDestroyedBuilder = Callable[
    [UnitDestroyedContext, GenericRuleAbilitySource], object | None
]
type TurnEndCandidateBuilder = Callable[
    [TurnEndRequestContext, GenericRuleAbilitySource], tuple[TimingRuleCandidate, ...]
]
type TurnEndRequestBuilder = Callable[
    [TurnEndRequestContext, GenericRuleAbilitySource],
    DecisionRequest | None,
]
type TurnEndResultBuilder = Callable[[TurnEndResultContext, GenericRuleAbilitySource], bool]

type FightPhaseStartCandidateBuilder = Callable[
    [FightPhaseStartRequestContext, GenericRuleAbilitySource], tuple[TimingRuleCandidate, ...]
]
type FightPhaseStartRequestBuilder = Callable[
    [FightPhaseStartRequestContext, GenericRuleAbilitySource],
    DecisionRequest | None,
]
type FightPhaseStartResultBuilder = Callable[
    [FightPhaseStartResultContext, GenericRuleAbilitySource],
    bool | LifecycleStatus,
]
type ReserveArrivalDistanceContextPredicate = Callable[
    [ReserveArrivalDistanceContext, GenericRuleAbilitySource],
    bool,
]
type ReserveArrivalDistanceGrantBuilder = Callable[
    [ReserveArrivalDistanceContext, GenericRuleAbilitySource],
    tuple[ReserveArrivalDistanceGrant, ...],
]


@dataclass(frozen=True, slots=True)
class GenericRuleAdvanceEligibilityAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    target_unit_id_builder: AdvanceTargetUnitIdBuilder
    context_predicate: AdvanceContextPredicate
    grant_builder: AdvanceGrantBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.ADVANCE_ELIGIBILITY

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic advance eligibility ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable(
            "Generic advance eligibility ability target_unit_id_builder",
            self.target_unit_id_builder,
        )
        _validate_callable(
            "Generic advance eligibility ability context_predicate",
            self.context_predicate,
        )
        _validate_callable(
            "Generic advance eligibility ability grant_builder",
            self.grant_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))

    def target_unit_instance_id(self, context: AdvanceEligibilityContext) -> str:
        return _validate_identifier("unit_instance_id", self.target_unit_id_builder(context))


@dataclass(frozen=True, slots=True)
class GenericRuleShootingTargetRestrictionAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    target_unit_id_builder: ShootingTargetRestrictionTargetUnitIdBuilder
    context_predicate: ShootingTargetRestrictionContextPredicate
    restriction_builder: ShootingTargetRestrictionBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.SHOOTING_TARGET_RESTRICTION

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic shooting target restriction ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable(
            "Generic shooting target restriction ability target_unit_id_builder",
            self.target_unit_id_builder,
        )
        _validate_callable(
            "Generic shooting target restriction ability context_predicate",
            self.context_predicate,
        )
        _validate_callable(
            "Generic shooting target restriction ability restriction_builder",
            self.restriction_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))

    def target_unit_instance_id(self, context: ShootingTargetRestrictionContext) -> str:
        return _validate_identifier("unit_instance_id", self.target_unit_id_builder(context))


@dataclass(frozen=True, slots=True)
class GenericRuleShootingUnitSelectedGrantAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    target_unit_id_builder: ShootingUnitSelectedTargetUnitIdBuilder
    context_predicate: ShootingUnitSelectedContextPredicate
    grant_builder: ShootingUnitSelectedGrantBuilder
    include_formation_grants: bool = False

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.SHOOTING_UNIT_SELECTED_GRANT

    def __post_init__(self) -> None:
        _validate_selected_grant(self, "shooting", self._set_validated_identity)

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))

    def target_unit_instance_id(self, context: ShootingUnitSelectedContext) -> str:
        return _validate_identifier("unit_instance_id", self.target_unit_id_builder(context))


@dataclass(frozen=True, slots=True)
class GenericRuleFightUnitSelectedGrantAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    target_unit_id_builder: FightUnitSelectedTargetUnitIdBuilder
    context_predicate: FightUnitSelectedContextPredicate
    grant_builder: FightUnitSelectedGrantBuilder
    include_formation_grants: bool = False

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.FIGHT_UNIT_SELECTED_GRANT

    def __post_init__(self) -> None:
        _validate_selected_grant(self, "fight", self._set_validated_identity)

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))

    def target_unit_instance_id(self, context: FightUnitSelectedContext) -> str:
        return _validate_identifier("unit_instance_id", self.target_unit_id_builder(context))


@dataclass(frozen=True, slots=True)
class GenericRuleAttackSequenceCompletedAbility:
    ability_ids_value: tuple[str, ...]
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    handler: AttackSequenceCompletedHandler
    candidate_handler: AttackSequenceCompletedCandidateHandler
    requires_attacks: bool = True

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.ATTACK_SEQUENCE_COMPLETED

    def __post_init__(self) -> None:
        _validate_group_descriptor_fields(
            self.ability_ids_value,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic attack sequence completed ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable("Generic attack sequence completed handler", self.handler)
        _validate_callable("Generic attack completion candidate handler", self.candidate_handler)
        if type(self.requires_attacks) is not bool:
            raise GameLifecycleError(
                "Generic completion participation requirement must be boolean."
            )

    def _set_validated_identity(
        self,
        *,
        ability_ids: tuple[str, ...],
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_ids_value", ability_ids)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return self.ability_ids_value

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleMortalWoundFeelNoPainAbility:
    ability_ids_value: tuple[str, ...]
    coverage_descriptor_id: str
    source_rule_id: str
    source_kind: str
    hook_id_builder: GenericRuleHookIdBuilder
    handler: MortalWoundFeelNoPainContinuationHandler

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.MORTAL_WOUND_FEEL_NO_PAIN_CONTINUATION

    def __post_init__(self) -> None:
        _validate_group_descriptor_fields(
            self.ability_ids_value,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        object.__setattr__(
            self,
            "source_kind",
            _validate_identifier("source_kind", self.source_kind),
        )
        _validate_callable(
            "Generic mortal wound Feel No Pain ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable("Generic mortal wound Feel No Pain handler", self.handler)

    def _set_validated_identity(
        self,
        *,
        ability_ids: tuple[str, ...],
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_ids_value", ability_ids)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return self.ability_ids_value

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleWeaponProfileModifierAbility:
    ability_ids_value: tuple[str, ...]
    coverage_descriptor_id: str
    source_rule_id: str
    modifier_id_builder: GenericRuleModifierIdBuilder
    handler: WeaponProfileModifierHandler

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.WEAPON_PROFILE_MODIFIER

    def __post_init__(self) -> None:
        _validate_group_descriptor_fields(
            self.ability_ids_value,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic weapon profile modifier ability modifier_id_builder",
            self.modifier_id_builder,
        )
        _validate_callable("Generic weapon profile modifier handler", self.handler)

    def _set_validated_identity(
        self,
        *,
        ability_ids: tuple[str, ...],
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_ids_value", ability_ids)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return self.ability_ids_value

    def modifier_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("modifier_id", self.modifier_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleMovementEndSurgeAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    context_predicate: MovementEndSurgeContextPredicate
    grant_builder: MovementEndSurgeGrantBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.MOVEMENT_END_SURGE

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic movement-end surge ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable(
            "Generic movement-end surge ability context_predicate",
            self.context_predicate,
        )
        _validate_callable(
            "Generic movement-end surge ability grant_builder",
            self.grant_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRulePhaseEndObjectiveControlAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    context_predicate: PhaseEndObjectiveControlContextPredicate
    state_builder: PhaseEndObjectiveControlStateBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.PHASE_END_OBJECTIVE_CONTROL

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic phase-end objective-control ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable(
            "Generic phase-end objective-control ability context_predicate",
            self.context_predicate,
        )
        _validate_callable(
            "Generic phase-end objective-control ability state_builder",
            self.state_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleBattleFormationAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    request_builder: BattleFormationRequestBuilder
    result_builder: BattleFormationResultBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.BATTLE_FORMATION

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic battle-formation ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable(
            "Generic battle-formation ability request_builder",
            self.request_builder,
        )
        _validate_callable(
            "Generic battle-formation ability result_builder",
            self.result_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleEnhancementEffectAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    enhancement_id: str
    effect_id_builder: GenericRuleHookIdBuilder
    context_predicate: EnhancementEffectContextPredicate
    effect_builder: EnhancementEffectBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.ENHANCEMENT_EFFECT

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        object.__setattr__(
            self,
            "enhancement_id",
            _validate_identifier("enhancement_id", self.enhancement_id),
        )
        _validate_callable(
            "Generic enhancement effect ability effect_id_builder", self.effect_id_builder
        )
        _validate_callable(
            "Generic enhancement effect ability context_predicate", self.context_predicate
        )
        _validate_callable("Generic enhancement effect ability effect_builder", self.effect_builder)

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def effect_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("effect_id", self.effect_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleObjectiveControlModifierAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    modifier_id_builder: GenericRuleModifierIdBuilder
    context_predicate: ObjectiveControlModifierContextPredicate
    modifier_builder: ObjectiveControlModifierBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.OBJECTIVE_CONTROL_MODIFIER

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic objective-control modifier ability modifier_id_builder",
            self.modifier_id_builder,
        )
        _validate_callable(
            "Generic objective-control modifier ability context_predicate",
            self.context_predicate,
        )
        _validate_callable(
            "Generic objective-control modifier ability modifier_builder",
            self.modifier_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def modifier_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("modifier_id", self.modifier_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleStratagemCostChoiceAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    request_builder: StratagemCostChoiceRequestBuilder
    result_builder: StratagemCostChoiceResultBuilder
    optional_discount_modifier_id_builder: GenericRuleHookIdBuilder | None = None

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.STRATAGEM_COST_CHOICE

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        if self.optional_discount_modifier_id_builder is not None:
            _validate_callable(
                "Optional discount modifier ID builder", self.optional_discount_modifier_id_builder
            )
        _validate_callable(
            "Generic stratagem cost choice ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable(
            "Generic stratagem cost choice ability request_builder",
            self.request_builder,
        )
        _validate_callable(
            "Generic stratagem cost choice ability result_builder",
            self.result_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleStratagemCostModifierAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    modifier_id_builder: GenericRuleModifierIdBuilder
    context_predicate: StratagemCostModifierContextPredicate
    modifier_builder: StratagemCostModifierBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.STRATAGEM_COST_MODIFIER

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic stratagem cost modifier ability modifier_id_builder",
            self.modifier_id_builder,
        )
        _validate_callable(
            "Generic stratagem cost modifier ability context_predicate",
            self.context_predicate,
        )
        _validate_callable(
            "Generic stratagem cost modifier ability modifier_builder",
            self.modifier_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def modifier_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("modifier_id", self.modifier_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleSaveOptionModifierAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    modifier_id_builder: GenericRuleModifierIdBuilder
    context_predicate: SaveOptionModifierContextPredicate
    modifier_builder: SaveOptionModifierBuilder
    gathering_dependency: AttackGatheringDependency = AttackGatheringDependency.UNKNOWN

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.SAVE_OPTION_MODIFIER

    def __post_init__(self) -> None:
        validate_gathering_dependency(self.gathering_dependency)
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic save option modifier ability modifier_id_builder",
            self.modifier_id_builder,
        )
        _validate_callable(
            "Generic save option modifier ability context_predicate",
            self.context_predicate,
        )
        _validate_callable(
            "Generic save option modifier ability modifier_builder",
            self.modifier_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def modifier_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("modifier_id", self.modifier_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleUnitDestroyedAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    effect_builder: UnitDestroyedBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.UNIT_DESTROYED

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable("Generic unit-destroyed ability hook_id_builder", self.hook_id_builder)
        _validate_callable("Generic unit-destroyed ability effect_builder", self.effect_builder)

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleTurnEndAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    candidate_builder: TurnEndCandidateBuilder
    result_builder: TurnEndResultBuilder
    trigger_kind: TimingTriggerKind = TimingTriggerKind.END_TURN

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.TURN_END

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        if type(self.trigger_kind) is not TimingTriggerKind or self.trigger_kind not in (
            TimingTriggerKind.END_PHASE,
            TimingTriggerKind.END_TURN,
        ):
            raise GameLifecycleError("End rule requires a phase-end or turn-end trigger.")
        _validate_callable("Generic turn-end ability hook_id_builder", self.hook_id_builder)
        _validate_callable("Generic turn-end ability candidate_builder", self.candidate_builder)
        _validate_callable("Generic turn-end ability result_builder", self.result_builder)

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleFightPhaseStartAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    candidate_builder: FightPhaseStartCandidateBuilder
    result_builder: FightPhaseStartResultBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.FIGHT_PHASE_START

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic fight-phase-start ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable(
            "Generic fight-phase-start ability candidate_builder",
            self.candidate_builder,
        )
        _validate_callable(
            "Generic fight-phase-start ability result_builder",
            self.result_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleReserveArrivalDistanceAbility:
    ability_id: str
    coverage_descriptor_id: str
    source_rule_id: str
    hook_id_builder: GenericRuleHookIdBuilder
    context_predicate: ReserveArrivalDistanceContextPredicate
    grant_builder: ReserveArrivalDistanceGrantBuilder

    @property
    def hook_family(self) -> GenericRuleAbilityHookFamily:
        return GenericRuleAbilityHookFamily.RESERVE_ARRIVAL_DISTANCE

    def __post_init__(self) -> None:
        _validate_single_descriptor_fields(
            self.ability_id,
            coverage_descriptor_id=self.coverage_descriptor_id,
            source_rule_id=self.source_rule_id,
            set_validated_values=self._set_validated_identity,
        )
        _validate_callable(
            "Generic reserve-arrival distance ability hook_id_builder",
            self.hook_id_builder,
        )
        _validate_callable(
            "Generic reserve-arrival distance ability context_predicate",
            self.context_predicate,
        )
        _validate_callable(
            "Generic reserve-arrival distance ability grant_builder",
            self.grant_builder,
        )

    def _set_validated_identity(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None:
        object.__setattr__(self, "ability_id", ability_id)
        object.__setattr__(self, "coverage_descriptor_id", coverage_descriptor_id)
        object.__setattr__(self, "source_rule_id", source_rule_id)

    def ability_ids(self) -> tuple[str, ...]:
        return (self.ability_id,)

    def hook_id(self, source: GenericRuleAbilitySource) -> str:
        return _validate_identifier("hook_id", self.hook_id_builder(source))


@dataclass(frozen=True, slots=True)
class GenericRuleAbilityRegistry:
    advance_move_abilities: tuple[GenericRuleAdvanceMoveAbility, ...] = ()
    advance_eligibility_abilities: tuple[GenericRuleAdvanceEligibilityAbility, ...] = ()
    shooting_target_restriction_abilities: tuple[
        GenericRuleShootingTargetRestrictionAbility,
        ...,
    ] = ()
    shooting_unit_selected_grant_abilities: tuple[
        GenericRuleShootingUnitSelectedGrantAbility,
        ...,
    ] = ()
    fight_unit_selected_grant_abilities: tuple[
        GenericRuleFightUnitSelectedGrantAbility,
        ...,
    ] = ()
    attack_sequence_completed_abilities: tuple[
        GenericRuleAttackSequenceCompletedAbility,
        ...,
    ] = ()
    mortal_wound_feel_no_pain_abilities: tuple[
        GenericRuleMortalWoundFeelNoPainAbility,
        ...,
    ] = ()
    weapon_profile_modifier_abilities: tuple[
        GenericRuleWeaponProfileModifierAbility,
        ...,
    ] = ()
    movement_end_surge_abilities: tuple[
        GenericRuleMovementEndSurgeAbility,
        ...,
    ] = ()
    phase_end_objective_control_abilities: tuple[
        GenericRulePhaseEndObjectiveControlAbility,
        ...,
    ] = ()
    battle_formation_abilities: tuple[
        GenericRuleBattleFormationAbility,
        ...,
    ] = ()
    enhancement_effect_abilities: tuple[
        GenericRuleEnhancementEffectAbility,
        ...,
    ] = ()
    objective_control_modifier_abilities: tuple[
        GenericRuleObjectiveControlModifierAbility,
        ...,
    ] = ()
    stratagem_cost_choice_abilities: tuple[
        GenericRuleStratagemCostChoiceAbility,
        ...,
    ] = ()
    stratagem_cost_modifier_abilities: tuple[
        GenericRuleStratagemCostModifierAbility,
        ...,
    ] = ()
    save_option_modifier_abilities: tuple[
        GenericRuleSaveOptionModifierAbility,
        ...,
    ] = ()
    unit_destroyed_abilities: tuple[
        GenericRuleUnitDestroyedAbility,
        ...,
    ] = ()
    turn_end_abilities: tuple[
        GenericRuleTurnEndAbility,
        ...,
    ] = ()
    fight_phase_start_abilities: tuple[
        GenericRuleFightPhaseStartAbility,
        ...,
    ] = ()
    reserve_arrival_distance_abilities: tuple[
        GenericRuleReserveArrivalDistanceAbility,
        ...,
    ] = ()

    def __post_init__(self) -> None:
        _validate_registry_descriptor_fields(self)


class _SingleDescriptorIdentitySetter(Protocol):
    def __call__(
        self,
        *,
        ability_id: str,
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None: ...


class _GroupDescriptorIdentitySetter(Protocol):
    def __call__(
        self,
        *,
        ability_ids: tuple[str, ...],
        coverage_descriptor_id: str,
        source_rule_id: str,
    ) -> None: ...


type _AnyGenericRuleAbilityDescriptor = (
    GenericRuleAdvanceMoveAbility
    | GenericRuleAdvanceEligibilityAbility
    | GenericRuleShootingTargetRestrictionAbility
    | GenericRuleShootingUnitSelectedGrantAbility
    | GenericRuleFightUnitSelectedGrantAbility
    | GenericRuleAttackSequenceCompletedAbility
    | GenericRuleMortalWoundFeelNoPainAbility
    | GenericRuleWeaponProfileModifierAbility
    | GenericRuleMovementEndSurgeAbility
    | GenericRulePhaseEndObjectiveControlAbility
    | GenericRuleBattleFormationAbility
    | GenericRuleEnhancementEffectAbility
    | GenericRuleObjectiveControlModifierAbility
    | GenericRuleStratagemCostChoiceAbility
    | GenericRuleStratagemCostModifierAbility
    | GenericRuleSaveOptionModifierAbility
    | GenericRuleUnitDestroyedAbility
    | GenericRuleTurnEndAbility
    | GenericRuleFightPhaseStartAbility
    | GenericRuleReserveArrivalDistanceAbility
)


_REGISTRY_DESCRIPTOR_FIELDS: tuple[tuple[str, type[object]], ...] = (
    ("advance_move_abilities", GenericRuleAdvanceMoveAbility),
    ("advance_eligibility_abilities", GenericRuleAdvanceEligibilityAbility),
    ("shooting_target_restriction_abilities", GenericRuleShootingTargetRestrictionAbility),
    ("shooting_unit_selected_grant_abilities", GenericRuleShootingUnitSelectedGrantAbility),
    ("fight_unit_selected_grant_abilities", GenericRuleFightUnitSelectedGrantAbility),
    ("attack_sequence_completed_abilities", GenericRuleAttackSequenceCompletedAbility),
    ("mortal_wound_feel_no_pain_abilities", GenericRuleMortalWoundFeelNoPainAbility),
    ("weapon_profile_modifier_abilities", GenericRuleWeaponProfileModifierAbility),
    ("movement_end_surge_abilities", GenericRuleMovementEndSurgeAbility),
    ("phase_end_objective_control_abilities", GenericRulePhaseEndObjectiveControlAbility),
    ("battle_formation_abilities", GenericRuleBattleFormationAbility),
    ("enhancement_effect_abilities", GenericRuleEnhancementEffectAbility),
    ("objective_control_modifier_abilities", GenericRuleObjectiveControlModifierAbility),
    ("stratagem_cost_choice_abilities", GenericRuleStratagemCostChoiceAbility),
    ("stratagem_cost_modifier_abilities", GenericRuleStratagemCostModifierAbility),
    ("save_option_modifier_abilities", GenericRuleSaveOptionModifierAbility),
    ("unit_destroyed_abilities", GenericRuleUnitDestroyedAbility),
    ("turn_end_abilities", GenericRuleTurnEndAbility),
    ("fight_phase_start_abilities", GenericRuleFightPhaseStartAbility),
    ("reserve_arrival_distance_abilities", GenericRuleReserveArrivalDistanceAbility),
)


def _validate_registry_descriptor_fields(registry: GenericRuleAbilityRegistry) -> None:
    for field_name, descriptor_type in _REGISTRY_DESCRIPTOR_FIELDS:
        object.__setattr__(
            registry,
            field_name,
            _validate_descriptor_tuple(
                getattr(registry, field_name),
                descriptor_type=descriptor_type,
            ),
        )


def _validate_single_descriptor_fields(
    ability_id: object,
    *,
    coverage_descriptor_id: object,
    source_rule_id: object,
    set_validated_values: _SingleDescriptorIdentitySetter,
) -> None:
    set_validated_values(
        ability_id=_validate_identifier("ability_id", ability_id),
        coverage_descriptor_id=_validate_identifier(
            "coverage_descriptor_id",
            coverage_descriptor_id,
        ),
        source_rule_id=_validate_identifier("source_rule_id", source_rule_id),
    )


def _validate_group_descriptor_fields(
    ability_ids: object,
    *,
    coverage_descriptor_id: object,
    source_rule_id: object,
    set_validated_values: _GroupDescriptorIdentitySetter,
) -> None:
    set_validated_values(
        ability_ids=_validate_ability_ids("ability_ids", ability_ids),
        coverage_descriptor_id=_validate_identifier(
            "coverage_descriptor_id",
            coverage_descriptor_id,
        ),
        source_rule_id=_validate_identifier("source_rule_id", source_rule_id),
    )


def _validate_selected_grant(
    grant: GenericRuleShootingUnitSelectedGrantAbility | GenericRuleFightUnitSelectedGrantAbility,
    phase: str,
    setter: _SingleDescriptorIdentitySetter,
) -> None:
    if type(grant.include_formation_grants) is not bool:
        raise GameLifecycleError("Formation grant opt-in must be a bool.")
    _validate_single_descriptor_fields(
        grant.ability_id,
        coverage_descriptor_id=grant.coverage_descriptor_id,
        source_rule_id=grant.source_rule_id,
        set_validated_values=setter,
    )
    label = f"Generic {phase} selected-unit grant ability"
    _validate_callable(f"{label} hook_id_builder", grant.hook_id_builder)
    _validate_callable(f"{label} target_unit_id_builder", grant.target_unit_id_builder)
    _validate_callable(f"{label} context_predicate", grant.context_predicate)
    _validate_callable(f"{label} grant_builder", grant.grant_builder)


def _validate_callable(field_name: str, value: object) -> None:
    if not callable(value):
        raise GameLifecycleError(f"{field_name} is not callable.")


def _validate_descriptor_tuple[T](
    value: object,
    *,
    descriptor_type: type[T],
) -> tuple[T, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError("Generic RuleIR ability registry descriptors must be a tuple.")
    raw_descriptors = cast(tuple[object, ...], value)
    descriptors: list[T] = []
    seen: set[tuple[str, str, tuple[str, ...], str]] = set()
    for descriptor in raw_descriptors:
        if type(descriptor) is not descriptor_type:
            raise GameLifecycleError(
                "Generic RuleIR ability registry contains an invalid descriptor."
            )
        typed_descriptor = descriptor
        key = _descriptor_key(cast(_AnyGenericRuleAbilityDescriptor, typed_descriptor))
        if key in seen:
            raise GameLifecycleError("Generic RuleIR ability registry descriptors must be unique.")
        seen.add(key)
        descriptors.append(typed_descriptor)
    return tuple(descriptors)


def _descriptor_key(
    descriptor: _AnyGenericRuleAbilityDescriptor,
) -> tuple[str, str, tuple[str, ...], str]:
    return (
        descriptor.coverage_descriptor_id,
        descriptor.source_rule_id,
        descriptor.ability_ids(),
        descriptor.hook_family.value,
    )


def _validate_ability_ids(field_name: str, values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise GameLifecycleError(f"{field_name} must be a tuple.")
    raw_values = cast(tuple[object, ...], values)
    if not raw_values:
        raise GameLifecycleError(f"{field_name} must not be empty.")
    validated: list[str] = []
    seen: set[str] = set()
    for value in raw_values:
        resolved = _validate_identifier(f"{field_name} value", value)
        if resolved in seen:
            raise GameLifecycleError(f"{field_name} values must be unique.")
        seen.add(resolved)
        validated.append(resolved)
    return tuple(validated)


def _validate_record_rule_ir_hash(*, record: _Phase17FExecutionRecord, rule_ir: RuleIR) -> None:
    if record.rule_ir_hash is None:
        raise GameLifecycleError("Generic RuleIR ability execution record requires rule_ir_hash.")
    if rule_ir.ir_hash() != record.rule_ir_hash:
        raise GameLifecycleError("Generic RuleIR ability execution record has stale RuleIR hash.")


_validate_identifier = IdentifierValidator(GameLifecycleError)
