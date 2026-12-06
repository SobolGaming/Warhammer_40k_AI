from __future__ import annotations

import pytest

from tests.factions.emperors_children.mercurial_coterie_v995 import (
    COTERIE,
    MERCURIAL,
    mercurial_coterie_config,
)
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.runtime_modifiers import UnitCharacteristicModifierContext
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10


@pytest.mark.parametrize(
    ("index", "detachment", "disposition", "dp"),
    [(0, MERCURIAL, "reconnaissance", 2), (1, COTERIE, "priority-assets", 3)],
)
def test_strike_force_passes_october_mfm_muster(
    index: int, detachment: str, disposition: str, dp: int
) -> None:
    config = mercurial_coterie_config()
    catalog = config.army_catalog
    assert catalog is not None
    request = config.army_muster_requests[index]
    army = muster_army(catalog=catalog, request=request, model_geometries=config.model_geometries)
    assert army.detachment_selection.detachment_ids == (detachment,)
    assert army.force_disposition_id == disposition
    assert (
        next(
            row.detachment_point_cost
            for row in catalog.detachments
            if row.detachment_id == detachment
        )
        == dp
    )
    assert (
        calculate_mfm_army_points(
            catalog=catalog, request=request, source_package=mfm_2026_10.source_package()
        ).total_points
        == 2000
    )
    assert army.warlord_selection is not None
    assert army.warlord_selection.unit_selection_id == "fulgrim"
    assert sum(unit.datasheet_id == "000004088" for unit in army.units) == 2


@pytest.mark.parametrize(
    ("detachment", "stratagem", "phase", "window", "cost"),
    [
        (MERCURIAL, "000009999002", BattlePhase.FIGHT, TimingTriggerKind.DURING_PHASE, 1),
        (
            MERCURIAL,
            "000009999003",
            BattlePhase.FIGHT,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            2,
        ),
        (MERCURIAL, "000009999004", BattlePhase.MOVEMENT, TimingTriggerKind.START_PHASE, 1),
        (MERCURIAL, "000009999004", BattlePhase.MOVEMENT, TimingTriggerKind.DURING_PHASE, 1),
        (
            MERCURIAL,
            "000009999006",
            BattlePhase.SHOOTING,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
        (COTERIE, "000010015005", BattlePhase.FIGHT, TimingTriggerKind.DURING_PHASE, 1),
        (
            COTERIE,
            "000010015007",
            BattlePhase.SHOOTING,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
        (
            COTERIE,
            "000010015007",
            BattlePhase.FIGHT,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
    ],
)
def test_active_stratagem_variants_load_at_the_printed_timing(
    detachment: str,
    stratagem: str,
    phase: BattlePhase,
    window: TimingTriggerKind,
    cost: int,
    wave2_runtime: tuple[GameState, RuntimeContentBundle],
) -> None:
    state, runtime = wave2_runtime
    (army,) = (
        army
        for army in state.army_definitions
        if detachment in army.detachment_selection.detachment_ids
    )
    (record,) = (
        record
        for record in runtime.stratagem_indexes_by_player_id[army.player_id].records_for(window)
        if record.definition.stratagem_id == stratagem and record.definition.timing.phase is phase
    )
    assert record.definition.command_point_cost == cost
    assert record.definition.target_spec.required_faction_keywords == ("EMPEROR'S CHILDREN",)


@pytest.fixture(scope="module")
def wave2_runtime() -> tuple[GameState, RuntimeContentBundle]:
    config = mercurial_coterie_config()
    state = GameState.from_config(config)
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    for army in armies:
        state.record_army_definition(army)
    return state, build_runtime_content_bundle_for_armies(config=config, armies=armies)


@pytest.mark.parametrize(
    ("noise_unit", "operand"), [("noise-marines-1", -1), ("noise-marines-2", 0)]
)
def test_dark_glory_leadership_stays_with_the_assigned_leader(
    noise_unit: str, operand: int, wave2_runtime: tuple[GameState, RuntimeContentBundle]
) -> None:
    state, runtime = wave2_runtime
    army = state.army_definition_for_player("player-b")
    assert army is not None
    group = next(
        group
        for group in army.attached_units
        if group.bodyguard_unit_instance_id == f"{army.army_id}:{noise_unit}"
    )
    modifiers = runtime.runtime_modifier_registry.unit_characteristic_operations(
        UnitCharacteristicModifierContext(
            state=state,
            unit_instance_id=group.attached_unit_instance_id,
            characteristic=Characteristic.LEADERSHIP,
            base_value=6,
            current_value=6,
        )
    )
    assert sum(int(modifier.operand) for modifier in modifiers) == operand
