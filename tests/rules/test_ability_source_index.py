"""The indexed ability reader must retain the original source-mirror identity."""

import pytest

from tests.support.selected_source_index_fixtures import SMALL_DATASHEET_ID, SmallSourceIndex
from tests.support.selected_source_index_fixtures import (
    small_selected_source_index as small_selected_source_index,
)
from warhammer40k_core.rules.wahapedia_datasheet_ability_bridge import (
    WahapediaDatasheetAbilityBridgeError,
    bridge_datasheet_abilities,
)


def test_indexed_abilities_preserve_source_rows_and_reject_other_sheets(
    small_selected_source_index: SmallSourceIndex,
) -> None:
    case = small_selected_source_index
    ids = (SMALL_DATASHEET_ID,)
    expected = bridge_datasheet_abilities(source_artifacts=case.artifacts(), datasheet_ids=ids)
    assert tuple(row.source_row_id for row in expected) == ("test-aspect-warriors:2",)
    assert bridge_datasheet_abilities(source_artifacts=case.load(), datasheet_ids=ids) == expected
    with pytest.raises(WahapediaDatasheetAbilityBridgeError, match="does not match selected"):
        bridge_datasheet_abilities(source_artifacts=case.load(), datasheet_ids=("another",))
