from tests.shared.category_migration.phase17g_runtime_content import _canonical_lifecycle_config


def test_december_advance_registrations_require_owner_and_selection() -> None:
    from dataclasses import replace

    import pytest

    from warhammer40k_core.core.detachment import DetachmentDefinition
    from warhammer40k_core.core.faction import FactionDefinition
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.index import (
        candidate_runtime_content,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_detachments_2026_27,
    )

    catalog = _canonical_lifecycle_config().army_catalog
    assert catalog is not None
    detachment = "tacticus-attack-force"
    disposition = "take-and-hold"
    for faction_id, owner in (
        ("space-marines", "d8243633b2980f5352c25ea29c3088292d9b7d54f8c54276bcfd6ebe977ad23f"),
        ("space-wolves", "5aeb4a6e899319512e7317958b8fad6e56d6b0eef7578a824ed0a752fc88a766"),
        ("black-templars", "1ecb65ff8503eba85290971f5996b1d7efd38ad8060b865b7c94f32d9c0fbfed"),
    ):
        source = "40k-app:v1008:" + owner
        faction = next(
            v for v in faction_detachments_2026_27.faction_rows() if v.faction_id == faction_id
        )
        fact = FactionDefinition(
            faction_id=faction_id,
            name=faction.name,
            faction_keywords=faction.faction_keywords,
            source_ids=faction.source_ids,
        )
        det = DetachmentDefinition(
            detachment_id=detachment,
            name=detachment,
            faction_id=faction_id,
            canonical_detachment_id=detachment,
            detachment_point_cost=1,
            force_disposition_ids=(disposition,),
            rule_source_ids=(source,),
            source_ids=(f"gw-11e-mfm-2026-12:faction:{faction_id}:detachment:{detachment}",),
        )

        def grants(
            row: DetachmentDefinition,
            selected: tuple[str, ...],
            owner_faction: FactionDefinition = fact,
        ) -> list[str]:
            configured = replace(
                catalog,
                factions=(*catalog.factions, owner_faction),
                detachments=(*catalog.detachments, row),
            )
            parts = candidate_runtime_content(
                catalog=configured,
                selected_detachment_ids=selected,
                selected_datasheet_ids=(),
                rules_overlay_ids=(),
                contributions=(),
            )
            return [
                b.source_id
                for p in parts["contributions"]
                for b in p.battle_formation_hook_bindings
            ]

        assert not grants(det, ())
        assert not grants(replace(det, rule_source_ids=()), (detachment,))
        assert grants(det, (detachment,)) == [source]
        for changed in (
            replace(det, source_ids=("wrong-source",)),
            replace(det, canonical_detachment_id="different"),
            replace(det, detachment_point_cost=2),
            replace(det, force_disposition_ids=("disruption",)),
        ):
            with pytest.raises(GameLifecycleError, match="December Advance"):
                grants(changed, (detachment,))
