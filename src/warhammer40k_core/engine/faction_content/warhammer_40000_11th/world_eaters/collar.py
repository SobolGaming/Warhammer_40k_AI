"""Resolve the December allied wargear record on its current physical bearer."""

from functools import cache

from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.ability_catalog import catalog_ability_records_from_catalog
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.catalog_rule_consumption import catalog_feel_no_pain_bindings
from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import RulesUnitView
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_daemonkin_v1008 as pact,
)

DETACHMENT = pact.DETACHMENT
_SHEET = "000004108"
_GEAR = _SHEET + ":collar-of-khorne"


@cache
def _binding(package_id: str) -> tuple[DatasheetDefinition, AbilityCatalogIndex]:
    for name in ("berzerkers", "vehicle-zerkers"):
        catalog, _ = mfm_2026_12.roster_catalog(name, detachment_id=DETACHMENT)
        if catalog.source_package_id == package_id:
            (record,) = (
                item
                for item in catalog_ability_records_from_catalog(catalog)
                if item.datasheet_id == _SHEET
                and item.wargear_id == _GEAR
                and item.definition.ability_id == _GEAR
            )
            return catalog.datasheet_by_id(_SHEET), AbilityCatalogIndex.from_records((record,))
    raise GameLifecycleError("Unreviewed December allied wargear package.")


def damage_source(state: GameState, view: RulesUnitView, model_id: str) -> FeelNoPainSource | None:
    unit = view.component_unit_for_model(model_id)
    if unit.datasheet_id != _SHEET or not unit.own_model_by_id(model_id).is_alive:
        return None
    army = state.army_definition_for_player(view.owner_player_id)
    if army is None:
        raise GameLifecycleError("Allied wargear requires a mustered owner.")
    sheet, index = _binding(army.source_package_id)
    if unit.datasheet_source_ids != sheet.source_ids or unit.datasheet_abilities != sheet.abilities:
        raise GameLifecycleError("December allied wargear source drift.")
    if model_id not in active_ability_model_ids_for_unit(state=state, unit=unit):
        return None
    for bearer, grant in catalog_feel_no_pain_bindings(
        ability_index=index, unit=unit, current_model_instance_ids=(model_id,)
    ):
        if bearer == model_id:
            if grant in state.feel_no_pain_sources_for_model(model_instance_id=model_id):
                return None
            return grant
    return None
