"""Source-linked failure on an exact unmodified Hit roll face."""

from dataclasses import dataclass
from typing import Self, TypedDict

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.phase import GameLifecycleError

EXACT_HIT_FAILURE_STATUS = "exact_hit_failure"
_validate_identifier = IdentifierValidator(GameLifecycleError)


class ExactHitFailurePayload(TypedDict):
    face: int
    source_id: str


@dataclass(frozen=True, order=True, slots=True)
class ExactHitFailure:
    face: int
    source_id: str

    def __post_init__(self) -> None:
        if type(self.face) is not int or not 1 <= self.face <= 6:
            raise GameLifecycleError("Exact Hit failure requires an unmodified d6 face.")
        _validate_identifier("Exact Hit failure source_id", self.source_id)

    def to_payload(self) -> ExactHitFailurePayload:
        return {"face": self.face, "source_id": self.source_id}

    @classmethod
    def from_payload(cls, payload: ExactHitFailurePayload) -> Self:
        return cls(face=payload["face"], source_id=payload["source_id"])


def validate_exact_hit_failures(failures: tuple[ExactHitFailure, ...]) -> None:
    if type(failures) is not tuple or any(type(rule) is not ExactHitFailure for rule in failures):
        raise GameLifecycleError("HitRoll failure faces must be exact Hit failure records.")
    if failures != tuple(sorted(set(failures))):
        raise GameLifecycleError("HitRoll failure faces must be sorted and unique.")
