from tests.shared.category_migration.phase17g_runtime_content import (
    RulesetDescriptor,
    RuntimeContentActivation,
    _canonical_lifecycle_config,
    load_runtime_content_contributions,
    runtime_content_manifest_for_ruleset,
)


def test_ordo_malleus_loads_attack_permissions_from_selected_content() -> None:
    _check_selected("imperial-agents", "ordo-malleus-daemon-hunters", 2)


def test_hearthguard_loads_only_for_selected_covenant() -> None:
    _check_selected("leagues-of-votann", "hearthguard-covenant", 1)


def _check_selected(faction: str, detachment: str, count: int) -> None:
    config = _canonical_lifecycle_config()
    manifest = runtime_content_manifest_for_ruleset(
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh(), config=config
    )
    for selected in (False, True):
        act = RuntimeContentActivation(
            selected_faction_ids=(faction,),
            selected_detachment_ids=(detachment,) if selected else (),
            selected_enhancement_ids=(),
            selected_stratagem_ids=(),
            selected_datasheet_ids=(),
            selected_wargear_ids=(),
            selected_weapon_profile_ids=(),
            selected_weapon_keywords=(),
            loaded_unit_instance_ids=(),
        )
        parts = load_runtime_content_contributions(
            activation=manifest.resolve_activation(act), manifest=manifest
        )
        bindings = [
            b
            for p in parts
            for b in p.attack_reroll_permission_bindings
            if b.source_id == f"phase17e:{faction}:{detachment}:rule"
        ]
        assert len(bindings) == (count if selected else 0)


def test_december_attack_registrations_require_owner_and_selection() -> None:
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
    for faction_id, detachment, disposition, owner in (
        (
            "space-marines",
            "ironclad-champions",
            "priority-assets",
            "489acbc1d06939ca203b83393ca5e184d17610028b7cc5e760814797f36672a8",
        ),
        (
            "adeptus-custodes",
            "honoured-companions",
            "take-and-hold",
            "8077c67c8537e35113e2e8a021a07657dee63dd9f11e26894b289ba8b3344af5",
        ),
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
                for b in p.attack_reroll_permission_bindings
            ]

        assert not grants(det, ())
        assert not grants(replace(det, rule_source_ids=()), (detachment,))
        assert grants(det, (detachment,)) == [source]
        for changed in (
            replace(det, source_ids=("wrong-source",)),
            replace(det, canonical_detachment_id="different"),
            replace(det, detachment_point_cost=2),
        ):
            with pytest.raises(GameLifecycleError, match="December attack reroll"):
                grants(changed, (detachment,))
