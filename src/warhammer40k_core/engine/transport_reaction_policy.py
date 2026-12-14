"""Transport reactions admitted by the applicable source package."""

from collections.abc import Callable
from dataclasses import dataclass

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import RulesUnitView
from warhammer40k_core.engine.transport_disembark_state import (
    DisembarkModeKind,
    TransportMovementStatus,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_rhino_v1008
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as legacy,
)


@dataclass(frozen=True, slots=True)
class TransportReaction:
    source_id: str
    actions: frozenset[str]
    distance_inches: float
    modes: tuple[DisembarkModeKind, ...]
    descriptor: DatasheetAbilityDescriptor | None = None


_REACTIONS = (
    TransportReaction(
        legacy.MEET_ANY_CHALLENGE_SOURCE_ID,
        legacy.MEET_ANY_CHALLENGE_TRIGGER_ACTIONS,
        legacy.MEET_ANY_CHALLENGE_RANGE_INCHES,
        (DisembarkModeKind.TACTICAL_DISEMBARK, DisembarkModeKind.COMBAT_DISEMBARK),
    ),
    TransportReaction(
        december.RHINO_SOURCE,
        december.MEET_ANY_CHALLENGE_TRIGGER_ACTIONS,
        december.MEET_ANY_CHALLENGE_RANGE_INCHES,
        (DisembarkModeKind.RAPID_DISEMBARK,),
        december.MEET_ANY_CHALLENGE,
    ),
)


def transport_reaction(transport: RulesUnitView) -> TransportReaction | None:
    matches = [
        policy
        for policy in _REACTIONS
        for component in transport.living_components
        for grant in component.unit.datasheet_abilities
        if grant.source_id == policy.source_id
        and (policy.descriptor is None or grant == policy.descriptor)
    ]
    if len(matches) > 1:
        raise GameLifecycleError("Ambiguous transport reaction grants.")
    return matches[0] if matches else None


def admits_reactive_rapid(source_id: str) -> bool:
    return any(
        policy.source_id == source_id and policy.modes == (DisembarkModeKind.RAPID_DISEMBARK,)
        for policy in _REACTIONS
    )


@dataclass(frozen=True, slots=True)
class RapidMovementGrant:
    """Source-backed exception to ordinary Rapid Disembark that counts as a Normal Move."""

    source_id: str
    datasheet_id: str
    status: TransportMovementStatus
    descriptor: Callable[[], DatasheetAbilityDescriptor]


_RAPID_MOVEMENT_GRANTS = (
    RapidMovementGrant(
        ec_rhino_v1008.SOURCE,
        ec_rhino_v1008.RHINO,
        TransportMovementStatus.ADVANCE,
        ec_rhino_v1008.advance_disembark_grant,
    ),
)


def rapid_movement_grant(source_id: str) -> RapidMovementGrant | None:
    return next((g for g in _RAPID_MOVEMENT_GRANTS if g.source_id == source_id), None)


def transport_rapid_movement_grant(
    transport: RulesUnitView, status: TransportMovementStatus
) -> RapidMovementGrant | None:
    matches = [
        grant
        for grant in _RAPID_MOVEMENT_GRANTS
        if grant.status is status
        for component in transport.living_components
        if component.unit.datasheet_id == grant.datasheet_id
        and grant.descriptor() in component.unit.datasheet_abilities
    ]
    if len(matches) > 1:
        raise GameLifecycleError("Ambiguous Rapid Disembark movement grants.")
    return matches[0] if matches else None
