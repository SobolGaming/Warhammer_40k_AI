"""Declaration history, including attacks which do not break Hidden."""

from dataclasses import dataclass
from typing import Self

from warhammer40k_core.core.ruleset_descriptor import battle_phase_kind_from_token
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.game_state_payloads import RangedAttackHistoryRecordPayload
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError

_validate_identifier = IdentifierValidator(GameLifecycleError)


def _validate_positive_int(field_name: str, value: object) -> int:
    if type(value) is not int or value < 1:
        raise GameLifecycleError(f"{field_name} must be a positive integer.")
    return value


@dataclass(frozen=True, slots=True)
class RangedAttackHistoryRecord:
    player_id: str
    unit_instance_id: str
    battle_round: int
    active_player_id: str
    phase: BattlePhase
    request_id: str
    result_id: str
    preserves_hidden: bool = False

    def __post_init__(self) -> None:
        if type(self.preserves_hidden) is not bool:
            raise GameLifecycleError("Ranged history Hidden flag must be boolean.")
        object.__setattr__(
            self,
            "player_id",
            _validate_identifier("RangedAttackHistoryRecord player_id", self.player_id),
        )
        object.__setattr__(
            self,
            "unit_instance_id",
            _validate_identifier(
                "RangedAttackHistoryRecord unit_instance_id",
                self.unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "battle_round",
            _validate_positive_int("RangedAttackHistoryRecord battle_round", self.battle_round),
        )
        object.__setattr__(
            self,
            "active_player_id",
            _validate_identifier(
                "RangedAttackHistoryRecord active_player_id",
                self.active_player_id,
            ),
        )
        object.__setattr__(self, "phase", battle_phase_kind_from_token(self.phase))
        object.__setattr__(
            self,
            "request_id",
            _validate_identifier("RangedAttackHistoryRecord request_id", self.request_id),
        )
        object.__setattr__(
            self,
            "result_id",
            _validate_identifier("RangedAttackHistoryRecord result_id", self.result_id),
        )

    @property
    def turn_key(self) -> tuple[int, str]:
        return (self.battle_round, self.active_player_id)

    def to_payload(self) -> RangedAttackHistoryRecordPayload:
        payload: RangedAttackHistoryRecordPayload = {
            "player_id": self.player_id,
            "unit_instance_id": self.unit_instance_id,
            "battle_round": self.battle_round,
            "active_player_id": self.active_player_id,
            "phase": self.phase.value,
            "request_id": self.request_id,
            "result_id": self.result_id,
        }

        if self.preserves_hidden:
            payload["preserves_hidden"] = True
        return payload

    @classmethod
    def from_payload(cls, payload: RangedAttackHistoryRecordPayload) -> Self:
        return cls(
            player_id=payload["player_id"],
            preserves_hidden=payload.get("preserves_hidden", False),
            unit_instance_id=payload["unit_instance_id"],
            battle_round=payload["battle_round"],
            active_player_id=payload["active_player_id"],
            phase=battle_phase_kind_from_token(payload["phase"]),
            request_id=payload["request_id"],
            result_id=payload["result_id"],
        )
