from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, NotRequired, Self, TypedDict

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.effects import PersistingEffect, PersistingEffectPayload
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.lifecycle_hooks import LifecycleHookEvent, validate_hook_bindings
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.unit_grant_preparation import UnitGrantPreparation

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.unit_grant_preparation import LeadershipPermissionProvider


class ShootingUnitSelectedEffectGrantPayload(TypedDict):
    hook_id: str
    source_id: str
    unit_instance_id: str
    event_type: str
    persisting_effect: PersistingEffectPayload
    replay_payload: JsonValue


class ShootingUnitSelectedGrantPayload(TypedDict):
    preparation: NotRequired[dict[str, JsonValue]]
    hook_id: str
    source_id: str
    label: str
    replay_payload: JsonValue
    decision_effect_payload: JsonValue
    unit_effect_payload: JsonValue
    unit_effect_expiration: str | None


SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE = "select_shooting_unit_grant"
DECLINE_SHOOTING_UNIT_GRANT_OPTION_ID = "decline_shooting_unit_grant"


type ShootingUnitSelectedHandler = Callable[
    ["ShootingUnitSelectedContext"],
    tuple["ShootingUnitSelectedEffectGrant", ...],
]
type ShootingUnitSelectedGrantHandler = Callable[
    ["ShootingUnitSelectedContext"],
    "ShootingUnitSelectedGrant | None",
]


@dataclass(frozen=True, slots=True)
class ShootingUnitSelectedContext:
    state: GameState
    player_id: str
    battle_round: int
    unit_instance_id: str
    request_id: str
    result_id: str

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("ShootingUnitSelectedContext state must be a GameState.")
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
            "request_id",
            _validate_identifier("request_id", self.request_id),
        )
        object.__setattr__(
            self,
            "result_id",
            _validate_identifier("result_id", self.result_id),
        )
        if self.state.current_battle_phase is not BattlePhase.SHOOTING and not (
            _state_has_matching_out_of_phase_shooting_selection(
                state=self.state,
                player_id=self.player_id,
                battle_round=self.battle_round,
                unit_instance_id=self.unit_instance_id,
            )
        ):
            raise GameLifecycleError(
                "ShootingUnitSelectedContext requires the Shooting phase or matching "
                "out-of-phase shooting state."
            )


@dataclass(frozen=True, slots=True)
class ShootingUnitSelectedEffectGrant:
    hook_id: str
    source_id: str
    unit_instance_id: str
    persisting_effect: PersistingEffect
    event_type: str = "shooting_unit_selected_effect_granted"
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
                "ShootingUnitSelectedEffectGrant persisting_effect must be a PersistingEffect."
            )
        if self.persisting_effect.source_rule_id != self.source_id:
            raise GameLifecycleError(
                "ShootingUnitSelectedEffectGrant source_id must match persisting_effect."
            )
        object.__setattr__(
            self,
            "event_type",
            _validate_identifier("event_type", self.event_type),
        )
        object.__setattr__(self, "replay_payload", validate_json_value(self.replay_payload))

    def to_payload(self) -> ShootingUnitSelectedEffectGrantPayload:
        return {
            "hook_id": self.hook_id,
            "source_id": self.source_id,
            "unit_instance_id": self.unit_instance_id,
            "event_type": self.event_type,
            "persisting_effect": self.persisting_effect.to_payload(),
            "replay_payload": self.replay_payload,
        }


_BATTLE_USE = "shooting_selection_battle_use"


def next_shooting_battle_use(
    context: ShootingUnitSelectedContext, *, source_id: str, limit: int
) -> dict[str, JsonValue] | None:
    """One spend per accepted grant, separate from the temporary unit effect."""
    _validate_positive_int("shooting battle limit", limit)
    uses = 0
    for effect in context.state.persisting_effects_for_unit(context.unit_instance_id):
        payload = effect.effect_payload
        if (
            effect.owner_player_id == context.player_id
            and effect.source_rule_id == source_id
            and isinstance(payload, dict)
            and payload.get("effect_kind") == _BATTLE_USE
        ):
            uses += 1
    if uses > limit:
        raise GameLifecycleError("Shooting grant exceeds its battle limit.")
    if uses == limit:
        return None
    return {"effect_kind": _BATTLE_USE, "use_number": uses + 1, "limit": limit}


@dataclass(frozen=True, slots=True)
class ShootingUnitSelectedGrant:
    hook_id: str
    source_id: str
    label: str
    replay_payload: JsonValue = None
    decision_effect_payload: JsonValue = None
    unit_effect_payload: JsonValue = None
    unit_effect_expiration: str | None = None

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
        object.__setattr__(
            self,
            "unit_effect_payload",
            validate_json_value(self.unit_effect_payload),
        )
        object.__setattr__(
            self,
            "unit_effect_expiration",
            _validate_optional_expiration("unit_effect_expiration", self.unit_effect_expiration),
        )
        if self.unit_effect_payload is None and self.unit_effect_expiration is not None:
            raise GameLifecycleError("Shooting-unit-selected grant expiration requires an effect.")
        if self.unit_effect_payload is not None and self.unit_effect_expiration is None:
            raise GameLifecycleError("Shooting-unit-selected grant effect requires expiration.")

    @property
    def records_battle_use(self) -> bool:
        payload = self.decision_effect_payload
        return isinstance(payload, dict) and payload.get("effect_kind") == _BATTLE_USE

    def to_payload(self) -> ShootingUnitSelectedGrantPayload:
        payload: ShootingUnitSelectedGrantPayload = {
            "hook_id": self.hook_id,
            "source_id": self.source_id,
            "label": self.label,
            "replay_payload": self.replay_payload,
            "decision_effect_payload": self.decision_effect_payload,
            "unit_effect_payload": self.unit_effect_payload,
            "unit_effect_expiration": self.unit_effect_expiration,
        }

        if self.preparation is not None:
            payload["preparation"] = self.preparation.to_payload()
        return payload

    @classmethod
    def from_payload(cls, payload: ShootingUnitSelectedGrantPayload) -> Self:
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
            unit_effect_payload=payload["unit_effect_payload"],
            unit_effect_expiration=payload["unit_effect_expiration"],
        )


@dataclass(frozen=True, slots=True)
class ShootingUnitSelectedHookBinding:
    hook_id: str
    source_id: str
    handler: ShootingUnitSelectedHandler
    applies_out_of_phase: bool = False

    def __post_init__(self) -> None:
        if type(self.applies_out_of_phase) is not bool:
            raise GameLifecycleError("Shooter selection timing must be explicit.")
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        if not callable(self.handler):
            raise GameLifecycleError("ShootingUnitSelectedHookBinding handler must be callable.")


@dataclass(frozen=True, slots=True)
class ShootingUnitSelectedGrantBinding:
    hook_id: str
    source_id: str
    handler: ShootingUnitSelectedGrantHandler

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        if not callable(self.handler):
            raise GameLifecycleError("ShootingUnitSelectedGrantBinding handler must be callable.")


@dataclass(frozen=True, slots=True)
class ShootingUnitSelectedHookRegistry:
    bindings: tuple[ShootingUnitSelectedHookBinding, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "bindings", _validate_hook_bindings(self.bindings))

    @classmethod
    def empty(cls) -> Self:
        return cls(bindings=())

    @classmethod
    def from_bindings(cls, bindings: tuple[ShootingUnitSelectedHookBinding, ...]) -> Self:
        return cls(bindings=bindings)

    def all_bindings(self) -> tuple[ShootingUnitSelectedHookBinding, ...]:
        return self.bindings

    def grants_for(
        self,
        context: ShootingUnitSelectedContext,
    ) -> tuple[ShootingUnitSelectedEffectGrant, ...]:
        if type(context) is not ShootingUnitSelectedContext:
            raise GameLifecycleError("Shooting-unit-selected hooks require a context.")
        grants: list[ShootingUnitSelectedEffectGrant] = []
        for binding in self.bindings:
            handler_grants = binding.handler(context)
            if type(handler_grants) is not tuple:
                raise GameLifecycleError("Shooting-unit-selected handlers must return a tuple.")
            for grant in handler_grants:
                if type(grant) is not ShootingUnitSelectedEffectGrant:
                    raise GameLifecycleError(
                        "Shooting-unit-selected handlers must return "
                        "ShootingUnitSelectedEffectGrant values."
                    )
                if grant.hook_id != binding.hook_id:
                    raise GameLifecycleError(
                        "Shooting-unit-selected handler returned hook_id drift."
                    )
                if grant.source_id != binding.source_id:
                    raise GameLifecycleError(
                        "Shooting-unit-selected handler returned source_id drift."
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
class ShootingUnitSelectedGrantRegistry:
    bindings: tuple[ShootingUnitSelectedGrantBinding, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "bindings", _validate_grant_bindings(self.bindings))

    @classmethod
    def empty(cls) -> Self:
        return cls(bindings=())

    @classmethod
    def from_bindings(cls, bindings: tuple[ShootingUnitSelectedGrantBinding, ...]) -> Self:
        return cls(bindings=bindings)

    def all_bindings(self) -> tuple[ShootingUnitSelectedGrantBinding, ...]:
        return self.bindings

    def grants_for(
        self,
        context: ShootingUnitSelectedContext,
    ) -> tuple[ShootingUnitSelectedGrant, ...]:
        if type(context) is not ShootingUnitSelectedContext:
            raise GameLifecycleError("Shooting-unit-selected grant hooks require a context.")
        grants: list[ShootingUnitSelectedGrant] = []
        for binding in self.bindings:
            grant = binding.handler(context)
            if grant is None:
                continue
            if type(grant) is not ShootingUnitSelectedGrant:
                raise GameLifecycleError(
                    "Shooting-unit-selected grant handlers must return grants or None."
                )
            if grant.hook_id != binding.hook_id:
                raise GameLifecycleError(
                    "Shooting-unit-selected grant handler returned hook_id drift."
                )
            if grant.source_id != binding.source_id:
                raise GameLifecycleError(
                    "Shooting-unit-selected grant handler returned source_id drift."
                )
            grants.append(grant)
        return tuple(sorted(grants, key=lambda grant: grant.hook_id))


def _validate_hook_bindings(
    value: object,
) -> tuple[ShootingUnitSelectedHookBinding, ...]:
    return validate_hook_bindings(
        value,
        lifecycle_event=LifecycleHookEvent.SHOOTING_UNIT_SELECTED,
        binding_type=ShootingUnitSelectedHookBinding,
        registry_name="ShootingUnitSelectedHookRegistry",
        invalid_binding_message=(
            "ShootingUnitSelectedHookRegistry bindings must contain "
            "ShootingUnitSelectedHookBinding values."
        ),
    )


def _validate_grant_bindings(
    value: object,
) -> tuple[ShootingUnitSelectedGrantBinding, ...]:
    return validate_hook_bindings(
        value,
        lifecycle_event=LifecycleHookEvent.SHOOTING_UNIT_SELECTED_GRANT,
        binding_type=ShootingUnitSelectedGrantBinding,
        registry_name="ShootingUnitSelectedGrantRegistry",
        invalid_binding_message=(
            "ShootingUnitSelectedGrantRegistry bindings must contain "
            "ShootingUnitSelectedGrantBinding values."
        ),
    )


def _validate_optional_expiration(field_name: str, value: object) -> str | None:
    if value is None:
        return None
    expiration = _validate_identifier(field_name, value)
    if expiration not in {"end_phase", "end_turn", "end_enclosing_phase"}:
        raise GameLifecycleError(
            f"Shooting-unit-selected hook {field_name} must be "
            "end_phase, end_turn, or end_enclosing_phase."
        )
    return expiration


def _state_has_matching_out_of_phase_shooting_selection(
    *,
    state: GameState,
    player_id: str,
    battle_round: int,
    unit_instance_id: str,
) -> bool:
    out_of_phase_state = state.out_of_phase_shooting_state
    return (
        out_of_phase_state is not None
        and out_of_phase_state.player_id == player_id
        and out_of_phase_state.battle_round == battle_round
        and out_of_phase_state.selected_unit_instance_id == unit_instance_id
        and not out_of_phase_state.attack_pools
        and out_of_phase_state.attack_sequence is None
    )


_validate_identifier = IdentifierValidator(GameLifecycleError)


def _validate_positive_int(field_name: str, value: object) -> int:
    if type(value) is not int:
        raise GameLifecycleError(f"Shooting-unit-selected hook {field_name} must be an int.")
    if value < 1:
        raise GameLifecycleError(f"Shooting-unit-selected hook {field_name} must be positive.")
    return value
