from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict

from warhammer40k_core.core.model_keywords import ModelKeywordAssignment
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.linked_companions_v1008 import (
    companion_rule,
)


class ModelCapacityPayload(TypedDict):
    weighted_keyword: str
    slots: int
    excluded_keyword: str
    exceptions: list[str]


@dataclass(frozen=True, slots=True)
class ModelCapacity:
    """Keyword exceptions and space occupied by one physical passenger."""

    weighted_keyword: str
    slots: int
    excluded_keyword: str
    exceptions: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.slots) is not int or self.slots < 2:
            raise GameLifecycleError("A weighted passenger must occupy at least two slots.")
        if (
            type(self.exceptions) is not tuple
            or not self.exceptions
            or any(
                type(key) is not str or not key.strip() or key.strip() != key
                for key in (self.weighted_keyword, self.excluded_keyword, *self.exceptions)
            )
            or len(set(self.exceptions)) != len(self.exceptions)
            or self.excluded_keyword in self.exceptions
        ):
            raise GameLifecycleError("Invalid per-model transport keywords.")

    def to_payload(self) -> ModelCapacityPayload:
        return {
            "weighted_keyword": self.weighted_keyword,
            "slots": self.slots,
            "excluded_keyword": self.excluded_keyword,
            "exceptions": list(self.exceptions),
        }

    @classmethod
    def from_payload(cls, payload: ModelCapacityPayload) -> ModelCapacity:
        if type(payload["exceptions"]) is not list:
            raise GameLifecycleError("Transport exceptions must be a list.")
        return cls(
            payload["weighted_keyword"],
            payload["slots"],
            payload["excluded_keyword"],
            tuple(payload["exceptions"]),
        )


def slots_for_model(policy: ModelCapacity | None, assignment: ModelKeywordAssignment) -> int:
    linked = companion_rule(assignment.datasheet_id, assignment.source_ids)
    if linked is not None and assignment.model_profile_id in linked.linked:
        return 0
    if policy is None:
        return 1
    return (
        policy.slots
        if policy.weighted_keyword
        in (*assignment.effective_keywords, *assignment.effective_faction_keywords)
        else 1
    )


def allows_model(
    policy: ModelCapacity,
    assignment: ModelKeywordAssignment,
    *,
    required: tuple[str, ...],
    allowed: tuple[str, ...],
    excluded: tuple[str, ...],
) -> bool:
    keys = set(assignment.effective_keywords) | set(assignment.effective_faction_keywords)
    return (
        keys.issuperset(required)
        and (not allowed or not keys.isdisjoint(allowed))
        and keys.isdisjoint(excluded)
        and (policy.excluded_keyword not in keys or not keys.isdisjoint(policy.exceptions))
    )


def transport_keywords_allow(
    *,
    has_keyword: Callable[[str], bool],
    has_faction_keyword: Callable[[str], bool],
    allowed_keywords: tuple[str, ...],
    required_keywords: tuple[str, ...],
    excluded_keywords: tuple[str, ...],
) -> bool:
    return (
        all(has_keyword(keyword) or has_faction_keyword(keyword) for keyword in required_keywords)
        and (not allowed_keywords or any(has_keyword(keyword) for keyword in allowed_keywords))
        and not any(has_keyword(keyword) for keyword in excluded_keywords)
    )
