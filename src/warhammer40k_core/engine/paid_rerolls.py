"""One optional dice reroll with a source-backed, per-die resource transfer."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import (
    DiceRollSpecError,
    DiceRollState,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_resources import (
    FactionResourceLedger,
    FactionResourceStatus,
)
from warhammer40k_core.engine.phase import GameLifecycleStage

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

PAID_REROLL_TRANSFER_EVENT = "paid_reroll_resource_transferred"
PAID_REROLL_CONTEXT_KEY = "paid_reroll"
_validate_identifier = IdentifierValidator(DecisionError)


@dataclass(frozen=True, slots=True)
class PaidReroll:
    """The rule and current physical roll attested by the owning phase handler."""

    permission: RerollPermission
    roll_id: str
    resource_kind: str
    cost_per_die: int = 1
    charge_per_component: bool = True
    context_payload: dict[str, JsonValue] | None = None
    physical_actor_id: str | None = None
    select_components_independently: bool = False

    def __post_init__(self) -> None:
        if type(self.permission) is not RerollPermission or self.permission.mandatory:
            raise DecisionError("A paid reroll requires an optional reroll permission.")
        _validate_identifier("Paid reroll roll_id", self.roll_id)
        _validate_identifier("Paid reroll resource_kind", self.resource_kind)
        if self.physical_actor_id is not None:
            _validate_identifier("Paid reroll physical actor", self.physical_actor_id)
        if type(self.cost_per_die) is not int or self.cost_per_die < 1:
            raise DecisionError("A paid reroll requires a positive cost.")
        if type(self.charge_per_component) is not bool:
            raise DecisionError("A paid reroll requires a valid charge policy.")
        if self.select_components_independently and not self.charge_per_component:
            raise DecisionError("Independently selected dice must be charged individually.")
        if self.context_payload is not None and set(self.context_payload).intersection(
            {
                PAID_REROLL_CONTEXT_KEY,
                "roll_id",
                "roll_type",
                "current_values",
                "allowed_selections",
                "max_selected_indices",
                "permission",
            }
        ):
            raise DecisionError("Paid reroll context cannot override its physical roll authority.")

    def cost(self, selected_count: int) -> int:
        return self.cost_per_die * (selected_count if self.charge_per_component else 1)

    @property
    def request_id(self) -> str:
        return (
            f"{self.permission.timing_window}:{self.permission.owning_player_id}:"
            f"{self.roll_id}:paid-reroll"
        )


@dataclass(frozen=True, slots=True)
class _PreparedReroll:
    manager: DiceRollManager
    roll: DiceRollState
    updated_ledgers: list[FactionResourceLedger] | None
    transfer_event: JsonValue


def build_paid_reroll_request(
    *, state: GameState, decisions: DecisionController, offer: PaidReroll
) -> DecisionRequest | None:
    """Build a choice from the physical roll and affordable legal selections."""
    roll, payer, _ = _current_authority(state=state, decisions=decisions, offer=offer)
    return _build_request(
        state=state,
        manager=_manager(state=state, decisions=decisions),
        offer=offer,
        roll=roll,
        offered_balance=payer.total(offer.resource_kind),
    )


def validate_pending_paid_reroll(
    *,
    state: GameState,
    decisions: DecisionController,
    offer: PaidReroll,
    result: DecisionResult,
) -> None:
    """Run before the dispatcher removes the queued request or records the result."""
    _prepare_reroll(
        state=state,
        decisions=decisions,
        offer=offer,
        request=decisions.queue.peek_next(),
        result=result,
    )


def apply_paid_reroll(
    *,
    state: GameState,
    decisions: DecisionController,
    offer: PaidReroll,
    record: DecisionRecord,
) -> DiceRollState:
    """Resolve a recorded choice and commit the two ledger replacements together."""
    if decisions.record_for_result(record.result) != record:
        raise DecisionError("Paid reroll requires a decision record owned by this game.")
    prepared = _prepare_reroll(
        state=state, decisions=decisions, offer=offer, request=record.request, result=record.result
    )
    updated = prepared.manager.resolve_reroll(
        prepared.roll, request=record.request, result=record.result, record_decision=False
    )
    if prepared.updated_ledgers is not None:
        decisions.event_log.append(PAID_REROLL_TRANSFER_EVENT, prepared.transfer_event)
        state.faction_resource_ledgers = prepared.updated_ledgers
    return updated


def _manager(*, state: GameState, decisions: DecisionController) -> DiceRollManager:
    return DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)


def _current_authority(
    *, state: GameState, decisions: DecisionController, offer: PaidReroll
) -> tuple[DiceRollState, FactionResourceLedger, FactionResourceLedger]:
    if state.stage is not GameLifecycleStage.BATTLE or state.current_battle_phase is None:
        raise DecisionError("A paid reroll requires an active battle phase.")
    payer_id = offer.permission.owning_player_id
    recipient_ids = tuple(player_id for player_id in state.player_ids if player_id != payer_id)
    if payer_id not in state.player_ids or len(recipient_ids) != 1:
        raise DecisionError("A paid reroll requires a payer and exactly one opponent.")
    roll = latest_roll_state(decisions=decisions, roll_id=offer.roll_id)
    if roll.original_result.spec.actor_id != (offer.physical_actor_id or payer_id):
        raise DecisionError("The paid reroll requires its authorized physical roll actor.")
    return (
        roll,
        state.faction_resource_ledger_for_player(payer_id),
        state.faction_resource_ledger_for_player(recipient_ids[0]),
    )


def _build_request(
    *,
    state: GameState,
    manager: DiceRollManager,
    offer: PaidReroll,
    roll: DiceRollState,
    offered_balance: int,
) -> DecisionRequest | None:
    try:
        selections = offer.permission.legal_selections_for_state(roll)
    except DiceRollSpecError as exc:
        raise DecisionError(
            "Paid reroll permission no longer applies to the physical roll."
        ) from exc
    affordable = tuple(
        selection for selection in selections if offer.cost(len(selection)) <= offered_balance
    )
    if not affordable:
        return None
    max_selected_indices = None
    if offer.select_components_independently:
        max_selected_indices = min(len(affordable), offered_balance // offer.cost_per_die)
    return manager.build_reroll_request(
        roll,
        request_id=offer.request_id,
        actor_id=offer.permission.owning_player_id,
        max_selected_indices=max_selected_indices,
        permission=replace(
            offer.permission,
            component_selection_policy=RerollComponentSelectionPolicy.COMPONENT_SELECTION,
            allowed_component_selections=affordable,
        ),
        extra_payload={
            **(offer.context_payload or {}),
            PAID_REROLL_CONTEXT_KEY: {
                "resource_kind": offer.resource_kind,
                "cost_per_die": offer.cost_per_die,
                "charge_per_component": offer.charge_per_component,
                "offered_balance": offered_balance,
                "battle_round": state.battle_round,
                "turn_owner_id": state.effective_active_player_id(),
                "phase": state.current_battle_phase.value if state.current_battle_phase else None,
            },
        },
    )


def _offered_balance(
    *,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
) -> int:
    issued: list[JsonValue] = []
    for event in decisions.event_log.newest_first():
        if not isinstance(event.payload, dict):
            continue
        if event.payload.get("request_id") != request.request_id:
            continue
        if event.event_type == "decision_requested":
            issued.append(event.payload)
        if event.event_type in {"dice_reroll_declined", PAID_REROLL_TRANSFER_EVENT}:
            raise DecisionError("This paid reroll choice has already resolved.")
    if issued != [validate_json_value(request.to_payload())]:
        raise DecisionError("The paid reroll differs from its uniquely issued request.")
    request_payload = request.payload
    context = (
        request_payload.get(PAID_REROLL_CONTEXT_KEY) if isinstance(request_payload, dict) else None
    )
    offered = context.get("offered_balance") if isinstance(context, dict) else None
    if type(offered) is not int or offered < 1:
        raise DecisionError("The issued paid reroll has an invalid balance.")
    result.validate_for_request(request)
    return offered


def _prepare_reroll(
    *,
    state: GameState,
    decisions: DecisionController,
    offer: PaidReroll,
    request: DecisionRequest,
    result: DecisionResult,
) -> _PreparedReroll:
    if request.request_id != offer.request_id:
        raise DecisionError("The paid reroll does not match the current occurrence.")
    offered_balance = _offered_balance(decisions=decisions, request=request, result=result)
    roll, payer, recipient = _current_authority(state=state, decisions=decisions, offer=offer)
    manager = _manager(state=state, decisions=decisions)
    if request != _build_request(
        state=state, manager=manager, offer=offer, roll=roll, offered_balance=offered_balance
    ):
        raise DecisionError("The paid reroll is stale or no longer eligible.")
    if offer.select_components_independently:
        manager.validate_reroll_decision(roll, request, result)
    payload = result.payload
    indices = payload.get("selected_indices") if isinstance(payload, dict) else None
    if not isinstance(indices, list):
        raise DecisionError("The paid reroll result has no selected dice.")
    if not indices:
        return _PreparedReroll(
            manager=manager, roll=roll, updated_ledgers=None, transfer_event=None
        )
    source_id = f"{offer.permission.source_id}:{request.request_id}"
    if any(
        transaction.source_id == source_id and transaction.resource_kind == offer.resource_kind
        for ledger in (payer, recipient)
        for transaction in ledger.transactions
    ):
        raise DecisionError("This paid reroll's transfer is already in a resource ledger.")
    amount = offer.cost(len(indices))
    debited, spend = payer.spend(
        battle_round=state.battle_round,
        resource_kind=offer.resource_kind,
        amount=amount,
        source_id=source_id,
    )
    if spend.status is not FactionResourceStatus.APPLIED:
        raise DecisionError("The payer no longer has enough resources for the selected dice.")
    credited, gain = recipient.gain(
        battle_round=state.battle_round,
        resource_kind=offer.resource_kind,
        amount=amount,
        source_id=source_id,
    )
    replacements = {payer.player_id: debited, recipient.player_id: credited}
    return _PreparedReroll(
        manager=manager,
        roll=roll,
        updated_ledgers=[
            replacements[ledger.player_id] for ledger in state.faction_resource_ledgers
        ],
        transfer_event=validate_json_value(
            {
                "request_id": request.request_id,
                "decision_id": result.result_id,
                "roll_id": offer.roll_id,
                "spend": spend.to_payload(),
                "gain": gain.to_payload(),
            }
        ),
    )
