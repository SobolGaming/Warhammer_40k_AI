"""Route a selected-unit grant's fixed self-inflicted mortal wound once, before attacks."""

from typing import TYPE_CHECKING

from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.fight_unit_selected_hooks import FightUnitSelectedGrant

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_destruction_routing import (
    continue_rule_mortal_wound_application,
    queue_rule_mortal_wound_request,
    resolve_rule_mortal_wound_decision,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationContext,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.shooting_unit_selected_hooks import ShootingUnitSelectedGrant

SELF_WOUND = "selection_self_mortal_wound"


def costs_wound(grant: ShootingUnitSelectedGrant | FightUnitSelectedGrant) -> bool:
    return isinstance(grant.replay_payload, dict) and SELF_WOUND in grant.replay_payload


def pay_wound(
    state: GameState,
    decisions: DecisionController,
    result: DecisionResult,
    unit_id: str,
    phase: BattlePhase,
    grant: ShootingUnitSelectedGrant | FightUnitSelectedGrant,
) -> LifecycleStatus | None:
    # Both selection paths have just matched the complete grant against its live provider.
    payload = grant.replay_payload
    if result.actor_id is None:
        raise GameLifecycleError("An ability payment requires its selecting player.")
    if not isinstance(payload, dict) or not isinstance(bearer := payload.get(SELF_WOUND), str):
        raise GameLifecycleError("The selected grant requires a mortal wound source.")
    progress = MortalWoundApplicationProgress.start(
        application_id=f"{result.result_id}:{grant.hook_id}:mortal-wound",
        source_rule_id=grant.source_id,
        source_context={
            "source_kind": grant.hook_id,
            "source_model_instance_id": bearer,
            "selection_result_id": result.result_id,
            "continuation": "phase",
        },
        target_unit_instance_id=unit_id,
        defender_player_id=result.actor_id,
        mortal_wounds=1,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=result.actor_id,
            source_rules_unit_instance_id=unit_id,
            source_model_instance_id=bearer,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=phase,
            source_step=grant.hook_id,
        ),
    )
    routed = continue_rule_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=DiceRollManager(state.private_rng_seed, event_log=decisions.event_log),
    )
    return _wait(state, decisions, routed)


def continue_payment(context: MortalWoundFeelNoPainContinuationContext) -> LifecycleStatus | None:
    routed = resolve_rule_mortal_wound_decision(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        next_request_id=context.state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    return _wait(context.state, context.decisions, routed)


def _wait(
    state: GameState, decisions: DecisionController, routed: MortalWoundRoutingResult
) -> LifecycleStatus | None:
    if routed.request is None:
        return None
    queue_rule_mortal_wound_request(decisions, routed.request)
    return LifecycleStatus.waiting_for_decision(
        stage=state.stage, decision_request=routed.request, payload={"source_kind": SELF_WOUND}
    )
