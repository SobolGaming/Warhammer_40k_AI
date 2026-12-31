"""One authenticated stock leader on the two opt-in World Eaters rosters."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from tests.factions.world_eaters.december_master import MASTER, PROFILE, WAR, roster

from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
)
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.unit_abilities import unit_has_leader
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceError,
    authorize_faction_observation,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_master_v1008 as source,
)


def check(candidate: source.Catalog, name: str) -> None:
    catalog, geometry = candidate

    def request(value: PlayerArmyList) -> ArmyMusterRequest:
        return army_muster_request_from_player_army_list(
            catalog=catalog, army_list=value, army_id="side", player_id="owner"
        )

    value = roster(name)
    assert value.declared_total_points == 240
    army = muster_army(catalog=catalog, request=request(value), model_geometries=geometry)
    assert army.roster_legality_report.is_legal
    (formation,) = army.attached_units
    assert formation.leader_unit_instance_ids == ("side:master",)
    assert formation.bodyguard_unit_instance_id == "side:khorne-berzerkers-1"
    master = army.source_unit_by_id("side:master")
    assert unit_has_leader(master)
    (bearer,) = master.own_models
    assert bearer.is_alive
    assert bearer.faction_keywords == ("WORLD EATERS",)
    assert bearer.model_profile_id == PROFILE
    with pytest.raises(PlayerArmyListError, match="declared unit points"):
        request(roster(name, paid=59))
    with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
        muster_army(
            catalog=catalog,
            request=request(roster(name, target="jakhals")),
            model_geometries=geometry,
        )

    # Only this registered roster also offers the mounted Lord.
    if name != "berzerkers":
        return
    lord = PlayerArmyListUnit(
        UnitMusterSelection(
            "lord", "000002625", (ModelProfileSelection("000002625:lord-on-juggernaut", 1),)
        ),
        105,
    )
    original = player_army_list_from_json_bytes(prices.roster_bytes(name))
    stock = {u.selection.unit_selection_id: u for u in original.units}
    (master_link,) = value.attachment_declarations
    for target in ("khorne-berzerkers-2", "eightbound-1", "exalted-eightbound-1"):
        body = stock[target]
        mixed = replace(
            value,
            units=(*value.units, lord, body),
            declared_total_points=240 + 105 + body.declared_points,
            attachment_declarations=(master_link, AttachmentDeclaration("lord", target)),
        )
        army = muster_army(catalog=catalog, request=request(mixed), model_geometries=geometry)
        assert army.roster_legality_report.is_legal
        restored = ArmyDefinition.from_payload(army.to_payload())
        assert restored == army
        assert {
            group.bodyguard_unit_instance_id: group.leader_unit_instance_ids
            for group in restored.attached_units
        } == {"side:khorne-berzerkers-1": ("side:master",), "side:" + target: ("side:lord",)}

    # Two copies of the same sheet permit separate Leaders, never two on one copy.
    collision = AttachmentDeclaration("lord", master_link.bodyguard_unit_selection_id)
    second = stock["khorne-berzerkers-2"]
    for links in ((master_link, collision), (collision, master_link)):
        invalid = replace(
            value,
            units=(*value.units, lord, second),
            declared_total_points=525,
            attachment_declarations=links,
        )
        with pytest.raises(ArmyMusteringError, match="exceeds one Leader"):
            muster_army(catalog=catalog, request=request(invalid), model_geometries=geometry)


def test_exact_master_source() -> None:
    raw = Path("data/source_audits/world_eaters_2026_12/world-eaters-wave2-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "f628b9859bd0c715b6708447f3ce2bee135bae59511910b82706f8aa1e7bbdba"
    )
    full = validate_faction_source_audit_bytes(raw)
    audit = source.source_audit()
    (page,) = audit.observations
    assert page == next(x for x in full.observations if x.source_id == source.SHEET)
    assert page.capture_sha256 == "a17a9c2b1cd747fc087e9f70b4aaf4b0d263b5a3192da942318d8c776bc79888"
    assert audit.audit_id == full.audit_id
    assert source.faction_package().evidence_required_source_ids == (source.SHEET,)
    foreign = next(x for x in full.observations if x.source_id.endswith(":chaos-terminators"))
    with pytest.raises(FactionSourceError, match="does not match its retained observation"):
        authorize_faction_observation(
            audit_id=audit.audit_id,
            row_id=page.observation_id,
            source_id=foreign.source_id,
            transcription_sha256=page.transcription_sha256,
            source_title=page.source_title,
            observed_at=page.observed_at,
            app_version=page.app_version,
        )
    with pytest.raises(SourcePackageArtifactError, match="No December detachment supplement"):
        prices.roster_catalog("monster-mash", detachment_id=WAR)


@pytest.mark.parametrize("name", ["berzerkers", "vehicle-zerkers"])
def test_master_admission(name: str) -> None:
    base, _ = prices.roster_catalog(name)
    assert MASTER not in {s.datasheet_id for s in base.datasheets}
    catalog, geometry = prices.roster_catalog(name, detachment_id=WAR)
    sheet = catalog.datasheet_by_id(MASTER)
    (model,) = (g for g in geometry if g.model_profile_id == PROFILE)
    assert [r.to_payload()["source_dimensions"] for r in model.evidence] == [
        {"diameter": 40},
        {"height": 48},
    ]
    (axe,) = (
        w.weapon_profiles[0]
        for w in catalog.wargear
        if w.wargear_id == MASTER + ":axe-of-dismemberment"
    )
    assert set(axe.keywords) == {WeaponKeyword.DEVASTATING_WOUNDS, WeaponKeyword.PRECISION}
    assert axe.abilities == (AbilityDescriptor.devastating_wounds(),)
    wrong = replace(sheet, source_ids=("faction-app:world-eaters:datasheet:kharn-the-betrayer",))
    with pytest.raises(SourcePackageArtifactError, match="owner, source"):
        source.validate_sheet(wrong, model, source.source_audit())
    check((catalog, geometry), name)
