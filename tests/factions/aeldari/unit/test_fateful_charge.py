"""December Troupe Master enhancement registration and whole-roll scope."""

from dataclasses import replace

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.detachment import EnhancementDefinition
from warhammer40k_core.engine.catalog_rule_consumption import catalog_roll_reroll_permissions
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.fateful_charge_v1008 import (
    contributions_for_catalog,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

_DET = "fateful-performance"
_ID = "a-foot-in-the-future"


@pytest.fixture(scope="module")
def charge_catalog() -> ArmyCatalog:
    catalog, _ = mfm_2026_12.roster_catalog("anvanth-11th", detachment_id="twilight-flickers")
    faction = mfm_2026_12.source_package().faction_by_id("aeldari")
    (det,) = (x for x in faction.detachments if x.detachment_id == _DET)
    (price,) = (x for x in det.enhancements if x.enhancement_id == _ID)
    assert price.points == 15
    entry = EnhancementDefinition(
        _ID,
        price.name,
        price.source_id,
        points=price.points,
        target_required_keywords=("TROUPE MASTER",),
    )
    assert not contributions_for_catalog(catalog, (_DET,))
    return replace(
        catalog,
        enhancements=(*catalog.enhancements, entry),
        detachments=tuple(
            replace(x, enhancement_ids=(*x.enhancement_ids, _ID)) if x.detachment_id == _DET else x
            for x in catalog.detachments
        ),
    )


def test_charge_requires_selected_detachment_and_charge_roll(charge_catalog: ArmyCatalog) -> None:
    assert not contributions_for_catalog(charge_catalog, ("twilight-flickers",))
    (grant,) = contributions_for_catalog(charge_catalog, (_DET,))
    (record,) = grant.ability_records
    assert record.definition.ability_id == _ID
    for kind in ("advance_roll", "charge_roll"):
        permissions = catalog_roll_reroll_permissions(
            records=grant.ability_records,
            player_id="player-a",
            roll_type=kind,
            timing_window="after_charge_roll",
        )
        if kind != "charge_roll":
            assert not permissions
            continue
        (permission,) = permissions
        assert permission.eligible_roll_type == "charge_roll"
        assert permission.timing_window == "after_charge_roll"
        assert permission.component_selection_policy.value == "whole_roll"
        assert permission.owning_player_id == "player-a"
        assert permission.source_id.startswith(
            "40k-app:v1008:372286ccbc9300434d5d0ba29575e59fe2a6e075a613c004ef18cb4a073b5711:"
        )


def test_charge_refuses_wrong_cost_source_and_bearer(charge_catalog: ArmyCatalog) -> None:
    (entry,) = (item for item in charge_catalog.enhancements if item.enhancement_id == _ID)
    for invalid in (
        replace(entry, points=20),
        replace(entry, source_id="wrong-source"),
        replace(entry, target_required_keywords=("CHARACTER",)),
    ):
        with pytest.raises(GameLifecycleError, match="charge enhancement source"):
            contributions_for_catalog(
                replace(
                    charge_catalog,
                    enhancements=tuple(
                        invalid if item.enhancement_id == _ID else item
                        for item in charge_catalog.enhancements
                    ),
                ),
                (_DET,),
            )
