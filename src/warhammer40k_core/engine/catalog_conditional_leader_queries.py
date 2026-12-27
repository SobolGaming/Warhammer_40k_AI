from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import (
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.effects import EffectExpirationKind, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.generic_rule_effect_payloads import (
    generic_rule_effect_payload_grants_ability,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import (
    current_rules_unit_views_for_identity,
    rules_unit_view_by_id,
)
from warhammer40k_core.rules.rule_template_ids import REROLL_PERMISSION_TEMPLATE_ID

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


CONDITIONAL_LEADER_ABILITY_DESCRIPTOR_ID = "catalog-ir:conditional-leading-bodyguard-ability-grant"
CONDITIONAL_NOT_LEADING_ABILITY_DESCRIPTOR_ID = (
    "catalog-ir:conditional-not-leading-self-ability-grant"
)
CONDITIONAL_LEADING_ROLL_REROLL_DESCRIPTOR_ID = "catalog-ir:conditional-leading-roll-reroll"
FACTION_RESOURCE_REFUND_ROLL_DESCRIPTOR_ID = "catalog-ir:faction-resource-refund-roll"
CONDITIONAL_LEADING_WEAPON_RANGE_DESCRIPTOR_ID = (
    "catalog-ir:conditional-leading-weapon-range-modifier"
)
CONDITIONAL_LEADING_CHARGE_AFTER_MOVEMENT_ACTION_DESCRIPTOR_ID = (
    "catalog-ir:conditional-leading-charge-after-movement-action"
)


def conditional_leading_weapon_range_effects(
    *,
    state: GameState,
    rules_unit_instance_id: str,
) -> tuple[PersistingEffect, ...]:
    _require_game_state(state)
    effects = tuple(
        effect
        for effect in state.persisting_effects
        if isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("descriptor_id")
        == CONDITIONAL_LEADING_WEAPON_RANGE_DESCRIPTOR_ID
        and conditional_leading_source_applies(
            state=state,
            effect=effect,
            rules_unit_instance_id=rules_unit_instance_id,
        )
    )
    return tuple(sorted(effects, key=lambda effect: effect.effect_id))


def conditional_charge_after_movement_action_allowed(
    *,
    state: GameState,
    rules_unit_instance_id: str,
    movement_action_effect_kind: str,
) -> bool:
    _require_game_state(state)
    requested_kind = _required_string(
        "movement_action_effect_kind",
        movement_action_effect_kind,
    )
    for effect in state.persisting_effects:
        payload = effect.effect_payload
        if (
            not isinstance(payload, dict)
            or payload.get("descriptor_id")
            != CONDITIONAL_LEADING_CHARGE_AFTER_MOVEMENT_ACTION_DESCRIPTOR_ID
            or not conditional_leading_source_applies(
                state=state,
                effect=effect,
                rules_unit_instance_id=rules_unit_instance_id,
            )
        ):
            continue
        if (
            _rule_effect_parameter(payload, key="ability") != "can_charge_after_movement_action"
            or _rule_effect_parameter(payload, key="movement_action_effect_kind") != requested_kind
        ):
            raise GameLifecycleError("Conditional movement-action charge descriptor drift.")
        return True
    return False


def conditional_granted_ability_effects_for_unit(
    *,
    state: GameState,
    rules_unit_instance_id: str,
    component_unit_instance_id: str,
    ability: str,
) -> tuple[PersistingEffect, ...]:
    _require_game_state(state)
    requested_ability = _required_string("ability", ability)
    effects = tuple(
        effect
        for effect in state.persisting_effects_for_unit(component_unit_instance_id)
        if isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("descriptor_id") == CONDITIONAL_LEADER_ABILITY_DESCRIPTOR_ID
        and generic_rule_effect_payload_grants_ability(
            effect.effect_payload,
            ability=requested_ability,
        )
        and conditional_leader_grant_effect_applies(
            state=state,
            effect=effect,
            rules_unit_instance_id=rules_unit_instance_id,
        )
    )
    return tuple(sorted(effects, key=lambda effect: effect.effect_id))


def conditional_granted_ability_effects_for_rules_unit(
    *,
    state: GameState,
    rules_unit_instance_id: str,
    ability: str,
) -> tuple[PersistingEffect, ...]:
    view = rules_unit_view_by_id(state=state, unit_instance_id=rules_unit_instance_id)
    effects = tuple(
        effect
        for component in view.components
        for effect in conditional_granted_ability_effects_for_unit(
            state=state,
            rules_unit_instance_id=view.unit_instance_id,
            component_unit_instance_id=component.unit.unit_instance_id,
            ability=ability,
        )
    )
    return tuple(sorted(effects, key=lambda effect: effect.effect_id))


def conditional_leader_grant_effect_applies(
    *,
    state: GameState,
    effect: PersistingEffect,
    rules_unit_instance_id: str,
) -> bool:
    _require_game_state(state)
    if type(effect) is not PersistingEffect:
        raise GameLifecycleError("Conditional leader ability query requires typed inputs.")
    payload = effect.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Conditional leader ability effect payload must be an object.")
    if payload.get("descriptor_id") != CONDITIONAL_LEADER_ABILITY_DESCRIPTOR_ID:
        return False
    if not conditional_leading_source_applies(
        state=state,
        effect=effect,
        rules_unit_instance_id=rules_unit_instance_id,
    ):
        return False
    required_bodyguard_keyword = _required_bodyguard_keyword(payload)
    view = rules_unit_view_by_id(state=state, unit_instance_id=rules_unit_instance_id)
    return any(
        component.role == "bodyguard"
        and any(
            required_bodyguard_keyword in model.keywords
            for model in component.unit.own_models
            if model.is_alive or model.model_instance_id in view.retained_model_ids
        )
        for component in view.rules_present_components
    )


def conditional_not_leading_source_applies(
    *,
    state: GameState,
    source_unit_instance_id: str,
) -> bool:
    _require_game_state(state)
    if type(source_unit_instance_id) is not str or not source_unit_instance_id.strip():
        raise GameLifecycleError("Conditional not-leading source unit ID must be a string.")
    views = current_rules_unit_views_for_identity(
        state=state, unit_instance_id=source_unit_instance_id
    )
    if len(views) != 1:
        raise GameLifecycleError("Conditional not-leading model source has ambiguous membership.")
    (identity,) = views
    view = rules_unit_view_by_id(state=state, unit_instance_id=identity.unit_instance_id)
    source_components = tuple(
        component
        for component in view.rules_present_components
        if source_unit_instance_id
        in {component.unit.unit_instance_id, component.unit.source_unit_instance_id}
    )
    if len(source_components) != 1:
        return False
    return not any(component.role == "bodyguard" for component in view.rules_present_components)


def conditional_not_leading_grant_effect_applies(*, effect: PersistingEffect) -> bool:
    if type(effect) is not PersistingEffect:
        raise GameLifecycleError("Conditional not-leading ability query requires typed inputs.")
    payload = effect.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Conditional not-leading ability payload must be an object.")
    snapshot = payload.get("condition_snapshot")
    return (
        payload.get("descriptor_id") == CONDITIONAL_NOT_LEADING_ABILITY_DESCRIPTOR_ID
        and isinstance(snapshot, dict)
        and snapshot.get("not_leading") is True
        and type(snapshot.get("event_id")) is str
        and effect.started_phase is BattlePhaseKind.FIGHT
        and effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
        and effect.expiration.phase is BattlePhaseKind.FIGHT
    )


def conditional_leading_roll_reroll_permission(
    *,
    state: GameState,
    rules_unit_instance_id: str,
    player_id: str,
    rule_roll_type: str,
    eligible_roll_type: str,
    timing_window: str,
) -> RerollPermission | None:
    permissions = conditional_leading_roll_reroll_permissions(
        state=state,
        rules_unit_instance_id=rules_unit_instance_id,
        player_id=player_id,
        rule_roll_type=rule_roll_type,
        eligible_roll_type=eligible_roll_type,
        timing_window=timing_window,
    )
    if len(permissions) > 1:
        raise GameLifecycleError("Multiple conditional leader reroll permissions are available.")
    return permissions[0] if permissions else None


def conditional_leading_roll_reroll_permissions(
    *,
    state: GameState,
    rules_unit_instance_id: str,
    player_id: str,
    rule_roll_type: str,
    eligible_roll_type: str,
    timing_window: str,
) -> tuple[RerollPermission, ...]:
    requested_rule_roll_type = _required_string("rule_roll_type", rule_roll_type)
    requested_eligible_roll_type = _required_string(
        "eligible_roll_type",
        eligible_roll_type,
    )
    requested_player_id = _required_string("player_id", player_id)
    requested_timing_window = _required_string("timing_window", timing_window)
    permissions: list[RerollPermission] = []
    for effect in state.persisting_effects:
        payload = effect.effect_payload
        if (
            not isinstance(payload, dict)
            or payload.get("descriptor_id") != CONDITIONAL_LEADING_ROLL_REROLL_DESCRIPTOR_ID
            or effect.owner_player_id != requested_player_id
            or not conditional_leading_source_applies(
                state=state,
                effect=effect,
                rules_unit_instance_id=rules_unit_instance_id,
            )
        ):
            continue
        # Keep the source effect intact in the replay payload.
        roll_type = _rule_effect_parameter(payload, key="roll_type")
        if payload.get("template_id") == REROLL_PERMISSION_TEMPLATE_ID and roll_type == "charge":
            roll_type = "charge_roll"
        if roll_type != requested_rule_roll_type:
            continue
        permissions.append(
            RerollPermission(
                source_id=f"{effect.effect_id}:reroll",
                timing_window=requested_timing_window,
                owning_player_id=requested_player_id,
                eligible_roll_type=requested_eligible_roll_type,
                component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
            )
        )
    return tuple(permissions)


def conditional_faction_resource_refund_roll_payload(
    *,
    state: GameState,
    rules_unit_instance_id: str,
    player_id: str,
    resource_kind: str,
) -> JsonValue:
    requested_player_id = _required_string("player_id", player_id)
    requested_resource_kind = _required_string("resource_kind", resource_kind)
    descriptors: list[dict[str, JsonValue]] = []
    for effect in state.persisting_effects:
        payload = effect.effect_payload
        if (
            not isinstance(payload, dict)
            or payload.get("descriptor_id") != FACTION_RESOURCE_REFUND_ROLL_DESCRIPTOR_ID
            or effect.owner_player_id != requested_player_id
            or not conditional_leading_source_applies(
                state=state,
                effect=effect,
                rules_unit_instance_id=rules_unit_instance_id,
            )
        ):
            continue
        values = _faction_resource_refund_values(payload)
        if values["resource_kind"] != requested_resource_kind:
            continue
        descriptors.append(
            {
                "descriptor_id": FACTION_RESOURCE_REFUND_ROLL_DESCRIPTOR_ID,
                "source_effect_id": effect.effect_id,
                "source_rule_id": effect.source_rule_id,
                **values,
            }
        )
    if len(descriptors) > 1:
        raise GameLifecycleError("Multiple faction resource refund rolls are available.")
    return None if not descriptors else validate_json_value(descriptors[0])


def conditional_granted_ability_distance_inches(effect: PersistingEffect) -> float:
    if type(effect) is not PersistingEffect or not isinstance(effect.effect_payload, dict):
        raise GameLifecycleError("Conditional ability distance requires a typed effect.")
    distance = _rule_effect_parameter(effect.effect_payload, key="distance_inches")
    if not isinstance(distance, int | float) or type(distance) is bool or distance <= 0:
        raise GameLifecycleError("Conditional Scouts distance must be positive.")
    return float(distance)


def conditional_leading_source_applies(
    *,
    state: GameState,
    effect: PersistingEffect,
    rules_unit_instance_id: str,
) -> bool:
    payload = effect.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Conditional leader effect payload must be an object.")
    return conditional_leading_source_unit_applies(
        state=state,
        rules_unit_instance_id=rules_unit_instance_id,
        source_unit_instance_id=_source_unit_instance_id(payload),
    )


def conditional_leading_source_unit_applies(
    *,
    state: GameState,
    rules_unit_instance_id: str,
    source_unit_instance_id: str,
) -> bool:
    source_unit_id = _required_string("source_unit_instance_id", source_unit_instance_id)
    view = rules_unit_view_by_id(state=state, unit_instance_id=rules_unit_instance_id)
    if not view.is_attached_rules_unit:
        return False
    present_component_ids = {
        component.unit.unit_instance_id for component in view.rules_present_components
    }
    source_components = tuple(
        component
        for component in view.components
        if source_unit_id
        in {component.unit.unit_instance_id, component.unit.source_unit_instance_id}
        and component.role in {"leader", "support"}
        and (
            component.unit.unit_instance_id in present_component_ids
            or active_ability_model_ids_for_unit(state=state, unit=component.unit)
        )
    )
    bodyguards = tuple(c.unit for c in view.components if c.role == "bodyguard")
    if len(source_components) != 1 or len(bodyguards) != 1:
        return False
    (bodyguard,) = bodyguards
    if bodyguard.unit_instance_id in present_component_ids or active_ability_model_ids_for_unit(
        state=state, unit=bodyguard
    ):
        return True

    # Core 19.04 preserves a starting Leader or Support's own grant after
    # Bodyguard loss. A split successor must have contained both components.
    formation_id = (
        view.split_record.source_unit_instance_id
        if view.split_record is not None
        else view.unit_instance_id
    )
    original_source = source_components[0].unit.source_unit_instance_id
    return any(
        record.attached_unit_instance_id == formation_id
        and bodyguard.source_unit_instance_id == record.bodyguard_unit_instance_id
        and original_source in record.leader_or_support_unit_instance_ids()
        for record in state.starting_attached_unit_records
    )


def _source_unit_instance_id(payload: dict[str, JsonValue]) -> str:
    context = payload.get("context")
    if not isinstance(context, dict):
        raise GameLifecycleError("Conditional leader ability context is missing.")
    return _required_string("source_unit_instance_id", context.get("source_unit_instance_id"))


def _required_bodyguard_keyword(payload: dict[str, JsonValue]) -> str:
    return _required_string(
        "required_bodyguard_keyword",
        payload.get("required_bodyguard_keyword"),
    )


def _rule_effect_parameter(payload: dict[str, JsonValue], *, key: str) -> JsonValue:
    effect = payload.get("effect")
    if not isinstance(effect, dict):
        raise GameLifecycleError("Conditional leader RuleIR effect is missing.")
    parameters = effect.get("parameters")
    if not isinstance(parameters, list):
        raise GameLifecycleError("Conditional leader RuleIR parameters are malformed.")
    values = [
        parameter.get("value")
        for parameter in parameters
        if isinstance(parameter, dict) and parameter.get("key") == key
    ]
    if len(values) != 1:
        raise GameLifecycleError(f"Conditional leader RuleIR requires one {key} parameter.")
    return values[0]


def _faction_resource_refund_values(
    payload: dict[str, JsonValue],
) -> dict[str, JsonValue]:
    values = {
        key: _rule_effect_parameter(payload, key=key)
        for key in (
            "amount",
            "operation",
            "resource_kind",
            "roll_expression",
            "success_threshold",
        )
    }
    if values != {
        "amount": 1,
        "operation": "gain",
        "resource_kind": "battle_focus_token",
        "roll_expression": "D6",
        "success_threshold": 3,
    }:
        raise GameLifecycleError("Faction resource refund descriptor payload drift.")
    return values


def _required_string(field_name: str, value: object) -> str:
    if type(value) is not str or not value.strip() or value != value.strip():
        raise GameLifecycleError(f"Conditional leader ability {field_name} is invalid.")
    return value


def _require_game_state(state: object) -> None:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Conditional leader rule runtime requires GameState.")
