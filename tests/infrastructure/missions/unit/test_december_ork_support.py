"""Boyz kit is explicit. A Warboss model cannot determine a Boss Nob's base."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    WarlordSelection,
    muster_army,
)
from warhammer40k_core.engine.army_points import (
    calculate_mfm_army_points,
    catalog_with_mfm_attachment_allowances,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_PREFIX = "draft-sheet:40k-app:v1008:orks/units/"


def _fixture(kit: str) -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    raw = (Path(__file__).parents[3] / "data" / "december-ork-support.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "43d57e1d97a82474b311024cac4b6351f15566367cf85d43a4eb42b2e780ed20"
    )
    record: dict[str, Any] = json.loads(raw)
    if kit not in ("explicit-standard", "explicit-armageddon"):
        raise ValueError("A single Boyz kit must be specified.")
    catalog = record["common"]["catalog"]
    (sheet,) = [s for s in catalog["datasheets"] if s["datasheet_id"] == _PREFIX + "boyz"]
    sheet["model_profiles"].append(record[kit]["nob"])
    catalog["catalog_id"] = "ork-armageddon-warboss:" + kit
    cat = catalog_with_mfm_attachment_allowances(
        catalog=ArmyCatalog.from_payload(catalog),
        faction_id="orks",
        source_package=prices.roster_prices("orks"),
    )
    shapes = (*record["common"]["geometries"], record[kit]["shape"])
    return cat, tuple(ModelGeometryCatalogRecord.from_payload(g) for g in shapes)


def test_boyz_require_an_explicit_kit() -> None:
    for kit in ("", "both", "unknown"):
        with pytest.raises(ValueError, match="single Boyz kit"):
            _fixture(kit)


@pytest.mark.parametrize(
    ("kit", "boss_mm"), [("explicit-standard", 32), ("explicit-armageddon", 40)]
)
@pytest.mark.parametrize("attached_leader", [True, False])
@pytest.mark.parametrize(
    ("recipient", "size", "total"),
    [("boyz", 10, 235), ("boyz", 20, 320), ("breaka-boyz", 6, 260), ("nobz", 5, 260)],
)
def test_bigboss_support_keeps_bases_per_physical_role(
    kit: str, boss_mm: int, attached_leader: bool, recipient: str, size: int, total: int
) -> None:
    cat, geo = _fixture(kit)

    def pick(unit_id: str, slug: str) -> UnitMusterSelection:
        sheet = cat.datasheet_by_id(_PREFIX + slug)
        return UnitMusterSelection(
            unit_id,
            sheet.datasheet_id,
            tuple(
                ModelProfileSelection(
                    m.model_profile_id,
                    m.max_models if slug == "boyz" and size == 20 else m.min_models,
                )
                for m in sheet.composition
            ),
        )

    for slug in ("warboss", "bigboss"):
        (eligibility,) = cat.datasheet_by_id(_PREFIX + slug).attachment_eligibilities
        assert {t.bodyguard_datasheet_id for t in eligibility.targets} == {
            _PREFIX + x for x in ("boyz", "breaka-boyz", "nobz")
        }
        assert all(len(set(t.source_ids)) == 3 for t in eligibility.targets)
    leader = cat.datasheet_by_id(_PREFIX + "warboss")
    support = AttachmentDeclaration("support", "body")
    req = ArmyMusterRequest(
        "army-a",
        "player-a",
        cat.catalog_id,
        cat.source_package_id,
        cat.ruleset_id,
        DetachmentSelection("orks", ("war-horde",)),
        "take-and-hold",
        (pick("warlord", "warboss"), pick("support", "bigboss"), pick("body", recipient)),
        attachment_declarations=(support, AttachmentDeclaration("warlord", "body"))
        if attached_leader
        else (support,),
        warlord_selection=WarlordSelection(
            leader.model_profiles[0].model_profile_id, 1, "warlord", leader.source_ids[0]
        ),
        roster_legality_required=True,
    )
    quote = calculate_mfm_army_points(catalog=cat, request=req)
    actual = replace(
        req,
        points_source_package_id=prices.roster_prices("orks").source_package_id,
        unit_points=quote.roster_unit_point_values(),
    )
    assert sum(row.points for row in actual.unit_points) == total
    validate_current_mfm_points(catalog=cat, request=actual)
    army = muster_army(catalog=cat, request=actual, model_geometries=geo)
    assert army.roster_legality_report.is_legal
    assert ArmyDefinition.from_payload(army.to_payload()) == army
    (group,) = army.attached_units
    assert group.support_unit_instance_ids == ("army-a:support",)
    assert group.bodyguard_unit_instance_id == "army-a:body"
    assert group.leader_unit_instance_ids == (("army-a:warlord",) if attached_leader else ())
    units = {u.datasheet_id: u.own_models for u in army.units}
    assert len(units[_PREFIX + recipient]) == size
    assert units[_PREFIX + "bigboss"][0].base_size.diameter_mm == 40
    assert units[_PREFIX + "warboss"][0].base_size.diameter_mm == 50
    if recipient == "boyz":
        assert sum(m.name == "Nob" for m in units[_PREFIX + recipient]) == size // 10
    for m in units[_PREFIX + recipient]:
        nob = {"boyz": boss_mm, "breaka-boyz": 40, "nobz": 32}[recipient]
        assert m.base_size.diameter_mm == (nob if m.name == "Nob" else 32)
    with pytest.raises(ArmyMusteringError, match="Support units must"):
        muster_army(
            catalog=cat, request=replace(actual, attachment_declarations=()), model_geometries=geo
        )
    with pytest.raises(ArmyMusteringError, match="not allowed by source"):
        muster_army(
            catalog=cat,
            request=replace(
                actual, attachment_declarations=(AttachmentDeclaration("support", "warlord"),)
            ),
            model_geometries=geo,
        )
