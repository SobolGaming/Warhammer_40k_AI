"""An unused but loaded datasheet cannot register phase-start or phase-end gains."""

import pytest

from tests.support.section02_fixtures import LORD_EXULTANT, RANGERS, Section02Definitions
from tests.support.section07_fixtures import boundary_state
from tests.support.section08_contracts import command_session
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.ability_catalog import catalog_ability_records_from_catalog
from warhammer40k_core.engine.catalog_command_point_runtime import CatalogCommandPointRuntime


@pytest.mark.parametrize(("sheet", "count"), [(LORD_EXULTANT, 2), (RANGERS, 0)])
def test_cp_registers_only_for_materialized_sources(
    section08_definitions: Section02Definitions, sheet: str, count: int
) -> None:
    state = boundary_state(section08_definitions, datasheet_id=sheet)
    session = command_session(
        section08_definitions,
        state,
        ("At the start of your Command phase", "At the end of your Command phase"),
    )
    catalog = session.lifecycle.config.army_catalog
    assert catalog is not None
    records = tuple(
        record
        for record in catalog_ability_records_from_catalog(catalog)
        if record.definition.source_id.startswith("constructed:section08:")
    )
    assert len(records) == 2
    runtime = CatalogCommandPointRuntime(
        {
            "owner": AbilityCatalogIndex.from_records(records),
            "opponent": AbilityCatalogIndex.from_records(()),
        },
        tuple(state.army_definitions),
    )
    assert len(runtime.event_handler_bindings()) == count
    assert len(runtime.event_subscriptions()) == count
