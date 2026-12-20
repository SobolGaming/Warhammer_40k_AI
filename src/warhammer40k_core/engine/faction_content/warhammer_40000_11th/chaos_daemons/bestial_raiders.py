"""Narrow scratch support for setup-declared Strategic Reserves."""

from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.reserve_setup_timing import SetupTiming
from warhammer40k_core.engine.reserves import ReserveKind, ReserveOrigin, ReserveState
from warhammer40k_core.engine.rules_units import RulesUnitView
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import shadow_legion_allies_v1008

_SHEET = "csm-v1008:fellgor-beastmen"
_RULE = _SHEET + ":bestial-raiders"
_SOURCE = "40k-app:v1008:chaos-space-marines:fellgor-beastmen"


def timing_carrier(unit: UnitInstance) -> bool:
    return unit.datasheet_id == _SHEET


def setup_timing(
    *,
    reserve: ReserveState,
    unit: RulesUnitView,
    battle_round: int,
    active_player_id: str | None,
    phase: BattlePhase | None,
) -> SetupTiming | None:
    """Derive both clauses independently. This output cannot authorize an arrival."""
    if reserve.reserve_kind is not ReserveKind.STRATEGIC_RESERVES or not reserve.is_unarrived:
        return None
    matches = tuple(c.unit for c in unit.living_components if c.unit.datasheet_id == _SHEET)
    if not matches:
        return None
    if (
        len(matches) != 1
        or reserve.unit_instance_id != unit.unit_instance_id
        or reserve.player_id != unit.owner_player_id
    ):
        raise GameLifecycleError("Bestial Raiders requires one matching reserve owner.")
    if (
        type(battle_round) is not int
        or battle_round < 1
        or (phase is not None and type(phase) is not BattlePhase)
    ):
        raise GameLifecycleError("Invalid actual reserve clock.")
    (carrier,) = matches
    (source,) = tuple(
        a
        for c in shadow_legion_allies_v1008.assemblies().allies
        if c.sheet.datasheet_id == _SHEET
        for a in c.sheet.abilities
        if a.ability_id == _RULE and a.source_id == _SOURCE
    )
    if tuple(a for a in carrier.datasheet_abilities if a.ability_id == _RULE) != (source,):
        raise GameLifecycleError("Bestial Raiders source drift.")
    starting = (
        reserve.reserve_origin is ReserveOrigin.DECLARE_BATTLE_FORMATIONS
        and reserve.declared_during_step == "declare_battle_formations"
        and reserve.entered_reserves_battle_round is None
    )
    return SetupTiming(
        _SOURCE,
        _RULE,
        carrier.unit_instance_id,
        battle_round + 1,
        starting
        and phase is BattlePhase.MOVEMENT
        and active_player_id == reserve.player_id
        and battle_round <= 3,
    )
