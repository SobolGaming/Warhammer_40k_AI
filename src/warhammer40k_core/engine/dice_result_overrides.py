from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING, TypedDict, cast

from warhammer40k_core.core.dice import (
    DiceRollState,
    DiceRollStatePayload,
)
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.core.weapon_profiles import AbilityKind, WeaponProfile
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice_result_override_descriptors import (
    DiceResultOverrideDescriptor,
    dice_result_override_descriptors_for_abilities,
)
from warhammer40k_core.engine.dice_roll_history import (
    DICE_RESULT_OVERRIDE_EVENT_TYPE as DICE_RESULT_OVERRIDE_EVENT_TYPE,
)
from warhammer40k_core.engine.dice_roll_history import (
    latest_roll_state,
)
from warhammer40k_core.engine.event_log import JsonValue, canonical_json, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import RulesUnitComponent, rules_unit_view_by_id
from warhammer40k_core.engine.unit_resource_state import (
    spend_unit_resource,
    unit_resource_total,
)
from warhammer40k_core.engine.unit_resources import UnitResourceStatus
from warhammer40k_core.engine.weapon_abilities import (
    devastating_wounds_resolution,
    lethal_hits_applies,
    weapon_ability_value,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


DICE_RESULT_OVERRIDE_DECISION_TYPE = "select_dice_result_override"
DECLINE_DICE_RESULT_OVERRIDE_OPTION_ID = "decline"
USE_DICE_RESULT_OVERRIDE_OPTION_ID = "use"
UNIT_RESOURCE_SPENT_EVENT_TYPE = "unit_resource_spent"
CRITICAL_HIT_LETHAL_HITS_MARKER_ID = "core:critical-hit:lethal-hits"
CRITICAL_HIT_SUSTAINED_HITS_MARKER_ID = "core:critical-hit:sustained-hits"
CRITICAL_WOUND_DEVASTATING_WOUNDS_MARKER_ID = "core:critical-wound:devastating-wounds"


class CriticalTriggerMarkerPayload(TypedDict):
    marker_id: str
    roll_type: str
    source_kind: str
    execution_supported: bool


class DiceResultOverrideRequestPayload(TypedDict):
    roll_id: str
    roll_type: str
    roll_spec_type: str
    roll_successful: bool
    roll_critical: bool
    roll_state: DiceRollStatePayload
    source_phase: str
    sequence_id: str
    attack_context_id: str
    pool_index: int
    attack_index: int
    attacking_unit_instance_id: str
    attacker_model_instance_id: str
    target_unit_instance_id: str
    weapon_profile_id: str
    source_component_unit_instance_id: str
    descriptor_id: str
    source_rule_id: str
    resource_kind: str
    resource_cost: int
    current_count: int
    replacement_value: int
    critical_trigger_markers: list[CriticalTriggerMarkerPayload]
    context_fingerprint: str


@dataclass(frozen=True, slots=True)
class CriticalTriggerMarker:
    marker_id: str
    roll_type: str
    source_kind: str
    execution_supported: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _validate_identifier("CriticalTriggerMarker marker_id", self.marker_id),
        )
        if self.roll_type not in {"hit", "wound"}:
            raise GameLifecycleError("CriticalTriggerMarker roll_type is invalid.")
        object.__setattr__(
            self,
            "source_kind",
            _validate_identifier("CriticalTriggerMarker source_kind", self.source_kind),
        )
        if type(self.execution_supported) is not bool:
            raise GameLifecycleError("CriticalTriggerMarker execution_supported must be a boolean.")

    def to_payload(self) -> CriticalTriggerMarkerPayload:
        return {
            "marker_id": self.marker_id,
            "roll_type": self.roll_type,
            "source_kind": self.source_kind,
            "execution_supported": self.execution_supported,
        }


def critical_trigger_markers_for_attack(
    *,
    roll_type: str,
    weapon_profile: WeaponProfile,
    target_keywords: tuple[str, ...],
    name_keywords: tuple[str, ...] = (),
) -> tuple[CriticalTriggerMarker, ...]:
    if type(weapon_profile) is not WeaponProfile:
        raise GameLifecycleError("Critical trigger markers require a WeaponProfile.")
    if type(target_keywords) is not tuple:
        raise GameLifecycleError("Critical trigger marker target_keywords must be a tuple.")
    markers: list[CriticalTriggerMarker] = []
    if roll_type == "hit":
        if lethal_hits_applies(
            weapon_profile, target_keywords=target_keywords, name_keywords=name_keywords
        ):
            markers.append(
                CriticalTriggerMarker(
                    marker_id=CRITICAL_HIT_LETHAL_HITS_MARKER_ID,
                    roll_type="hit",
                    source_kind="weapon_ability",
                    execution_supported=True,
                )
            )
        if (
            weapon_ability_value(
                weapon_profile,
                AbilityKind.SUSTAINED_HITS,
                target_keywords=target_keywords,
                name_keywords=name_keywords,
            )
            is not None
        ):
            markers.append(
                CriticalTriggerMarker(
                    marker_id=CRITICAL_HIT_SUSTAINED_HITS_MARKER_ID,
                    roll_type="hit",
                    source_kind="weapon_ability",
                    execution_supported=True,
                )
            )
    elif roll_type == "wound":
        if (
            devastating_wounds_resolution(
                weapon_profile,
                target_keywords=target_keywords,
                name_keywords=name_keywords,
            )
            is not None
        ):
            markers.append(
                CriticalTriggerMarker(
                    marker_id=CRITICAL_WOUND_DEVASTATING_WOUNDS_MARKER_ID,
                    roll_type="wound",
                    source_kind="weapon_ability",
                    execution_supported=True,
                )
            )
    else:
        raise GameLifecycleError("Critical trigger marker roll_type is invalid.")
    return tuple(markers)


def request_dice_result_override_if_available(
    *,
    state: GameState,
    decisions: DecisionController,
    roll_state: DiceRollState | None,
    roll_type: str,
    roll_successful: bool,
    roll_critical: bool,
    source_phase: str,
    sequence_id: str,
    attack_context_id: str,
    pool_index: int,
    attack_index: int,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str,
    target_unit_instance_id: str,
    weapon_profile_id: str,
    weapon_profile: WeaponProfile,
    target_keywords: tuple[str, ...],
    request_id: str | None = None,
    just_recorded_request_id: str | None = None,
) -> DecisionRequest | None:
    if roll_state is None or roll_state.result_override is not None:
        return None
    markers = critical_trigger_markers_for_attack(
        roll_type=roll_type,
        weapon_profile=weapon_profile,
        target_keywords=target_keywords,
        name_keywords=rules_unit_view_by_id(
            state=state, unit_instance_id=target_unit_instance_id
        ).datasheet_name_keywords,
    )
    if _dice_result_override_already_answered(
        decisions=decisions,
        roll_id=roll_state.original_result.roll_id,
        attack_context_id=attack_context_id,
        excluding_request_id=just_recorded_request_id,
    ):
        return None
    rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=attacking_unit_instance_id,
    )
    attacker_model = rules_unit.model_by_id(attacker_model_instance_id)
    eligible: list[tuple[RulesUnitComponent, DiceResultOverrideDescriptor, int]] = []
    for component in rules_unit.components:
        if not any(model.is_alive for model in component.unit.own_models):
            continue
        for descriptor in dice_result_override_descriptors_for_abilities(
            component.unit.datasheet_abilities
        ):
            if roll_type not in descriptor.roll_types:
                continue
            if roll_state.current_total == descriptor.replacement_value:
                continue
            if any(
                keyword in attacker_model.keywords for keyword in descriptor.excluded_model_keywords
            ):
                continue
            current_count = unit_resource_total(
                state=state,
                unit_instance_id=component.unit.unit_instance_id,
                resource_kind=descriptor.resource_kind,
            )
            if current_count < descriptor.resource_cost:
                continue
            eligible.append((component, descriptor, current_count))
    if not eligible:
        from warhammer40k_core.engine.enhancement_dice_overrides import (
            EnhancementDiceOverrideOccurrence,
            enhancement_dice_override_request,
        )

        return enhancement_dice_override_request(
            state=state,
            decisions=decisions,
            occurrence=EnhancementDiceOverrideOccurrence(
                roll_type,
                sequence_id,
                attack_context_id,
                attacking_unit_instance_id,
                attacker_model_instance_id,
                roll_state,
            ),
            request_id=request_id,
            exclude_request_id=just_recorded_request_id,
        )
    if len(eligible) != 1:
        raise GameLifecycleError(
            "An attack roll must not have multiple eligible dice result override sources."
        )
    component, descriptor, current_count = eligible[0]
    source_unit = component.unit
    context = _request_context(
        roll_state=roll_state,
        roll_type=roll_type,
        roll_successful=roll_successful,
        roll_critical=roll_critical,
        source_phase=source_phase,
        sequence_id=sequence_id,
        attack_context_id=attack_context_id,
        pool_index=pool_index,
        attack_index=attack_index,
        attacking_unit_instance_id=attacking_unit_instance_id,
        attacker_model_instance_id=attacker_model_instance_id,
        target_unit_instance_id=target_unit_instance_id,
        weapon_profile_id=weapon_profile_id,
        source_component_unit_instance_id=source_unit.unit_instance_id,
        descriptor=descriptor,
        current_count=current_count,
        markers=markers,
    )
    context["context_fingerprint"] = _context_fingerprint_without_stored(context)
    return DecisionRequest(
        request_id=state.next_decision_request_id() if request_id is None else request_id,
        decision_type=DICE_RESULT_OVERRIDE_DECISION_TYPE,
        actor_id=rules_unit.owner_player_id,
        payload=validate_json_value(context),
        options=(
            DecisionOption(
                option_id=DECLINE_DICE_RESULT_OVERRIDE_OPTION_ID,
                label="Decline Dice Result Override",
                payload={
                    "action": "decline",
                    "context_fingerprint": context["context_fingerprint"],
                },
            ),
            DecisionOption(
                option_id=USE_DICE_RESULT_OVERRIDE_OPTION_ID,
                label="Use Dice Result Override",
                payload={
                    "action": "use",
                    "source_component_unit_instance_id": source_unit.unit_instance_id,
                    "source_rule_id": descriptor.source_rule_id,
                    "context_fingerprint": context["context_fingerprint"],
                },
            ),
        ),
    )


def apply_dice_result_override_decision(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
) -> None:
    from warhammer40k_core.engine.enhancement_dice_overrides import (
        apply_enhancement_dice_override,
        is_enhancement_dice_override_request,
    )

    if request.decision_type != DICE_RESULT_OVERRIDE_DECISION_TYPE:
        raise GameLifecycleError("Dice result override applier received another decision type.")
    if is_enhancement_dice_override_request(request):
        apply_enhancement_dice_override(decisions=decisions, request=request, result=result)
        return
    payload = _request_payload(request)
    roll_state = DiceRollState.from_payload(payload["roll_state"])
    if latest_roll_state(decisions=decisions, roll_id=payload["roll_id"]) != roll_state:
        raise GameLifecycleError("Dice result override changed before application.")
    if result.selected_option_id == DECLINE_DICE_RESULT_OVERRIDE_OPTION_ID:
        decisions.event_log.append(
            "dice_result_override_declined",
            {
                "request_id": request.request_id,
                "result_id": result.result_id,
                "roll_id": payload["roll_id"],
                "attack_context_id": payload["attack_context_id"],
                "source_rule_id": payload["source_rule_id"],
            },
        )
        return
    if result.selected_option_id != USE_DICE_RESULT_OVERRIDE_OPTION_ID:
        raise GameLifecycleError("Dice result override selected option is invalid.")
    updated_roll_state = roll_state.with_result_override(
        decision_id=result.result_id,
        request_id=request.request_id,
        source_rule_id=payload["source_rule_id"],
        replacement_value=payload["replacement_value"],
    )
    override_record = updated_roll_state.result_override
    if override_record is None:
        raise GameLifecycleError("Dice result override did not produce an override record.")
    resource_result = spend_unit_resource(
        state=state,
        player_id=cast(str, request.actor_id),
        unit_instance_id=payload["source_component_unit_instance_id"],
        resource_kind=payload["resource_kind"],
        amount=payload["resource_cost"],
        source_rule_id=payload["source_rule_id"],
        decision_request_id=request.request_id,
        decision_result_id=result.result_id,
    )
    if resource_result.status is not UnitResourceStatus.APPLIED:
        raise GameLifecycleError("Validated dice result override resource spend was rejected.")
    decisions.event_log.append(UNIT_RESOURCE_SPENT_EVENT_TYPE, resource_result.to_payload())
    decisions.event_log.append(
        DICE_RESULT_OVERRIDE_EVENT_TYPE,
        {
            "request_id": request.request_id,
            "result_id": result.result_id,
            "roll_id": payload["roll_id"],
            "roll_type": payload["roll_type"],
            "attack_context_id": payload["attack_context_id"],
            "attacker_model_instance_id": payload["attacker_model_instance_id"],
            "source_component_unit_instance_id": payload["source_component_unit_instance_id"],
            "source_rule_id": payload["source_rule_id"],
            "critical_trigger_markers": payload["critical_trigger_markers"],
            "override_record": override_record.to_payload(),
            "updated_roll_state": updated_roll_state.to_payload(),
        },
    )


def _request_context(
    *,
    roll_state: DiceRollState,
    roll_type: str,
    roll_successful: bool,
    roll_critical: bool,
    source_phase: str,
    sequence_id: str,
    attack_context_id: str,
    pool_index: int,
    attack_index: int,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str,
    target_unit_instance_id: str,
    weapon_profile_id: str,
    source_component_unit_instance_id: str,
    descriptor: DiceResultOverrideDescriptor,
    current_count: int,
    markers: tuple[CriticalTriggerMarker, ...],
) -> DiceResultOverrideRequestPayload:
    return {
        "roll_id": roll_state.original_result.roll_id,
        "roll_type": roll_type,
        "roll_spec_type": roll_state.original_result.spec.roll_type,
        "roll_successful": roll_successful,
        "roll_critical": roll_critical,
        "roll_state": roll_state.to_payload(),
        "source_phase": source_phase,
        "sequence_id": sequence_id,
        "attack_context_id": attack_context_id,
        "pool_index": pool_index,
        "attack_index": attack_index,
        "attacking_unit_instance_id": attacking_unit_instance_id,
        "attacker_model_instance_id": attacker_model_instance_id,
        "target_unit_instance_id": target_unit_instance_id,
        "weapon_profile_id": weapon_profile_id,
        "source_component_unit_instance_id": source_component_unit_instance_id,
        "descriptor_id": descriptor.descriptor_id,
        "source_rule_id": descriptor.source_rule_id,
        "resource_kind": descriptor.resource_kind,
        "resource_cost": descriptor.resource_cost,
        "current_count": current_count,
        "replacement_value": descriptor.replacement_value,
        "critical_trigger_markers": [marker.to_payload() for marker in markers],
        "context_fingerprint": "",
    }


def _request_payload(request: DecisionRequest) -> DiceResultOverrideRequestPayload:
    if not isinstance(request.payload, dict) or set(request.payload) != set(
        DiceResultOverrideRequestPayload.__annotations__
    ):
        raise GameLifecycleError("Dice result override request payload must be an object.")
    for field in (
        "pool_index",
        "attack_index",
        "resource_cost",
        "current_count",
        "replacement_value",
    ):
        if type(request.payload[field]) is not int:
            raise GameLifecycleError("Dice result override requires integer context values.")
    for field in ("roll_successful", "roll_critical"):
        if type(request.payload[field]) is not bool:
            raise GameLifecycleError("Dice result override requires boolean roll flags.")
    return cast(DiceResultOverrideRequestPayload, request.payload)


def _context_fingerprint_without_stored(context: DiceResultOverrideRequestPayload) -> str:
    boundary = cast(dict[str, JsonValue], dict(context))
    boundary.pop("context_fingerprint", None)
    return sha256(canonical_json(boundary).encode("utf-8")).hexdigest()


def _dice_result_override_already_answered(
    *,
    decisions: DecisionController,
    roll_id: str,
    attack_context_id: str,
    excluding_request_id: str | None = None,
) -> bool:
    for record in decisions.records:
        if record.request.request_id == excluding_request_id:
            continue
        if record.request.decision_type != DICE_RESULT_OVERRIDE_DECISION_TYPE:
            continue
        if not isinstance(record.request.payload, dict):
            raise GameLifecycleError("Recorded dice result override payload must be an object.")
        if (
            record.request.payload.get("roll_id") == roll_id
            and record.request.payload.get("attack_context_id") == attack_context_id
        ):
            return True
    return False


_validate_identifier = IdentifierValidator(GameLifecycleError)
