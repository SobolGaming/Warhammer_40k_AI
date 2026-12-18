"""Admit only the December stock Helbrute through the existing opt-in Warband catalogs."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from warhammer40k_core.core.dice import DiceExpression
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor
from warhammer40k_core.engine.army_mustering import ArmyDefinition, WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import ArmyPointsError
from warhammer40k_core.engine.list_validation import DetachmentSelection, UnitMusterSelection
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.unit_abilities import deadly_demise_profile_for_unit
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.engine.weapon_abilities import (
    blast_attack_bonus_for_profile,
    melta_damage_bonus,
    rapid_fire_attack_bonus,
)
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceError,
    authorize_faction_observation,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_helbrute_v1008 as source,
)

_ROOT = Path("data/source_audits/world_eaters_2026_12")
_WAR = "berzerker-warband"
_ROSTER_HASHES = {
    "berzerkers": "2f7050fc69700577474376cee416565783e2b6e7f9753d031adf10ed9fc9cc85",
    "vehicle-zerkers": "ef96ae62b226f609ff4c3495df4e51ec0064fa827791f7c8106477c350a12da1",
}


def test_helbrute_source_scope() -> None:
    raw = (_ROOT / "world-eaters-wave2-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "f628b9859bd0c715b6708447f3ce2bee135bae59511910b82706f8aa1e7bbdba"
    )
    full = validate_faction_source_audit_bytes(raw)
    audit = source.source_audit()
    (page,) = audit.observations
    assert audit.audit_id == full.audit_id
    assert page == next(o for o in full.observations if o.source_id == source.SHEET)
    assert page.capture_sha256 == "dc69aa46b789ff92ebd41d0320ac6bde13ac1cd7f42ecd35c256b19c7880e112"
    assert source.faction_package().evidence_required_source_ids == (source.SHEET,)
    assert page.geometry[0].base_statement == "Helbrute 60mm"
    heights = (_ROOT / "geometry.json").read_bytes()
    assert (
        sha256(heights).hexdigest()
        == "2a69c56e1084b104d39f73e3a5a62e5e4949a239cb50ab25f71e376a617e5648"
    )
    assert json.loads(heights)["height_only_mm"]["helbrute"] == 80
    foreign = next(o for o in full.observations if o.source_id.endswith(":heldrake"))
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
        prices.roster_catalog("monster-mash", detachment_id=_WAR)


@pytest.mark.parametrize("name", tuple(_ROSTER_HASHES))
def test_helbrute_stock(name: str) -> None:
    uid = "000002632"
    profile = uid + ":helbrute"
    assert sha256(prices.roster_bytes(name)).hexdigest() == _ROSTER_HASHES[name]
    base, base_models = prices.roster_catalog(name)
    assert uid not in {s.datasheet_id for s in base.datasheets}
    catalog, geometry = prices.roster_catalog(name, detachment_id=_WAR)
    base_ids = {s.datasheet_id for s in base.datasheets}
    assert tuple(s for s in catalog.datasheets if s.datasheet_id in base_ids) == base.datasheets
    added = [s.datasheet_id for s in catalog.datasheets if s.datasheet_id not in base_ids]
    assert added == ["000002626", uid]
    assert geometry[:-2] == base_models
    sheet = catalog.datasheet_by_id(uid)
    (model,) = (g for g in geometry if g.model_profile_id == profile)
    assert [e.to_payload()["source_dimensions"] for e in model.evidence] == [
        {"diameter": 60},
        {"height": 80},
    ]
    assert model.height.height_inches == 80 / 25.4
    assert "gw-11e-core-abilities:core:deadly-demise" in catalog.source_ids
    assert {a.name for a in sheet.abilities} == {
        "Blessings of Khorne",
        "Deadly Demise",
        "Frenzy",
        "Devoted to Destruction",
    }
    wrong = replace(sheet, source_ids=("faction-app:world-eaters:datasheet:heldrake",))
    with pytest.raises(SourcePackageArtifactError, match="owner, source"):
        source.validate_sheet(wrong, model)
    army = player_army_list_from_json_bytes(prices.roster_bytes(name))
    (kharn,) = tuple(x for x in army.units if x.selection.datasheet_id == "000002622")

    def muster(paid: int = 120, choices: tuple[WargearSelection, ...] = ()) -> ArmyDefinition:
        walker = PlayerArmyListUnit(
            UnitMusterSelection(
                "walker", uid, (ModelProfileSelection(profile, 1),), wargear_selections=choices
            ),
            paid,
        )
        value = replace(
            army,
            army_list_id="helbrute-" + name,
            units=(kharn, walker),
            declared_total_points=kharn.declared_points + paid,
            warlord_selection=WarlordSelection(
                "000002622:kharn-the-betrayer-epic-hero",
                1,
                kharn.selection.unit_selection_id,
                "player-army-list:helbrute:warlord",
            ),
            detachment_selection=DetachmentSelection("world-eaters", (_WAR,)),
            force_disposition_id="purge-the-foe",
            enhancement_assignments=(),
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            provenance=replace(army.provenance, source_format="reviewed-december-test-subset"),
        )
        req = army_muster_request_from_player_army_list(
            catalog=catalog, army_list=value, army_id="alpha", player_id="player-a"
        )
        return muster_army(catalog=catalog, request=req, model_geometries=geometry)

    assert kharn.declared_points == 115
    owner = muster()
    assert owner.roster_legality_report.is_legal
    walker = owner.source_unit_by_id("alpha:walker")
    (actor,) = walker.own_models
    assert actor.is_alive
    assert actor.model_profile_id == profile
    assert actor.faction_keywords == ("WORLD EATERS",)
    assert {"WALKER", "VEHICLE", "HELBRUTE"} <= set(actor.keywords)
    dd = deadly_demise_profile_for_unit(walker)
    assert dd is not None
    assert dd.mortal_wounds_token == "1"
    with pytest.raises(PlayerArmyListError, match="declared unit points"):
        muster(119)
    with pytest.raises(PlayerArmyListError, match="could not be resolved") as invalid:
        muster(
            choices=(
                WargearSelection(
                    profile + ":default:missile-launcher", profile, (uid + ":multi-melta",)
                ),
            )
        )
    assert isinstance(invalid.value.__cause__, ArmyPointsError)
    rejection = invalid.value.__cause__.__cause__
    assert isinstance(rejection, ListValidationError)
    assert "not allowed by option" in str(rejection)
    assert sorted(actor.wargear_ids) == [
        uid + ":" + x for x in ("close-combat-weapon", "missile-launcher", "multi-melta")
    ]
    profiles = {
        p.profile_id: p
        for w in catalog.wargear
        if w.wargear_id in actor.wargear_ids
        for p in w.weapon_profiles
    }
    frag, krak, melta, cc = [
        profiles[uid + ":" + x]
        for x in (
            "missile-launcher:frag",
            "missile-launcher:krak",
            "multi-melta:standard",
            "close-combat-weapon:standard",
        )
    ]
    assert len(profiles) == 4
    assert frag.attack_profile.dice_expression == DiceExpression(1, 6)
    assert frag.damage_profile.fixed_damage == 1
    assert krak.attack_profile.fixed_attacks == 1
    assert krak.damage_profile.dice_expression == DiceExpression(1, 6)
    assert melta.attack_profile.fixed_attacks == 2
    assert melta.damage_profile.dice_expression == DiceExpression(1, 6)
    assert cc.attack_profile.fixed_attacks == 6
    assert cc.damage_profile.fixed_damage == 1
    assert [
        (
            p.range_profile.distance_inches,
            p.skill.final,
            p.strength.final,
            p.armor_penetration.final,
        )
        for p in (frag, krak, melta, cc)
    ] == [(48, 4, 4, 0), (48, 4, 9, -2), (18, 4, 9, -4), (None, 3, 6, 0)]
    assert frag.abilities == (AbilityDescriptor.rapid_fire(3),)
    for p, rf, m, blast in ((frag, 3, 0, 1), (krak, 1, 0, 0), (melta, 1, 2, 0), (cc, 0, 0, 0)):
        assert [rapid_fire_attack_bonus(p, target_within_half_range=v) for v in (False, True)] == [
            0,
            rf,
        ]
        assert [melta_damage_bonus(p, target_within_half_range=v) for v in (False, True)] == [0, m]
        assert [blast_attack_bonus_for_profile(p, target_model_count=n) for n in (4, 5, 10)] == [
            0,
            blast,
            2 * blast,
        ]
