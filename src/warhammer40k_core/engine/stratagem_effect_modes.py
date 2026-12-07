"""Enumerate and validate the modes printed on a Stratagem's effect."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

EFFECT_MODE_SELECTION_KIND = "effect_mode"
COMPANION_UNIT_CONTEXT_KEY = "companion_unit_instance_id"


@dataclass(frozen=True, slots=True)
class StratagemEffectMode:
    mode_id: str
    label: str
    resource_kind: str | None = None
    resource_cost: int = 0
    companion_allowed: bool = False
    unengaged_target_required: bool = False

    def __post_init__(self) -> None:
        for text in (self.mode_id, self.label):
            if type(text) is not str or not text.strip() or text != text.strip():
                raise GameLifecycleError("Stratagem effect modes require a valid ID and label.")
        if self.resource_kind is not None and (
            type(self.resource_kind) is not str or not self.resource_kind.strip()
        ):
            raise GameLifecycleError("Stratagem effect mode resource identity is invalid.")
        if type(self.resource_cost) is not int or self.resource_cost < 0:
            raise GameLifecycleError("Stratagem effect mode resource cost is invalid.")
        if (self.resource_kind is None) != (self.resource_cost == 0):
            raise GameLifecycleError("A paid effect mode requires its resource and positive cost.")
        if (
            type(self.companion_allowed) is not bool
            or type(self.unengaged_target_required) is not bool
        ):
            raise GameLifecycleError("Stratagem effect mode target requirements must be bools.")

    def metadata(self) -> JsonValue:
        payload: dict[str, JsonValue] = {
            "mode_id": self.mode_id,
            "label": self.label,
            "resource_kind": self.resource_kind,
            "resource_cost": self.resource_cost,
        }
        if self.companion_allowed:
            payload["companion_allowed"] = True
        if self.unengaged_target_required:
            payload["unengaged_target_required"] = True
        return payload

    def result_payload(self, companion_id: str | None = None) -> JsonValue:
        selection: dict[str, JsonValue] = {
            "effect_selection_kind": EFFECT_MODE_SELECTION_KIND,
            "mode_id": self.mode_id,
        }
        if companion_id is not None:
            if not self.companion_allowed:
                raise GameLifecycleError("This effect mode does not allow a companion.")
            selection[COMPANION_UNIT_CONTEXT_KEY] = companion_id
        return selection

    def affordable(self, *, state: GameState, player_id: str) -> bool:
        return (
            self.resource_kind is None
            or state.faction_resource_total(player_id=player_id, resource_kind=self.resource_kind)
            >= self.resource_cost
        )


def effect_modes(payload: JsonValue) -> tuple[StratagemEffectMode, ...]:
    if not isinstance(payload, dict) or payload.get("effect_selection_kind") != (
        EFFECT_MODE_SELECTION_KIND
    ):
        return ()
    values = payload.get("effect_modes")
    if not isinstance(values, list) or not values:
        raise GameLifecycleError("Stratagem effect choices require supported modes.")
    modes: list[StratagemEffectMode] = []
    for value in values:
        required_keys = {"mode_id", "label", "resource_kind", "resource_cost"}
        optional_keys = {"companion_allowed", "unengaged_target_required"}
        if not isinstance(value, dict) or not required_keys <= set(value) <= (
            required_keys | optional_keys
        ):
            raise GameLifecycleError("Stratagem effect mode metadata is invalid.")
        mode_id, label, kind, cost = (
            value["mode_id"],
            value["label"],
            value["resource_kind"],
            value["resource_cost"],
        )
        companion_allowed = value.get("companion_allowed", False)
        unengaged_target_required = value.get("unengaged_target_required", False)
        if (
            type(companion_allowed) is not bool
            or type(unengaged_target_required) is not bool
            or type(mode_id) is not str
            or type(label) is not str
            or type(cost) is not int
            or (kind is not None and type(kind) is not str)
        ):
            raise GameLifecycleError("Stratagem effect mode metadata has invalid types.")
        modes.append(
            StratagemEffectMode(
                mode_id, label, kind, cost, companion_allowed, unengaged_target_required
            )
        )
    if len({mode.mode_id for mode in modes}) != len(modes):
        raise GameLifecycleError("Stratagem effect modes require distinct IDs.")
    return tuple(modes)


def effect_mode_id(selection: JsonValue) -> str | None:
    if (
        isinstance(selection, dict)
        and {"effect_selection_kind", "mode_id"}
        <= set(selection)
        <= {"effect_selection_kind", "mode_id", COMPANION_UNIT_CONTEXT_KEY}
        and (
            COMPANION_UNIT_CONTEXT_KEY not in selection
            or (
                isinstance(companion := selection[COMPANION_UNIT_CONTEXT_KEY], str)
                and bool(companion.strip())
                and companion == companion.strip()
            )
        )
        and selection.get("effect_selection_kind") == EFFECT_MODE_SELECTION_KIND
        and isinstance(mode_id := selection.get("mode_id"), str)
    ):
        return mode_id
    return None


def selected_effect_mode(payload: JsonValue, selection: JsonValue) -> StratagemEffectMode | None:
    selected = effect_mode_id(selection)
    if selected is None or not isinstance(selection, dict):
        return None
    return next(
        (
            mode
            for mode in effect_modes(payload)
            if mode.mode_id == selected
            and (mode.companion_allowed or COMPANION_UNIT_CONTEXT_KEY not in selection)
        ),
        None,
    )
