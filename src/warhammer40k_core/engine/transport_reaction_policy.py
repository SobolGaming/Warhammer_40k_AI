"""Transport reactions admitted by the applicable source package."""

from dataclasses import dataclass

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import RulesUnitView
from warhammer40k_core.engine.transports import DisembarkModeKind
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


def advance_disembark_source(transport: RulesUnitView) -> str | None:
    """Resolve an exact datasheet grant, including the physical Transport owner."""
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_rhino_v1008 as ec

    for component in transport.living_components:
        if (
            component.unit.datasheet_id == ec.RHINO
            and ec.advance_disembark_grant() in component.unit.datasheet_abilities
        ):
            return ec.SOURCE
    return None


def admits_advance_disembark(source_id: str) -> bool:
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_rhino_v1008 as ec

    return source_id == ec.SOURCE
