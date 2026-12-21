from pathlib import Path

from tools import ability_support_sources as selected
from tools.generate_ability_support_matrix import DEFAULT_SOURCE_JSON_DIR

from warhammer40k_core.rules.selected_source_index import SourceIndexError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_foot_warlock_v1008 as warlock,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import daemons_native_2026_11
from warhammer40k_core.rules.wahapedia_bridge_rows import bridge_rows_by_table


def test_selected_source_updates_only_two_pinned_foot_warlock_rows() -> None:
    source_dir = DEFAULT_SOURCE_JSON_DIR
    artifacts = selected.load_before_daemons_native_sources(source_dir)
    base = daemons_native_2026_11.apply_current_daemons(artifacts)
    before = bridge_rows_by_table(base, error_type=SourceIndexError)
    after = bridge_rows_by_table(
        selected.load_ability_support_sources(source_dir), error_type=SourceIndexError
    )
    assert before.keys() == after.keys()
    assert (
        Path(warlock.__file__).parent / warlock.ARTIFACT_NAME
    ) in selected.ability_support_index_inputs(source_dir)
    for name, rows in before.items():
        updated = after[name]
        if name != "Datasheets_abilities":
            assert rows == updated
            continue
        assert len(rows) == len(updated)
        assert rows[:1480] == updated[:1480]
        assert rows[1482:] == updated[1482:]
        for i, row_id, expected_name in (
            (1480, "000000585:3", "Runes of Fortune (Psychic)"),
            (1481, "000000585:4", "Psychic Communion (Psychic)"),
        ):
            old, new = rows[i], updated[i]
            assert old.source_row_id == new.source_row_id == row_id
            assert old.stable_source_id() == new.stable_source_id()
            assert old.source_row_number == new.source_row_number
            assert tuple(f for f in old.text_fields if f.column_name == "name") == tuple(
                f for f in new.text_fields if f.column_name == "name"
            )
            assert next(f.normalized_text for f in new.text_fields if f.column_name == "name") == (
                expected_name
            )
            if i == 1480:
                assert "subtract 2 from the Charge roll" in next(
                    f.normalized_text for f in old.text_fields if f.column_name == "description"
                )
                assert "subtract 1 from the Charge roll" in next(
                    f.normalized_text for f in new.text_fields if f.column_name == "description"
                )
