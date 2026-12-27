"""Ordinary December configuration and lifecycle checks."""

from __future__ import annotations

from dataclasses import replace

import pytest

from warhammer40k_core.adapters.capability_manifest_runtime import (
    validate_selected_ability_runtime_evidence,
)
from warhammer40k_core.core.datasheet import CatalogAbilitySupport
from warhammer40k_core.core.ruleset_descriptor import (
    RulesetDescriptor,
)
from warhammer40k_core.engine.ability_coverage import (
    AbilityCoverageSupportStage,
    ability_coverage_row_for_descriptor,
)
from warhammer40k_core.engine.event_log import EventRecord
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
from warhammer40k_core.engine.faction_content.runtime_evidence import (
    RuntimeEvidenceProvider,
    active_runtime_evidence_inventory,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LAYOUT = "take-and-hold-vs-purge-the-foe-layout-1"


def december_config() -> GameConfig:
    config, _ = december_config_with_cavalry()
    return config


def december_config_with_cavalry() -> tuple[GameConfig, PlayerArmyList]:
    mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
    cavalry = current_tournament_muster(
        "cavalcade-shadow-bloodthirster", army_id="cav", player_id="player-b"
    )
    assert set(cavalry.model_geometries) <= set(mash.model_geometries)
    mash_by_id = {sheet.datasheet_id: sheet for sheet in mash.catalog.datasheets}
    assert all(
        sheet.datasheet_id in mash_by_id and mash_by_id[sheet.datasheet_id] == sheet
        for sheet in cavalry.catalog.datasheets
    )
    # A session requires both requests to use the same catalog. Monster Mash is the superset.
    roster = player_army_list_from_json_bytes(prices.roster_bytes("cavalcade-shadow-bloodthirster"))
    request = army_muster_request_from_player_army_list(
        catalog=mash.catalog,
        army_list=roster,
        army_id="cav",
        player_id="player-b",
    )
    config = GameConfig(
        game_id="daemons-december",
        private_rng_seed="a1" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        army_catalog=mash.catalog,
        army_muster_requests=(mash.request, request),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=mash.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=mash.mission_pack,
            mission_pool_entry_id=f"mission-{LAYOUT}",
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id=mash.request.force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=cavalry.request.force_disposition_id,
        ),
    )
    return config, roster


def events(life: GameLifecycle, kind: str) -> tuple[EventRecord, ...]:
    return tuple(e for e in life.decision_controller.event_log.records if e.event_type == kind)


def exact_restore(life: GameLifecycle) -> GameLifecycle:
    checkpoint = life.to_payload()
    restored = GameLifecycle.from_payload(checkpoint)
    assert restored.to_payload() == checkpoint
    return restored


def assert_aura_consumer(
    config: GameConfig,
    bundle: RuntimeContentBundle,
    *,
    datasheet_id: str,
    source: str,
    category: str,
    provider: RuntimeEvidenceProvider,
) -> None:
    catalog = config.army_catalog
    assert catalog is not None
    sheet = catalog.datasheet_by_id(datasheet_id)
    (ability,) = (a for a in sheet.abilities if a.source_id == source)
    row = ability_coverage_row_for_descriptor(
        catalog_id=catalog.catalog_id,
        datasheet_id=datasheet_id,
        datasheet_name=sheet.name,
        ability=ability,
    )
    assert row.catalog_support is CatalogAbilitySupport.DESCRIPTOR_ONLY
    assert row.support_stage is AbilityCoverageSupportStage.ENGINE_CONSUMED
    assert row.semantic_categories == (category,)
    assert row.runtime_consumer_ids == (ability.ability_id,)
    registry = bundle.runtime_modifier_registry
    if provider is RuntimeEvidenceProvider.UNIT_CHARACTERISTIC_MODIFIER:
        changed = replace(
            registry,
            unit_characteristic_modifier_bindings=tuple(
                replace(item, source_id=source + ":drift")
                if item.modifier_id == ability.ability_id
                else item
                for item in registry.all_unit_characteristic_bindings()
            ),
        )
    else:
        assert provider is RuntimeEvidenceProvider.WOUND_ROLL_MODIFIER
        changed = replace(
            registry,
            wound_roll_modifier_bindings=tuple(
                replace(item, source_id=source + ":drift")
                if item.modifier_id == ability.ability_id
                else item
                for item in registry.all_wound_roll_bindings()
            ),
        )
    assert_selected_datasheet_binding(
        config,
        bundle,
        datasheet_id=datasheet_id,
        ability_id=ability.ability_id,
        source=source,
        provider=provider,
        invalid=(replace(bundle, runtime_modifier_registry=changed),),
        catalog_support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
    )


def assert_selected_datasheet_binding(
    config: GameConfig,
    bundle: RuntimeContentBundle,
    *,
    datasheet_id: str,
    ability_id: str,
    source: str,
    provider: RuntimeEvidenceProvider,
    invalid: tuple[RuntimeContentBundle, ...],
    catalog_support: CatalogAbilitySupport = CatalogAbilitySupport.UNSUPPORTED,
) -> None:
    catalog = config.army_catalog
    assert catalog is not None
    sheet = catalog.datasheet_by_id(datasheet_id)
    (ability,) = (a for a in sheet.abilities if a.ability_id == ability_id)
    assert ability.source_id == source
    assert ability.support is catalog_support
    row = ability_coverage_row_for_descriptor(
        catalog_id=catalog.catalog_id,
        datasheet_id=datasheet_id,
        datasheet_name=sheet.name,
        ability=ability,
    )
    assert row.support_stage is AbilityCoverageSupportStage.ENGINE_CONSUMED
    assert row.catalog_support is catalog_support
    assert row.runtime_consumer_ids == (ability_id,)
    for changed in (
        replace(ability, source_id=source + ":drift"),
        replace(ability, effect_description=ability.effect_description + "!"),
    ):
        unverified = ability_coverage_row_for_descriptor(
            catalog_id=catalog.catalog_id,
            datasheet_id=datasheet_id,
            datasheet_name=sheet.name,
            ability=changed,
        )
        assert unverified.support_stage is not AbilityCoverageSupportStage.ENGINE_CONSUMED
        assert not unverified.runtime_consumer_ids
    with pytest.raises(GameLifecycleError, match="Descriptor consumer datasheet"):
        ability_coverage_row_for_descriptor(
            catalog_id=catalog.catalog_id,
            datasheet_id="000001120",
            datasheet_name="Lord of Change",
            ability=ability,
        )
    expected = active_runtime_evidence_inventory(bundle)
    (record,) = expected.records_for_evidence_id(ability_id)
    assert (record.provider, record.source_id, record.owner_content_id) == (
        provider,
        source,
        datasheet_id,
    )
    validate_selected_ability_runtime_evidence(
        ability_rows=(row,), expected_active_evidence=expected, active_evidence=expected
    )
    assert invalid
    for altered in invalid:
        observed = active_runtime_evidence_inventory(altered)
        assert not observed.records_for_evidence_id(ability_id)
        with pytest.raises(GameLifecycleError, match="inactive runtime consumer evidence"):
            validate_selected_ability_runtime_evidence(
                ability_rows=(row,), expected_active_evidence=expected, active_evidence=observed
            )
