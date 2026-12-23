from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, NotRequired, Self, TypedDict, cast

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.decision_request import DecisionOption
from warhammer40k_core.engine.effects import PersistingEffect, PersistingEffectPayload
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.lifecycle_hooks import LifecycleHookEvent, validate_hook_bindings
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.unit_grant_preparation import UnitGrantPreparation
from warhammer40k_core.rules.ability_damage_source import AbilityDamageSource

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.unit_grant_preparation import LeadershipPermissionProvider


class FightUnitSelectedTimedEffectPayload(TypedDict):
    effect_payload: JsonValue
    expiration: str


class FightUnitSelectedGrantPayload(TypedDict):
    preparation: NotRequired[dict[str, JsonValue]]
    hook_id: str
    source_id: str
    label: str
    replay_payload: JsonValue
    decision_effect_payload: JsonValue
    timed_effects: list[FightUnitSelectedTimedEffectPayload]
    immediate_effect_payload: JsonValue
    decline_allowed: NotRequired[bool]


class FightUnitSelectedPersistingEffectPayload(TypedDict):
    hook_id: str
    source_id: str
    unit_instance_id: str
    event_type: str
    persisting_effect: PersistingEffectPayload
    replay_payload: JsonValue


SUBMIT_FIGHT_MODEL_SACRIFICE_DECISION_TYPE = "submit_fight_model_sacrifice"
FIGHT_MODEL_SACRIFICE_PROPOSAL_KIND = "fight_model_sacrifice"
SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE = "select_fight_unit_grant"
DECLINE_FIGHT_UNIT_GRANT_OPTION_ID = "decline_fight_unit_grant"


type FightUnitSelectedGrantHandler = Callable[
    ["FightUnitSelectedContext"],
    "FightUnitSelectedGrant | None",
]
type FightUnitSelectedHandler = Callable[
    ["FightUnitSelectedContext"],
    tuple["FightUnitSelectedEffectGrant", ...],
]


@dataclass(frozen=True, slots=True)
class FightUnitSelectedContext:
    state: GameState
    player_id: str
    battle_round: int
    unit_instance_id: str
    fight_type: str
    ordering_band: str
    request_id: str
    result_id: str
    source_phase: BattlePhase = BattlePhase.FIGHT

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("FightUnitSelectedContext state must be a GameState.")
        try:
            source_phase = BattlePhase(self.source_phase)
        except ValueError as exc:
            raise GameLifecycleError("FightUnitSelectedContext source_phase is invalid.") from exc
        object.__setattr__(self, "source_phase", source_phase)
        if self.state.current_battle_phase is not source_phase:
            if source_phase is BattlePhase.FIGHT:
                raise GameLifecycleError("FightUnitSelectedContext requires the Fight phase.")
            raise GameLifecycleError(
                "FightUnitSelectedContext source phase must match the active phase."
            )
        if source_phase is not BattlePhase.FIGHT:
            fight_state = self.state.fight_phase_state
            forced_context = None if fight_state is None else fight_state.forced_activation_context
            if forced_context is None or forced_context.source_phase is not source_phase:
                raise GameLifecycleError(
                    "FightUnitSelectedContext outside the Fight phase requires a matching "
                    "forced activation context."
                )
        object.__setattr__(self, "player_id", _validate_identifier("player_id", self.player_id))
        object.__setattr__(
            self,
            "battle_round",
            _validate_positive_int("battle_round", self.battle_round),
        )
        object.__setattr__(
            self,
            "unit_instance_id",
            _validate_identifier("unit_instance_id", self.unit_instance_id),
        )
        object.__setattr__(
            self,
            "fight_type",
            _validate_identifier("fight_type", self.fight_type),
        )
        object.__setattr__(
            self,
            "ordering_band",
            _validate_identifier("ordering_band", self.ordering_band),
        )
        object.__setattr__(
            self,
            "request_id",
            _validate_identifier("request_id", self.request_id),
        )
        object.__setattr__(
            self,
            "result_id",
            _validate_identifier("result_id", self.result_id),
        )


@dataclass(frozen=True, slots=True)
class FightUnitSelectedTimedEffect:
    effect_payload: JsonValue
    expiration: str

    def __post_init__(self) -> None:
        effect_payload = validate_json_value(self.effect_payload)
        if effect_payload is None:
            raise GameLifecycleError("Fight-unit-selected timed effect requires a payload.")
        object.__setattr__(self, "effect_payload", effect_payload)
        object.__setattr__(
            self,
            "expiration",
            _validate_expiration("expiration", self.expiration),
        )

    def to_payload(self) -> FightUnitSelectedTimedEffectPayload:
        return {
            "effect_payload": self.effect_payload,
            "expiration": self.expiration,
        }

    @classmethod
    def from_payload(cls, payload: FightUnitSelectedTimedEffectPayload) -> Self:
        return cls(
            effect_payload=payload["effect_payload"],
            expiration=payload["expiration"],
        )


@dataclass(frozen=True, slots=True)
class FightUnitSelectedGrant:
    hook_id: str
    source_id: str
    label: str
    replay_payload: JsonValue = None
    decision_effect_payload: JsonValue = None
    timed_effects: tuple[FightUnitSelectedTimedEffect, ...] = ()
    immediate_effect_payload: JsonValue = None
    decline_allowed: bool = True

    preparation: UnitGrantPreparation | None = None
    leadership_permissions: LeadershipPermissionProvider | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        object.__setattr__(self, "label", _validate_identifier("label", self.label))
        object.__setattr__(self, "replay_payload", validate_json_value(self.replay_payload))
        object.__setattr__(
            self,
            "decision_effect_payload",
            validate_json_value(self.decision_effect_payload),
        )
        object.__setattr__(self, "timed_effects", _validate_timed_effects(self.timed_effects))
        object.__setattr__(
            self,
            "immediate_effect_payload",
            validate_json_value(self.immediate_effect_payload),
        )
        if (
            self.decision_effect_payload is None
            and not self.timed_effects
            and self.immediate_effect_payload is None
        ):
            raise GameLifecycleError("Fight-unit-selected grant requires at least one effect.")
        if type(self.decline_allowed) is not bool:
            raise GameLifecycleError("Fight-unit-selected decline_allowed must be bool.")

    def to_payload(self) -> FightUnitSelectedGrantPayload:
        payload: FightUnitSelectedGrantPayload = {
            "hook_id": self.hook_id,
            "source_id": self.source_id,
            "label": self.label,
            "replay_payload": self.replay_payload,
            "decision_effect_payload": self.decision_effect_payload,
            "timed_effects": [effect.to_payload() for effect in self.timed_effects],
            "immediate_effect_payload": self.immediate_effect_payload,
        }
        if not self.decline_allowed:
            payload["decline_allowed"] = False
        if self.preparation is not None:
            payload["preparation"] = self.preparation.to_payload()
        return payload

    @classmethod
    def from_payload(cls, payload: FightUnitSelectedGrantPayload) -> Self:
        return cls(
            preparation=(
                UnitGrantPreparation.from_payload(payload["preparation"])
                if "preparation" in payload
                else None
            ),
            hook_id=payload["hook_id"],
            source_id=payload["source_id"],
            label=payload["label"],
            replay_payload=payload["replay_payload"],
            decision_effect_payload=payload["decision_effect_payload"],
            timed_effects=tuple(
                FightUnitSelectedTimedEffect.from_payload(effect)
                for effect in payload["timed_effects"]
            ),
            immediate_effect_payload=payload["immediate_effect_payload"],
            decline_allowed=payload.get("decline_allowed", True),
        )


def fight_unit_selected_grant_options(
    *,
    unit_instance_id: str,
    activation_request_id: str,
    activation_result_id: str,
    grants: tuple[FightUnitSelectedGrant, ...],
    committed: bool = False,
) -> tuple[DecisionOption, ...]:
    unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    request_id = _validate_identifier("activation_request_id", activation_request_id)
    result_id = _validate_identifier("activation_result_id", activation_result_id)
    prepared = tuple(grant for grant in grants if committed and grant.preparation is not None)
    mandatory_grants = tuple(grant for grant in grants if not grant.decline_allowed)
    optional_grants = tuple(
        grant for grant in grants if grant.decline_allowed and grant not in prepared
    )
    if prepared and mandatory_grants:
        return tuple(
            _grant_decision_option(
                option_id=f"{grant.hook_id}:with:{mandatory.hook_id}",
                label=f"{grant.label} and {mandatory.label}",
                unit_instance_id=unit_id,
                activation_request_id=request_id,
                activation_result_id=result_id,
                grants=(grant, mandatory),
            )
            for grant in prepared
            for mandatory in mandatory_grants
        )
    mandatory_grants = prepared or mandatory_grants
    options: list[DecisionOption] = []
    if not mandatory_grants:
        options.append(
            DecisionOption(
                option_id=DECLINE_FIGHT_UNIT_GRANT_OPTION_ID,
                label="Decline fight unit grant",
                payload=_grant_option_payload(
                    unit_instance_id=unit_id,
                    activation_request_id=request_id,
                    activation_result_id=result_id,
                    grants=(),
                ),
            )
        )
    for grant in mandatory_grants or optional_grants:
        options.append(
            _grant_decision_option(
                option_id=grant.hook_id,
                label=grant.label,
                unit_instance_id=unit_id,
                activation_request_id=request_id,
                activation_result_id=result_id,
                grants=(grant,),
            )
        )
        if mandatory_grants:
            options.extend(
                _grant_decision_option(
                    option_id=f"{grant.hook_id}:with:{optional.hook_id}",
                    label=f"{grant.label} and {optional.label}",
                    unit_instance_id=unit_id,
                    activation_request_id=request_id,
                    activation_result_id=result_id,
                    grants=(grant, optional),
                )
                for optional in optional_grants
            )
    return tuple(options)


def _grant_decision_option(
    *,
    option_id: str,
    label: str,
    unit_instance_id: str,
    activation_request_id: str,
    activation_result_id: str,
    grants: tuple[FightUnitSelectedGrant, ...],
) -> DecisionOption:
    return DecisionOption(
        option_id=option_id,
        label=label,
        payload=_grant_option_payload(
            unit_instance_id=unit_instance_id,
            activation_request_id=activation_request_id,
            activation_result_id=activation_result_id,
            grants=grants,
        ),
    )


def _grant_option_payload(
    *,
    unit_instance_id: str,
    activation_request_id: str,
    activation_result_id: str,
    grants: tuple[FightUnitSelectedGrant, ...],
) -> JsonValue:
    return validate_json_value(
        {
            "submission_kind": SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE,
            "unit_instance_id": unit_instance_id,
            "activation_request_id": activation_request_id,
            "activation_result_id": activation_result_id,
            "selected_fight_unit_grants": [grant.to_payload() for grant in grants],
        }
    )


@dataclass(frozen=True, slots=True)
class FightUnitSelectedEffectGrant:
    hook_id: str
    source_id: str
    unit_instance_id: str
    persisting_effect: PersistingEffect
    event_type: str = "fight_unit_selected_effect_granted"
    replay_payload: JsonValue = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        object.__setattr__(
            self,
            "unit_instance_id",
            _validate_identifier("unit_instance_id", self.unit_instance_id),
        )
        if type(self.persisting_effect) is not PersistingEffect:
            raise GameLifecycleError(
                "FightUnitSelectedEffectGrant persisting_effect must be a PersistingEffect."
            )
        if self.persisting_effect.source_rule_id != self.source_id:
            raise GameLifecycleError(
                "FightUnitSelectedEffectGrant source_id must match persisting_effect."
            )
        object.__setattr__(
            self,
            "event_type",
            _validate_identifier("event_type", self.event_type),
        )
        object.__setattr__(self, "replay_payload", validate_json_value(self.replay_payload))

    def to_payload(self) -> FightUnitSelectedPersistingEffectPayload:
        return {
            "hook_id": self.hook_id,
            "source_id": self.source_id,
            "unit_instance_id": self.unit_instance_id,
            "event_type": self.event_type,
            "persisting_effect": self.persisting_effect.to_payload(),
            "replay_payload": self.replay_payload,
        }


@dataclass(frozen=True, slots=True)
class FightUnitSelectedHookBinding:
    hook_id: str
    source_id: str
    handler: FightUnitSelectedHandler

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        if not callable(self.handler):
            raise GameLifecycleError("FightUnitSelectedHookBinding handler must be callable.")


@dataclass(frozen=True, slots=True)
class FightModelSacrifice:
    """A selected unit may commit models of one materialized role against one engaged enemy."""

    datasheet_id: str
    sheet_source_id: str
    descriptor: DatasheetAbilityDescriptor
    source: AbilityDamageSource
    profile_id: str
    materialization_id: str
    threshold: int

    def __post_init__(self) -> None:
        for key, value in (
            ("datasheet_id", self.datasheet_id),
            ("sheet_source_id", self.sheet_source_id),
            ("profile_id", self.profile_id),
            ("materialization_id", self.materialization_id),
        ):
            _validate_identifier(key, value)
        if self.source.source_rule_id != self.descriptor.source_id:
            raise GameLifecycleError("Fight model sacrifice source drift.")
        if type(self.threshold) is not int or not 1 <= self.threshold <= 6:
            raise GameLifecycleError("Fight model sacrifice requires a D6 threshold.")


@dataclass(frozen=True, slots=True)
class FightUnitSelectedGrantBinding:
    hook_id: str
    source_id: str
    handler: FightUnitSelectedGrantHandler | FightModelSacrifice

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        if (
            isinstance(self.handler, FightModelSacrifice)
            and self.handler.source.source_rule_id != self.source_id
        ):
            raise GameLifecycleError("Fight model sacrifice binding drift.")
        if not isinstance(self.handler, FightModelSacrifice) and not callable(self.handler):
            raise GameLifecycleError("Invalid fight-unit-selected grant handler.")


@dataclass(frozen=True, slots=True)
class FightUnitSelectedHookRegistry:
    bindings: tuple[FightUnitSelectedHookBinding, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "bindings", _validate_hook_bindings(self.bindings))

    @classmethod
    def empty(cls) -> Self:
        return cls(bindings=())

    @classmethod
    def from_bindings(cls, bindings: tuple[FightUnitSelectedHookBinding, ...]) -> Self:
        return cls(bindings=bindings)

    def all_bindings(self) -> tuple[FightUnitSelectedHookBinding, ...]:
        return self.bindings

    def grants_for(
        self,
        context: FightUnitSelectedContext,
    ) -> tuple[FightUnitSelectedEffectGrant, ...]:
        if type(context) is not FightUnitSelectedContext:
            raise GameLifecycleError("Fight-unit-selected hooks require a context.")
        grants: list[FightUnitSelectedEffectGrant] = []
        for binding in self.bindings:
            handler_grants = binding.handler(context)
            if type(handler_grants) is not tuple:
                raise GameLifecycleError("Fight-unit-selected handlers must return a tuple.")
            for grant in handler_grants:
                if type(grant) is not FightUnitSelectedEffectGrant:
                    raise GameLifecycleError(
                        "Fight-unit-selected handlers must return "
                        "FightUnitSelectedEffectGrant values."
                    )
                if grant.hook_id != binding.hook_id:
                    raise GameLifecycleError("Fight-unit-selected handler returned hook_id drift.")
                if grant.source_id != binding.source_id:
                    raise GameLifecycleError(
                        "Fight-unit-selected handler returned source_id drift."
                    )
                grants.append(grant)
        return tuple(
            sorted(
                grants,
                key=lambda grant: (
                    grant.hook_id,
                    grant.unit_instance_id,
                    grant.persisting_effect.effect_id,
                ),
            )
        )


@dataclass(frozen=True, slots=True)
class FightUnitSelectedGrantRegistry:
    bindings: tuple[FightUnitSelectedGrantBinding, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "bindings", _validate_grant_bindings(self.bindings))

    @classmethod
    def empty(cls) -> Self:
        return cls(bindings=())

    @classmethod
    def from_bindings(cls, bindings: tuple[FightUnitSelectedGrantBinding, ...]) -> Self:
        return cls(bindings=bindings)

    def all_bindings(self) -> tuple[FightUnitSelectedGrantBinding, ...]:
        return self.bindings

    def sacrifices(self) -> tuple[FightModelSacrifice, ...]:
        return tuple(b.handler for b in self.bindings if isinstance(b.handler, FightModelSacrifice))

    def grants_for(
        self,
        context: FightUnitSelectedContext,
    ) -> tuple[FightUnitSelectedGrant, ...]:
        if type(context) is not FightUnitSelectedContext:
            raise GameLifecycleError("Fight-unit-selected grant hooks require a context.")
        grants: list[FightUnitSelectedGrant] = []
        for binding in self.bindings:
            if isinstance(binding.handler, FightModelSacrifice):
                # Parameterized subsets use the same selection boundary, outside finite grants.
                continue
            grant = binding.handler(context)
            if grant is None:
                continue
            if type(grant) is not FightUnitSelectedGrant:
                raise GameLifecycleError(
                    "Fight-unit-selected grant handlers must return grants or None."
                )
            if grant.hook_id != binding.hook_id:
                raise GameLifecycleError(
                    "Fight-unit-selected grant handler returned hook_id drift."
                )
            if grant.source_id != binding.source_id:
                raise GameLifecycleError(
                    "Fight-unit-selected grant handler returned source_id drift."
                )
            grants.append(grant)
        return tuple(sorted(grants, key=lambda grant: grant.hook_id))


def _validate_hook_bindings(
    value: object,
) -> tuple[FightUnitSelectedHookBinding, ...]:
    return validate_hook_bindings(
        value,
        lifecycle_event=LifecycleHookEvent.FIGHT_UNIT_SELECTED,
        binding_type=FightUnitSelectedHookBinding,
        registry_name="FightUnitSelectedHookRegistry",
        invalid_binding_message=(
            "FightUnitSelectedHookRegistry bindings must contain "
            "FightUnitSelectedHookBinding values."
        ),
    )


def _validate_grant_bindings(
    value: object,
) -> tuple[FightUnitSelectedGrantBinding, ...]:
    return validate_hook_bindings(
        value,
        lifecycle_event=LifecycleHookEvent.FIGHT_UNIT_SELECTED_GRANT,
        binding_type=FightUnitSelectedGrantBinding,
        registry_name="FightUnitSelectedGrantRegistry",
        invalid_binding_message=(
            "FightUnitSelectedGrantRegistry bindings must contain "
            "FightUnitSelectedGrantBinding values."
        ),
    )


def _validate_expiration(field_name: str, value: object) -> str:
    expiration = _validate_identifier(field_name, value)
    if expiration not in {"end_phase", "end_turn"}:
        raise GameLifecycleError(
            f"Fight-unit-selected hook {field_name} must be end_phase or end_turn."
        )
    return expiration


def _validate_timed_effects(value: object) -> tuple[FightUnitSelectedTimedEffect, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError("Fight-unit-selected grant timed_effects must be a tuple.")
    effects: list[FightUnitSelectedTimedEffect] = []
    for effect in cast(tuple[object, ...], value):
        if type(effect) is not FightUnitSelectedTimedEffect:
            raise GameLifecycleError(
                "Fight-unit-selected grant timed_effects must contain "
                "FightUnitSelectedTimedEffect values."
            )
        effects.append(effect)
    return tuple(effects)


_validate_identifier = IdentifierValidator(GameLifecycleError)


def _validate_positive_int(field_name: str, value: object) -> int:
    if type(value) is not int:
        raise GameLifecycleError(f"Fight-unit-selected hook {field_name} must be an int.")
    if value < 1:
        raise GameLifecycleError(f"Fight-unit-selected hook {field_name} must be positive.")
    return value
