"""Prepare an atomic resource debit and credit for one verified occurrence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.faction_resources import (
    FactionResourceLedger,
    FactionResourceResult,
    FactionResourceStatus,
)
from warhammer40k_core.engine.phase import GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


@dataclass(frozen=True, slots=True)
class FactionResourceTransfer:
    updated_ledgers: tuple[FactionResourceLedger, ...]
    spend: FactionResourceResult
    gain: FactionResourceResult


def prepare_faction_resource_transfer(
    *,
    state: GameState,
    payer_id: str,
    resource_kind: str,
    amount: int,
    source_id: str,
) -> FactionResourceTransfer:
    opponents = tuple(player_id for player_id in state.player_ids if player_id != payer_id)
    if payer_id not in state.player_ids or len(opponents) != 1:
        raise GameLifecycleError("Resource transfer requires a payer and exactly one opponent.")
    payer = state.faction_resource_ledger_for_player(payer_id)
    recipient = state.faction_resource_ledger_for_player(opponents[0])
    if any(
        transaction.source_id == source_id and transaction.resource_kind == resource_kind
        for ledger in (payer, recipient)
        for transaction in ledger.transactions
    ):
        raise GameLifecycleError("This resource transfer is already recorded.")
    debited, spend = payer.spend(
        battle_round=state.battle_round,
        resource_kind=resource_kind,
        amount=amount,
        source_id=source_id,
    )
    if spend.status is not FactionResourceStatus.APPLIED:
        raise GameLifecycleError("The payer has insufficient resources for this transfer.")
    credited, gain = recipient.gain(
        battle_round=state.battle_round,
        resource_kind=resource_kind,
        amount=amount,
        source_id=source_id,
    )
    replacements = {payer.player_id: debited, recipient.player_id: credited}
    return FactionResourceTransfer(
        updated_ledgers=tuple(
            replacements[ledger.player_id] for ledger in state.faction_resource_ledgers
        ),
        spend=spend,
        gain=gain,
    )
