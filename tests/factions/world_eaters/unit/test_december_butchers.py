"""Butchers roster admission only. Exercise defaults remain separate."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from warhammer40k_core.core.datasheet import CatalogAbilitySupport
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    EnhancementAssignment,
    muster_army,
)
from warhammer40k_core.engine.list_validation import (
    DetachmentSelection,
    UnitMusterSelection,
    validate_detachment_selection,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.faction_source_governance import validate_faction_source_audit_bytes
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_butchers_v1008 as supplement,
)

DET = "butchers-of-khorne"
SHEET = "000002629"
CHAMP = SHEET + ":terminator-champion"
MEMBER = SHEET + ":chaos-terminators"
PAGE = "faction-app:world-eaters:detachment:butchers-of-khorne"
P3 = "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p3:"
NAMES = ("berzerkers", "vehicle-zerkers")


def test_two_original_observations_only() -> None:
    raw = Path("data/source_audits/world_eaters_2026_12/world-eaters-wave2-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "f628b9859bd0c715b6708447f3ce2bee135bae59511910b82706f8aa1e7bbdba"
    )
    full = validate_faction_source_audit_bytes(raw)
    ids = ("faction-app:world-eaters:datasheet:chaos-terminators", PAGE)
    pair = supplement.source_audit()
    assert pair.audit_id == full.audit_id
    assert pair.version_evidence == full.version_evidence
    assert pair.observations == tuple(x for x in full.observations if x.source_id in ids)
    assert supplement.faction_package().evidence_required_source_ids == ids
    sheet, card = pair.observations
    assert (
        sheet.capture_sha256 == "15eef2aec189856742aa250f88a402e4762138836799b07955cd9f9be3faf4e6"
    )
    assert card.capture_sha256 == "ae70c738671dbd0be4ccbc22eb9354423d9d552b9852499ea3f34586593e1329"
    assert (
        "At the start of the Fight phase, if a friendly TERMINATOR SQUAD unit is engaged, "
        "make a Blessings of Khorne roll and use the results to activate one Blessing of Khorne. "
        "Until the end of the phase, that Blessing of Khorne is active for friendly TERMINATOR "
        "SQUAD units in addition to any other Blessings of Khorne that are currently active."
    ) in card.operative_text
    with pytest.raises(SourcePackageArtifactError, match="No December detachment supplement"):
        prices.roster_catalog("monster-mash", detachment_id=DET)


@pytest.mark.parametrize("name", NAMES)
def test_optional_butchers_catalog(name: str) -> None:
    original = current_tournament_muster(name, army_id="side", player_id="owner")
    base = prices.roster_catalog(name)
    assert (original.catalog, original.model_geometries) == base
    choice = DetachmentSelection("world-eaters", (DET,))
    with pytest.raises(ListValidationError, match="detachment_id was not found"):
        validate_detachment_selection(catalog=base[0], selection=choice)
    catalog, geo = prices.roster_catalog(name, detachment_id=DET)
    _, (det,) = validate_detachment_selection(catalog=catalog, selection=choice)
    assert det.detachment_point_cost == 1
    assert det.force_disposition_ids == ("take-and-hold",)
    assert PAGE in det.source_ids
    assert det.rule_source_ids == (P3 + "adamantine-avalanche",)
    assert {
        s.stratagem_id: (s.command_point_cost, s.source_id)
        for s in catalog.stratagems
        if s.stratagem_id in det.stratagem_ids
    } == {
        slug: (cp, P3 + slug)
        for slug, cp in (
            ("wrath-beyond-reason", 2),
            ("focused-ferocity", 1),
            ("a-trophy-for-the-throne", 1),
        )
    }
    assert {s.datasheet_id for s in catalog.datasheets} - {
        s.datasheet_id for s in base[0].datasheets
    } == {SHEET}
    assert {g.model_profile_id for g in geo if g.model_profile_id.startswith(SHEET + ":")} == {
        CHAMP,
        MEMBER,
    }
    sheet = catalog.datasheet_by_id(SHEET)
    (fury,) = (x for x in sheet.abilities if x.ability_id == SHEET + ":bloody-fury")
    assert fury.support is CatalogAbilitySupport.UNSUPPORTED
    assert not fury.rule_ir_payload
    assert prices.roster_catalog(name) == base


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    ("upgrade", "points", "count"),
    [("gore-stained-veterans", 20, 5), ("sanctified-in-slaughter", 15, 10)],
)
def test_paid_muster_and_ineligible_target(
    name: str, upgrade: str, points: int, count: int
) -> None:
    catalog, geo = prices.roster_catalog(name, detachment_id=DET)
    army = player_army_list_from_json_bytes(prices.roster_bytes(name))
    (lord,) = (u for u in army.units if u.selection.unit_selection_id == "angron")
    price = 175 * (count // 5)
    unit = PlayerArmyListUnit(
        UnitMusterSelection(
            "squad",
            SHEET,
            (ModelProfileSelection(CHAMP, 1), ModelProfileSelection(MEMBER, count - 1)),
        ),
        price + points,
    )
    source_id = (
        "gw-11e-mfm-2026-12:faction:world-eaters:detachment:" + DET + ":enhancement:" + upgrade
    )
    paid = EnhancementAssignment(CHAMP, 1, upgrade, "squad", source_id)
    roster = replace(
        army,
        army_list_id="butchers-" + name,
        units=(lord, unit),
        detachment_selection=DetachmentSelection("world-eaters", (DET,), (upgrade,)),
        force_disposition_id="take-and-hold",
        enhancement_assignments=(paid,),
        attachment_declarations=(),
        dedicated_transport_manifests=(),
        declared_total_points=350 + price + points,
        provenance=replace(army.provenance, source_format="reviewed-december-test-subset"),
    )

    def request(value: PlayerArmyList) -> ArmyMusterRequest:
        return army_muster_request_from_player_army_list(
            catalog=catalog, army_list=value, army_id="side", player_id="owner"
        )

    result = muster_army(catalog=catalog, request=request(roster), model_geometries=geo)
    assert result.roster_legality_report.is_legal
    assert result.enhancement_assignments == (paid,)
    with pytest.raises(PlayerArmyListError, match="declared unit points"):
        request(
            replace(
                roster,
                units=(lord, replace(unit, declared_points=unit.declared_points - 1)),
                declared_total_points=roster.declared_total_points - 1,
            )
        )
    wrong = replace(
        roster,
        units=(replace(lord, declared_points=350 + points), replace(unit, declared_points=price)),
        enhancement_assignments=(
            replace(
                paid,
                target_unit_selection_id="angron",
                model_profile_id=lord.selection.model_profile_selections[0].model_profile_id,
            ),
        ),
    )
    with pytest.raises(ArmyMusteringError, match="enhancement_target_keyword_required"):
        muster_army(catalog=catalog, request=request(wrong), model_geometries=geo)
