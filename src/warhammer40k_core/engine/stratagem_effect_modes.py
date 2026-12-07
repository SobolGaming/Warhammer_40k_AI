"""Enumerate and validate the modes printed on a Stratagem's effect."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

EFFECT_MODE_SELECTION_KIND = "effect_mode"


@dataclass(frozen=True, slots=True)
class StratagemEffectMode:
    mode_id: str
    label: str
    resource_kind: str | None = None
    resource_cost: int = 0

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

    def metadata(self) -> JsonValue:
        return {
            "mode_id": self.mode_id,
            "label": self.label,
            "resource_kind": self.resource_kind,
            "resource_cost": self.resource_cost,
        }

    def result_payload(self) -> JsonValue:
        return {"effect_selection_kind": EFFECT_MODE_SELECTION_KIND, "mode_id": self.mode_id}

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
        if not isinstance(value, dict) or set(value) != {
            "mode_id",
            "label",
            "resource_kind",
            "resource_cost",
        }:
            raise GameLifecycleError("Stratagem effect mode metadata is invalid.")
        mode_id, label, kind, cost = (
            value["mode_id"],
            value["label"],
            value["resource_kind"],
            value["resource_cost"],
        )
        if (
            type(mode_id) is not str
            or type(label) is not str
            or type(cost) is not int
            or (kind is not None and type(kind) is not str)
        ):
            raise GameLifecycleError("Stratagem effect mode metadata has invalid types.")
        modes.append(StratagemEffectMode(mode_id, label, kind, cost))
    if len({mode.mode_id for mode in modes}) != len(modes):
        raise GameLifecycleError("Stratagem effect modes require distinct IDs.")
    return tuple(modes)


def effect_mode_id(selection: JsonValue) -> str | None:
    if (
        isinstance(selection, dict)
        and set(selection) == {"effect_selection_kind", "mode_id"}
        and selection.get("effect_selection_kind") == EFFECT_MODE_SELECTION_KIND
        and isinstance(mode_id := selection.get("mode_id"), str)
    ):
        return mode_id
    return None


def selected_effect_mode(payload: JsonValue, selection: JsonValue) -> StratagemEffectMode | None:
    selected = effect_mode_id(selection)
    return next((mode for mode in effect_modes(payload) if mode.mode_id == selected), None)
