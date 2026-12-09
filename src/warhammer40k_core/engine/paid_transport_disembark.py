"""Recorded one-passenger disembark permissions bought with a Stratagem."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.transport_disembark_state import (
    TransportRestrictionOverride,
    TransportRestrictionOverrideKind,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems import StratagemEligibilityContext, StratagemUseRecord

PAID_DISEMBARK_KEY = "paid_transport_disembark"
PAID_DISEMBARK_ABILITY = "paid_transport_disembark"
AFTER_SOURCE_DISEMBARK_STEP = "after_source_disembark"


@dataclass(frozen=True, slots=True)
class PaidDisembarkProfile:
    cargo_keyword: str
    wholly_within_inches: int | None
    surge_bonus_inches: int | None

    def placement_overrides(self, source_rule_id: str) -> tuple[TransportRestrictionOverride, ...]:
        if self.wholly_within_inches is None:
            return ()
        return (
            TransportRestrictionOverride(
                override_kind=TransportRestrictionOverrideKind.ALLOW_ENGAGED_DISEMBARK_PLACEMENT,
                source_rule_id=source_rule_id,
                wholly_within_inches=self.wholly_within_inches,
            ),
        )


def paid_disembark_profile(effect_payload: JsonValue) -> PaidDisembarkProfile | None:
    if not isinstance(effect_payload, dict) or PAID_DISEMBARK_KEY not in effect_payload:
        return None
    profile = effect_payload[PAID_DISEMBARK_KEY]
    if not isinstance(profile, dict) or type(keyword := profile.get("cargo_keyword")) is not str:
        raise GameLifecycleError("Paid Disembark requires a source cargo keyword.")
    within = profile.get("wholly_within_inches")
    surge = profile.get("surge_bonus_inches")
    if (within is None) == (surge is None):
        raise GameLifecycleError("Paid Disembark requires one placement or Surge permission.")
    if within is not None and (type(within) is not int or within < 1):
        raise GameLifecycleError("Paid Disembark range must be positive.")
    if surge is not None and (type(surge) is not int or surge < 0):
        raise GameLifecycleError("Paid Disembark Surge bonus must be nonnegative.")
    return PaidDisembarkProfile(keyword, within, surge)


def paid_disembark_unavailable_reason(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    effect_payload: JsonValue,
    transport_id: str | None,
) -> str | None:
    profile = paid_disembark_profile(effect_payload)
    if profile is None:
        return None

    from warhammer40k_core.engine.battlefield_presence import rules_unit_has_placed_alive_model
    from warhammer40k_core.engine.reactive_transport_disembark import eligible_reactive_cargo
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.transport_cargo_membership import transport_cargo_for_phase

    if transport_id is None:
        return "missing_paid_disembark_transport"
    cargo = state.transport_cargo_state_for_transport(transport_id)
    if cargo is None or cargo.player_id != context.player_id:
        return "missing_paid_disembark_transport"
    transport = rules_unit_view_by_id(state=state, unit_instance_id=transport_id)
    if not rules_unit_has_placed_alive_model(state=state, rules_unit=transport):
        return "paid_disembark_transport_not_alive_on_battlefield"
    phase_cargo = transport_cargo_for_phase(
        state=state,
        cargo=cargo,
        phase=context.phase,
        active_player_id=context.active_player_id,
        battle_round=context.battle_round,
    )
    if not eligible_reactive_cargo(
        state, phase_cargo, profile.cargo_keyword, require_phase_start=True
    ):
        return "paid_disembark_has_no_eligible_passengers"
    return None


def request_paid_disembark_surge(
    *,
    state: GameState,
    decisions: DecisionController,
    use: StratagemUseRecord,
    unit_id: str,
    disembark_event_id: str,
    bonus_inches: int,
) -> None:
    from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
    from warhammer40k_core.core.ruleset_descriptor import MovementMode
    from warhammer40k_core.engine.dice import DiceRollManager
    from warhammer40k_core.engine.reaction_windows import (
        ReactionWindow as TriggeredReactionWindow,
    )
    from warhammer40k_core.engine.reaction_windows import ReactionWindowKind
    from warhammer40k_core.engine.surge_movement import surge_ineligibility
    from warhammer40k_core.engine.triggered_movement import (
        TriggeredMovementDescriptor,
        TriggeredMovementEligibleUnit,
        TriggeredMovementKind,
    )
    from warhammer40k_core.engine.triggered_movement_selection import (
        triggered_movement_unit_selection_request,
    )

    if surge_ineligibility(state, unit_id, granted_after_setup_event_id=disembark_event_id):
        return
    roll = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log).roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason=f"Surge distance after Disembark {disembark_event_id}",
            roll_type="paid_disembark_surge_distance",
            actor_id=use.player_id,
        )
    )
    descriptor = TriggeredMovementDescriptor(
        movement_kind=TriggeredMovementKind.SURGE,
        source_rule_id=use.source_id,
        trigger_timing=TriggeredReactionWindow(
            phase=BattlePhase.SHOOTING,
            window_kind=ReactionWindowKind.RULE_TRIGGER,
            source_step=AFTER_SOURCE_DISEMBARK_STEP,
            source_event_id=disembark_event_id,
        ),
        max_distance_inches=float(roll.current_total + bonus_inches),
        movement_mode=MovementMode.NORMAL,
        allow_battle_shocked=False,
        allow_within_engagement_range=False,
        one_per_phase=True,
        optional=True,
    )
    request = triggered_movement_unit_selection_request(
        state=state,
        decisions=decisions,
        player_id=use.player_id,
        descriptor=descriptor,
        eligible_units=(
            TriggeredMovementEligibleUnit(
                unit_instance_id=unit_id,
                hook_id=f"{use.source_id}:disembark-surge",
                source_id=use.source_id,
                replay_payload={
                    "stratagem_use_id": use.use_id,
                    "distance_roll": validate_json_value(roll.to_payload()),
                },
            ),
        ),
    )
    decisions.request_decision(request)
