from __future__ import annotations

from typing import TYPE_CHECKING, Literal, overload

from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.transport_disembark_permissions import (
    matching_disembark_permission,
    transport_disembark_permission_effect,
)
from warhammer40k_core.engine.transport_disembark_state import (
    TransportRestrictionOverride,
    TransportRestrictionOverrideKind,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


ASSAULT_DISEMBARK_PERMISSION_EFFECT_KIND = "assault_disembark_permission"


def assault_disembark_permission_effect(
    *,
    effect_id: str,
    source_rule_id: str,
    owner_player_id: str,
    transport_unit_instance_id: str,
    eligible_rules_unit_instance_ids: tuple[str, ...],
    started_battle_round: int,
    expiration: EffectExpiration,
    started_phase: BattlePhaseKind | None = None,
    requires_transport_normal_move: bool = False,
    grants_rapid_disembark_charge: bool = False,
) -> PersistingEffect:
    return transport_disembark_permission_effect(
        effect_kind=ASSAULT_DISEMBARK_PERMISSION_EFFECT_KIND,
        effect_id=effect_id,
        source_rule_id=source_rule_id,
        owner_player_id=owner_player_id,
        transport_unit_instance_id=transport_unit_instance_id,
        eligible_rules_unit_instance_ids=eligible_rules_unit_instance_ids,
        started_battle_round=started_battle_round,
        started_phase=started_phase,
        expiration=expiration,
        requires_transport_normal_move=requires_transport_normal_move,
        grants_rapid_disembark_charge=grants_rapid_disembark_charge,
    )


_Overrides = tuple[TransportRestrictionOverride, ...]


@overload
def assault_disembark_restriction_overrides(
    *,
    state: GameState,
    player_id: str,
    battle_round: int,
    rules_unit_instance_id: str,
    transport_unit_instance_id: str,
    only_grants_rapid_disembark_charge: bool = False,
    include_rapid_charge: Literal[False] = False,
) -> _Overrides: ...


@overload
def assault_disembark_restriction_overrides(
    *,
    state: GameState,
    player_id: str,
    battle_round: int,
    rules_unit_instance_id: str,
    transport_unit_instance_id: str,
    include_rapid_charge: Literal[True],
) -> tuple[_Overrides, _Overrides]: ...


def assault_disembark_restriction_overrides(
    *,
    state: GameState,
    player_id: str,
    battle_round: int,
    rules_unit_instance_id: str,
    transport_unit_instance_id: str,
    only_grants_rapid_disembark_charge: bool = False,
    include_rapid_charge: bool = False,
) -> _Overrides | tuple[_Overrides, _Overrides]:
    """Read one permitting source, optionally projecting both candidate modes."""
    permission = matching_disembark_permission(
        state=state,
        effect_kind=ASSAULT_DISEMBARK_PERMISSION_EFFECT_KIND,
        override_kind=TransportRestrictionOverrideKind.ALLOW_ASSAULT_DISEMBARK,
        player_id=player_id,
        battle_round=battle_round,
        rules_unit_instance_id=rules_unit_instance_id,
        transport_unit_instance_id=transport_unit_instance_id,
        label="Assault Disembark",
        only_grants_rapid_disembark_charge=only_grants_rapid_disembark_charge,
    )
    if permission is None:
        return ((), ()) if include_rapid_charge else ()
    override, grants_rapid_charge = permission
    overrides = (override,)
    if include_rapid_charge:
        return overrides, (overrides if grants_rapid_charge else ())
    return overrides


__all__ = (
    "ASSAULT_DISEMBARK_PERMISSION_EFFECT_KIND",
    "assault_disembark_permission_effect",
    "assault_disembark_restriction_overrides",
)
