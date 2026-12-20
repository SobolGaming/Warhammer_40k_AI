"""December registration for Harmonic Alignment, faction pack page 92."""

from warhammer40k_core.engine.command_bodyguard_revival import CommandBodyguardRevival
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

DATASHEET = "000001589"
ABILITY = DATASHEET + ":harmonic-alignment"
SOURCE = f"40k-app:v1008:chaos-daemons:infernal-enrapturess:{ABILITY}"


def runtime_contribution() -> RuntimeContentContribution:
    provider = CommandBodyguardRevival(SOURCE)
    return RuntimeContentContribution(
        contribution_id=SOURCE,
        event_subscriptions=(
            RuntimeContentEventSubscription(
                subscription_id=ABILITY,
                source_rule_id=SOURCE,
                trigger_kind=TimingTriggerKind.DURING_PHASE,
                handler_id=ABILITY,
                filters={"phase": BattlePhase.COMMAND.value},
            ),
        ),
        event_handler_bindings=(
            RuntimeContentEventHandlerBinding(
                handler_id=ABILITY,
                handler=provider.direct_dispatch,
                candidate_handler=provider.candidates,
            ),
        ),
    )
