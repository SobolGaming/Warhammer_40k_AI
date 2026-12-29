"""Source-bound roster pairs for the Armageddon Land Speeder and Sporocyst."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import (
    calculate_mfm_army_points,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.wargear_selections import WargearBearerAssignment, WargearSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


def projected_roster(
    faction: str, *, pyrecannon: bool = False
) -> tuple[ArmyCatalog, ArmyMusterRequest, ModelGeometryCatalogRecord]:
    data = (Path(__file__).parents[1] / "data" / "december-projected-hulls.json").read_bytes()
    assert (
        hashlib.sha256(data).hexdigest()
        == "6cf3561de90ca604992acf7452134c9d85869d4a83f528991d1b919aca9eb50a"
    )
    source = json.loads(data)[faction]
    cat = ArmyCatalog.from_payload(source["catalog"])
    first = ArmyMusterRequest.from_payload(source["army"])
    commander = ModelGeometryCatalogRecord.from_payload(source["commander_geometry"])
    leader, subject = first.unit_selections
    if pyrecannon:
        assert faction == "space-marines"
        sheet = cat.datasheet_by_id(subject.datasheet_id)
        (option,) = [o for o in sheet.wargear_options if o.effects]
        (gid,) = option.allowed_wargear_ids
        swap = WargearSelection(
            option.option_id,
            option.model_profile_id,
            (gid,),
            1,
            (WargearBearerAssignment(gid, 1, 1),),
        )
        subject = replace(subject, wargear_selections=(swap,))
        first = replace(first, unit_selections=(leader, subject))
    ledger = prices.roster_prices(faction)
    bill = calculate_mfm_army_points(catalog=cat, request=first)
    first = replace(
        first,
        unit_points=bill.roster_unit_point_values(),
        points_source_package_id=ledger.source_package_id,
    )
    validate_current_mfm_points(catalog=cat, request=first)
    return cat, first, commander


def stepped_subject(faction: str) -> ModelGeometryCatalogRecord:
    data = (Path(__file__).parents[1] / "data" / "december-stepped-subjects.json").read_bytes()
    assert (
        hashlib.sha256(data).hexdigest()
        == "5300dd96cf889a7ae9b1ae72c453af753df5ac19563e58891d6778507846fa76"
    )
    return ModelGeometryCatalogRecord.from_payload(json.loads(data)[faction])


def continuous_subject(faction: str) -> ModelGeometryCatalogRecord:
    data = (Path(__file__).parents[1] / "data" / "december-continuous-subjects.json").read_bytes()
    assert (
        hashlib.sha256(data).hexdigest()
        == "95113775bd6a1e9099a0a2b82d2dd593b65d3c388ab022c49019b02cefd00bd9"
    )
    return ModelGeometryCatalogRecord.from_payload(json.loads(data)[faction])
