from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Self, TypedDict, cast

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.validation import IdentifierValidator, canonical_keyword_token
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_granted_ability_distance_inches,
    conditional_granted_ability_effects_for_unit,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError, GameLifecycleStage
from warhammer40k_core.engine.rules_units import RulesUnitView
from warhammer40k_core.engine.unit_abilities import (
    scouts_ability_descriptors_for_unit,
    scouts_distance_inches_from_descriptor,
)
from warhammer40k_core.engine.unit_keyword_queries import unit_has_keyword

CORE_SCOUTS_SOURCE_RULE_ID = "core_rules:scouts"
STARTING_TRANSPORT_SCOUTS_EFFECT_KIND = "starting_transport_scouts"


class ScoutAbilityInstancePayload(TypedDict):
    model_instance_id: str
    distance_inches: float
    source_id: str


@dataclass(frozen=True, slots=True)
class ScoutAbilityInstance:
    model_instance_id: str
    distance_inches: float
    source_id: str = CORE_SCOUTS_SOURCE_RULE_ID

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "model_instance_id",
            _validate_identifier("ScoutAbilityInstance model_instance_id", self.model_instance_id),
        )
        object.__setattr__(
            self,
            "distance_inches",
            _validate_positive_number("ScoutAbilityInstance distance_inches", self.distance_inches),
        )
        object.__setattr__(
            self,
            "source_id",
            _validate_identifier("ScoutAbilityInstance source_id", self.source_id),
        )

    def to_payload(self) -> ScoutAbilityInstancePayload:
        return {
            "model_instance_id": self.model_instance_id,
            "distance_inches": self.distance_inches,
            "source_id": self.source_id,
        }

    @classmethod
    def from_payload(cls, payload: ScoutAbilityInstancePayload) -> Self:
        return cls(
            model_instance_id=payload["model_instance_id"],
            distance_inches=payload["distance_inches"],
            source_id=payload["source_id"],
        )


def scout_ability_instances_for_rules_unit(
    *,
    state: GameState,
    view: RulesUnitView,
    army_catalog: ArmyCatalog,
) -> tuple[ScoutAbilityInstance, ...]:
    if type(state) is not GameState:
        raise GameLifecycleError("Scouts ability lookup requires a GameState.")
    if type(view) is not RulesUnitView:
        raise GameLifecycleError("Scouts ability lookup requires a RulesUnitView.")
    if type(army_catalog) is not ArmyCatalog:
        raise GameLifecycleError("Scouts ability lookup requires an ArmyCatalog.")
    transport_instances = _starting_transport_scout_instances(state=state, view=view)
    instances: list[ScoutAbilityInstance] = list(transport_instances)
    for component in view.components:
        descriptors = scouts_ability_descriptors_for_unit(component.unit)
        conditional_effects = conditional_granted_ability_effects_for_unit(
            state=state,
            rules_unit_instance_id=view.unit_instance_id,
            component_unit_instance_id=component.unit.unit_instance_id,
            ability="scouts",
        )
        if not descriptors and not conditional_effects:
            if canonical_keyword_token("SCOUTS") in {
                canonical_keyword_token(keyword) for keyword in component.unit.keywords
            }:
                raise GameLifecycleError(
                    "Scouts keyword requires a structured datasheet ability descriptor."
                )
            return transport_instances
        for model in component.unit.alive_own_models():
            instances.extend(
                ScoutAbilityInstance(
                    model_instance_id=model.model_instance_id,
                    distance_inches=scouts_distance_inches_from_descriptor(descriptor),
                    source_id=descriptor.source_id,
                )
                for descriptor in descriptors
            )
            instances.extend(
                ScoutAbilityInstance(
                    model_instance_id=model.model_instance_id,
                    distance_inches=conditional_granted_ability_distance_inches(effect),
                    source_id=effect.source_rule_id,
                )
                for effect in conditional_effects
            )
    return tuple(
        sorted(
            instances,
            key=lambda instance: (
                instance.model_instance_id,
                instance.distance_inches,
                instance.source_id,
            ),
        )
    )


def _starting_transport_scout_instances(
    *, state: GameState, view: RulesUnitView
) -> tuple[ScoutAbilityInstance, ...]:
    if state.stage is not GameLifecycleStage.SETUP or not any(
        unit_has_keyword(component.unit, "DEDICATED TRANSPORT") for component in view.components
    ):
        return ()
    cargo = state.transport_cargo_state_for_transport(view.unit_instance_id)
    army = state.army_definition_for_player(view.owner_player_id)
    if cargo is None or army is None or cargo.player_id != view.owner_player_id:
        return ()
    manifest = next(
        (
            entry
            for entry in army.dedicated_transport_manifests
            if entry.transport_unit_instance_id(army_id=army.army_id) == view.unit_instance_id
        ),
        None,
    )
    if manifest is None:
        return ()
    effects: list[tuple[str, float]] = []
    for unit_id in manifest.embarked_unit_instance_ids(army_id=army.army_id):
        if not cargo.contains_unit(unit_id):
            continue
        for effect in state.persisting_effects_for_unit(unit_id):
            payload = effect.effect_payload
            if not isinstance(payload, dict) or payload.get("effect_kind") != (
                STARTING_TRANSPORT_SCOUTS_EFFECT_KIND
            ):
                continue
            bearer_id = payload.get("source_model_instance_id")
            if (
                effect.owner_player_id != view.owner_player_id
                or not isinstance(bearer_id, str)
                or bearer_id not in army.unit_by_id(unit_id).own_model_ids()
            ):
                raise GameLifecycleError("Starting Transport Scouts bearer authority drifted.")
            distance = _validate_positive_number("Transport Scout distance", payload.get("inches"))
            effects.append((effect.source_rule_id, distance))
    return tuple(
        ScoutAbilityInstance(model.model_instance_id, distance, source_id)
        for source_id, distance in sorted(set(effects))
        for model in view.alive_models()
    )


def _validate_positive_number(field_name: str, value: object) -> float:
    if type(value) not in {int, float}:
        raise GameLifecycleError(f"{field_name} must be a number.")
    number = float(cast(int | float, value))
    if not math.isfinite(number) or number <= 0.0:
        raise GameLifecycleError(f"{field_name} must be a positive finite number.")
    return number


_validate_identifier = IdentifierValidator(GameLifecycleError)
