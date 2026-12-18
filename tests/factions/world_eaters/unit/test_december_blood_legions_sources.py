"""December Pact of Blood source checks for the registered muster supplement."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from tools.generate_berzerkers_development_catalog import SNAPSHOT

from warhammer40k_core.engine.army_mustering import ArmyDefinition, ArmyMusteringError, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.list_validation import validate_unit_selection_for_army
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    authorize_faction_observation,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_ROOT = Path("data/source_audits/world_eaters_2026_12")
_OWNER = "faction-app:blood-legions"
# Historical IDs establish distinct identities. The adjacent Daemons ID is a comparator only.
# Official footprints are from December Event Companion v1.4, p. 93, World Eaters / Daemons.
_PAIRS = {
    "skarbrand": ("000004104", "000001105", "100mm", 315, 315),
    "bloodthirster": ("000004105", "000002582", "120x92mm Oval Base", 310, 325),
    "bloodletters": ("000004106", "000001114", "32mm", 90, 90),
    "bloodcrushers": ("000004107", "000001115", "90x52.5mm Oval Base", 95, 115),
    "flesh-hounds": ("000004108", "000001112", "60x35.5mm Oval Base", 75, 75),
}


def _candidate() -> FactionSourceAudit:
    raw = (_ROOT / "blood-legions-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "2b963dfd4d7e554fd911c3c5f38cb8c2b7e5b5d068b5059eb3a56faf21b12f22"
    )
    return validate_faction_source_audit_bytes(raw)


def test_blood_legions_observation_ownership_and_december_permissions() -> None:
    audit = _candidate()
    assert audit.app_version == "1008"
    cards = {row.source_id: row for row in audit.observations}
    assert set(cards) == {
        f"{_OWNER}:army-rules",
        f"{_OWNER}:detachment:khorne-daemonkin",
        *(f"{_OWNER}:datasheet:{key}" for key in _PAIRS),
    }
    assert {row.owning_faction_source_id for row in cards.values()} == {_OWNER}
    assert (
        "cannot select BLOOD LEGIONS as your Army Faction"
        in cards[f"{_OWNER}:army-rules"].operative_text
    )
    card = cards[f"{_OWNER}:detachment:khorne-daemonkin"]
    assert card.capture_sha256 == "b0b5e9cd004ed9168f6e8a6784db93d21f744ffe0ae4df0a6eb4d7213870e254"
    assert "2DP · Reconnaissance" in card.operative_text
    assert "At the start of the Command phase" in card.operative_text
    assert [line for line in card.operative_text.splitlines() if line.endswith("BTP]")] == [
        "Enraged Abjuration [2BTP]",
        "Daemonic Rage [3BTP]",
        "Boon of Blood [4BTP]",
        "Might of Khorne [5BTP]",
    ]
    assert card.operative_text.count("\nWHEN\n") == 6
    assert prices.source_package().source_version == "v1.7"
    faction = prices.source_package().faction_by_id("world-eaters")
    (detachment,) = (d for d in faction.detachments if d.detachment_id == "khorne-daemonkin")
    assert detachment.detachment_point_cost == 2
    assert detachment.force_disposition_id == "reconnaissance"
    assert len(detachment.enhancements) == 4
    for grant in detachment.enhancements:
        assert f"\n{grant.name.upper()}\n{grant.points} pts\n" in card.operative_text
    disciple = faction.enhancement_by_id("disciple-of-khorne")
    assert disciple.leader_allowance is not None
    assert disciple.leader_allowance.allowed_bodyguard_unit_ids == ("bloodcrushers", "flesh-hounds")
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_daemonkin_v1008 as supplement,
    )

    assert supplement.source_audit() == audit
    assert set(supplement.faction_package().evidence_required_source_ids) == set(cards)
    assert card.app_version == audit.app_version == "1008"
    assert (
        card.source_url
        == "https://www.40k.app/1008/factions/blood-legions/detachments/khorne-daemonkin"
    )
    assert audit.version_evidence.source_url == "https://www.40k.app/1008/factions/updates"
    assert audit.version_evidence.statement.startswith("Version 1008\nReleased 2026-12-10.")
    assert sha256(card.captured_text.encode()).hexdigest() == card.capture_sha256
    assert (
        sha256(card.operative_text.encode()).hexdigest()
        == card.transcription_sha256
        == "e3dc4df1c2a04dfef082e2a29676332d609d72d75bdc8aa120416de62d2f1c24"
    )
    for digest, version in ((card.transcription_sha256, "995"), ("0" * 64, "1008")):
        with pytest.raises(FactionSourceError, match="retained observation"):
            authorize_faction_observation(
                audit_id=audit.audit_id,
                row_id=card.observation_id,
                source_id=card.source_id,
                transcription_sha256=digest,
                source_title=card.source_title,
                observed_at=card.observed_at,
                app_version=version,
            )
    # Unregistered audits cannot claim even the identical retained observation.
    with pytest.raises(FactionSourceError, match="identity is unregistered"):
        authorize_faction_observation(
            audit_id=audit.audit_id + "-unregistered",
            row_id=card.observation_id,
            source_id=card.source_id,
            transcription_sha256=card.transcription_sha256,
            source_title=card.source_title,
            observed_at=card.observed_at,
            app_version=card.app_version,
        )


def test_distinct_ally_identities_profiles_and_equipment() -> None:
    ids = {uid for we, cd, *_ in _PAIRS.values() for uid in (we, cd)}
    sheets = {
        r["fields"]["id"]: r["fields"]
        for r in json.loads((SNAPSHOT / "Datasheets.json").read_bytes())["rows"]
        if r["fields"]["id"] in ids
    }
    models = {
        r["fields"]["datasheet_id"]: r["fields"]
        for r in json.loads((SNAPSHOT / "Datasheets_models.json").read_bytes())["rows"]
        if r["fields"]["datasheet_id"] in ids
    }
    cards = {o.source_id: o for o in _candidate().observations}
    native = {o.source_id: o for o in prices.source_audit().observations}
    faction = prices.source_package().faction_by_id("world-eaters")
    assert {r.unit_id for r in faction.units if r.source_section_id == "blood-legions"} == set(
        _PAIRS
    )
    for slug, (we, cd, size, first, third) in _PAIRS.items():
        assert (sheets[we]["faction_id"], sheets[cd]["faction_id"]) == ("WE", "CD")
        assert sheets[we]["name"] == sheets[cd]["name"]
        card = cards[f"{_OWNER}:datasheet:{slug}"]
        other = native[f"faction-app:chaos-daemons:datasheet:{slug}"]
        assert card.app_version == other.app_version == "1008"
        assert card.captured_text.splitlines()[3] == sheets[we]["name"]
        for role in card.geometry:
            assert role.base_statement == f"{role.model_role} {size}"
            assert not role.fieldability_certified
        unit = faction.unit_by_record_id("blood-legions-" + slug)
        assert unit.cost_bracket_for_unit_number(1).rows[0].points == first
        assert unit.cost_bracket_for_unit_number(3).rows[0].points == third
        expected = [f"{r.label}\n{r.points} pts" for r in unit.cost_bracket_for_unit_number(1).rows]
        if third != first:
            expected.append(f"3rd+ in your army\n+{third - first} pts")
        assert card.operative_text.split("\nCOSTS\n")[1].split("\nUNIT COMPOSITION\n")[
            0
        ] == "\n".join(expected)
        if slug == "bloodcrushers":
            assert unit.cost_bracket_for_unit_number(3).points_for_model_count(6) == 210
        assert "\nSUMMONED\n" in card.operative_text
        assert "\nPACT OF BLOOD\n" in card.operative_text
        assert "\nTHE SHADOW OF CHAOS\n" not in card.operative_text
        assert "\nTHE SHADOW OF CHAOS\n" in other.operative_text
        assert "\nSUMMONED\n" not in other.operative_text
        # The historical single row must agree with each current role independently.
        model = models[we]
        stats = "\n".join(model[k] for k in ("M", "T", "Sv", "W", "Ld", "OC"))
        line = f"Invulnerable save: {model['inv_sv']}+\n\n{stats}\n"
        assert card.operative_text.count(line) == len(card.geometry)
        if slug == "bloodletters":
            assert other.operative_text.count(line) == 0
            assert other.operative_text.count(line.removesuffix("1\n") + "2\n") == 2
        else:
            assert other.operative_text.count(line) == len(card.geometry)
        weapon_block = card.operative_text.split("WEAPONS\n", 1)[1].split("KEYWORDS\n")[0]
        native_block = other.operative_text.split("WEAPONS\n", 1)[1].split("KEYWORDS\n")[0]
        if slug == "bloodthirster":
            assert weapon_block != native_block
            assert (
                weapon_block.replace('Lash of Khorne\n12"\n9\n', 'Lash of Khorne\n12"\n6\n')
                == native_block
            )
        else:
            assert weapon_block == native_block
        if slug in ("bloodthirster", "skarbrand"):
            assert 'friendly BLOOD LEGIONS unit is within 6"' in card.operative_text
            assert 'friendly KHORNE LEGIONES DAEMONICA unit is within 6"' in other.operative_text


@pytest.mark.parametrize("name", ["berzerkers", "vehicle-zerkers"])
def test_review_candidates_cannot_enter_exercise_rosters(name: str) -> None:
    current = current_tournament_muster(name, army_id="we", player_id="player-a")
    army = muster_army(
        catalog=current.catalog, request=current.request, model_geometries=current.model_geometries
    )
    assert army.roster_legality_report.is_legal
    assert ArmyDefinition.from_payload(army.to_payload()).to_payload() == army.to_payload()
    (faction,) = (f for f in current.catalog.factions if f.faction_id == "world-eaters")
    selected = current.request.unit_selections[0]
    for ally, daemon, *_ in _PAIRS.values():
        for uid in (ally, daemon):
            with pytest.raises(ListValidationError, match="datasheet_id was not found"):
                validate_unit_selection_for_army(
                    catalog=current.catalog,
                    selection=replace(selected, datasheet_id=uid),
                    faction=faction,
                    detachment_selection=current.request.detachment_selection,
                )
    assert current.request.roster_legality_required


@pytest.mark.parametrize("name", ["blood-legions", "khorne-daemonkin", "world-eaters"])
def test_faction_or_detachment_is_not_an_export(name: str) -> None:
    with pytest.raises(SourcePackageArtifactError, match="No reviewed December player list"):
        current_tournament_muster(name, army_id="we", player_id="player-a")
    with pytest.raises(SourcePackageArtifactError, match="A roster catalog is required"):
        prices.roster_catalog(name)


def test_priced_native_daemon_in_mixed_catalog_is_rejected_at_muster() -> None:
    """Use actual selected equipment and both faction owners to reach the access filter."""
    we = current_tournament_muster("berzerkers", army_id="we", player_id="player-a")
    ang = next(s for s in we.request.unit_selections if s.unit_selection_id == "angron")
    expected = {"000001105": 315, "000001114": 90, "000001115": 190, "000002582": 310}
    seen = set[str]()
    for name in ("monster-mash", "cavalcade-shadow-bloodthirster"):
        cd = current_tournament_muster(name, army_id="cd", player_id="player-b")
        catalog = replace(
            we.catalog,
            datasheets=we.catalog.datasheets + cd.catalog.datasheets,
            wargear=we.catalog.wargear + cd.catalog.wargear,
            factions=we.catalog.factions + cd.catalog.factions,
            army_rules=we.catalog.army_rules + cd.catalog.army_rules,
        )
        for choice in cd.request.unit_selections:
            uid = choice.datasheet_id
            if uid not in expected or uid in seen:
                continue
            request = replace(
                we.request,
                unit_selections=(ang, choice),
                attachment_declarations=(),
                dedicated_transport_manifests=(),
                points_source_package_id=None,
                unit_points=(),
            )
            calculation = calculate_mfm_army_points(catalog=catalog, request=request)
            assert calculation.total_points == 350 + expected[uid]
            assert calculation.unit_lines[1].mfm_unit_record_id.startswith("blood-legions-")
            assert catalog.datasheet_by_id(uid).keywords.faction_keywords == ("LEGIONES DAEMONICA",)
            priced = replace(
                request,
                points_source_package_id=we.request.points_source_package_id,
                unit_points=calculation.roster_unit_point_values(),
            )
            assert priced.roster_legality_required
            with pytest.raises(ArmyMusteringError, match="unit selection is invalid") as exc:
                muster_army(
                    catalog=catalog,
                    request=priced,
                    model_geometries=we.model_geometries + cd.model_geometries,
                )
            assert isinstance(exc.value.__cause__, ListValidationError)
            assert "not legal for faction" in str(exc.value.__cause__)
            seen.add(uid)
    assert seen == set(expected)
