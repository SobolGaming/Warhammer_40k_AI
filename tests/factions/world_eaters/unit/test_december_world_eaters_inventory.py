"""Reconcile the signed December roster catalogs against the remaining v1008 cards."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
from tools.generate_berzerkers_development_catalog import SNAPSHOT

from warhammer40k_core.engine.list_validation import (
    DetachmentSelection,
    validate_detachment_selection,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_12,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)

_ROOT = Path("data/source_audits/world_eaters_2026_12")
_ROSTERS = ("berzerkers", "vehicle-zerkers")
_WE = "world-eaters"
_UNIT = "faction-app:world-eaters:datasheet:"
_CARD = "faction-app:world-eaters:detachment:"
# Event Companion v1.4, page 93. The two Predator hulls have no printed dimensions.
# Terminator Squad is the printed base-guide row for the two Terminator roles.
_NATIVE = {
    "master-of-executions": ("000002626", "40mm", 48),
    "chaos-terminators": ("000002629", "40mm", 48),
    "helbrute": ("000002632", "60mm", 80),
    "chaos-spawn": ("000002633", "50mm", 60),
    "chaos-predator-destructor": ("000002636", "Hull", 78),
    "chaos-predator-annihilator": ("000002637", "Hull", 78),
    "heldrake": ("000002641", "120x92mm Oval Base", 130),
}
_DETACHMENTS = {
    "butchers-of-khorne": ("Take and Hold", 3),
    "goretrack-onslaught": ("Take and Hold", 6),
    "possessed-slaughterband": ("Purge the Foe", 6),
}


def _candidate() -> FactionSourceAudit:
    raw = (_ROOT / "world-eaters-wave2-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "f628b9859bd0c715b6708447f3ce2bee135bae59511910b82706f8aa1e7bbdba"
    )
    return validate_faction_source_audit_bytes(raw)


def test_december_native_cards_complete_the_mfm_inventory_without_admission() -> None:
    audit = _candidate()
    assert audit.app_version == "1008"
    assert set(audit.selected_source_ids) == {
        *(_UNIT + s for s in _NATIVE),
        *(_CARD + s for s in _DETACHMENTS),
    }
    cards = {o.source_id: o for o in audit.observations}
    existing = {
        sid.removeprefix(_UNIT)
        for roster in _ROSTERS
        for sheet in prices.roster_catalog(roster)[0].datasheets
        for sid in sheet.source_ids
        if sid.startswith(_UNIT)
    }
    assert len(existing) == 18
    assert existing.isdisjoint(_NATIVE)
    # The MFM encodes the accent differently from the app URL.
    existing.remove("kharn-the-betrayer")
    existing.add("kh-rn-the-betrayer")
    faction = prices.source_package().faction_by_id(_WE)
    assert existing | _NATIVE.keys() == {
        r.unit_id for r in faction.units if r.source_section_id == "units"
    }
    assert (
        event_companion_2026_12.PDF
        == "a71bb5889d3b254ce8e76aaee99f0a4fca9b1fe651d5fe8798ad505de135114c"
    )
    evidence = json.loads((_ROOT / "geometry.json").read_bytes())
    history = {
        row["fields"]["id"]: row["fields"]
        for row in json.loads((SNAPSHOT / "Datasheets.json").read_bytes())["rows"]
    }
    for slug, (uid, base, height) in _NATIVE.items():
        card = cards[_UNIT + slug]
        assert history[uid]["faction_id"] == "WE"
        assert card.captured_text.splitlines()[3] == history[uid]["name"]
        assert evidence["height_only_mm"][slug] == height
        assert len(card.geometry) == (2 if slug == "chaos-terminators" else 1)
        for role in card.geometry:
            assert role.base_statement == f"{role.model_role} {base}"
            assert not role.fieldability_certified
        unit = faction.unit_by_record_id("units-" + slug)
        first = unit.cost_bracket_for_unit_number(1)
        third = unit.cost_bracket_for_unit_number(3)
        costs = card.operative_text.split("\nCOSTS\n")[1].split("\nUNIT COMPOSITION\n")[0]
        expected = [f"{row.label}\n{row.points} pts" for row in first.rows]
        if first != third:
            assert {b.points - a.points for a, b in zip(first.rows, third.rows, strict=True)} == {
                10
            }
            expected.append("3rd+ in your army\n+10 pts")
        assert costs == "\n".join(expected)
        for roster in _ROSTERS:
            catalog, geometry = prices.roster_catalog(roster)
            assert uid not in {s.datasheet_id for s in catalog.datasheets}
            assert not any(g.model_profile_id.startswith(uid + ":") for g in geometry)


def test_december_detachment_costs_and_roster_filters() -> None:
    faction = prices.source_package().faction_by_id(_WE)
    cards = {o.source_id: o for o in _candidate().observations}
    remaining = {*_DETACHMENTS, "khorne-daemonkin"}
    offered = set[str]()
    for name in _ROSTERS:
        catalog, _ = prices.roster_catalog(name)
        offered.update(d.detachment_id for d in catalog.detachments)
        for key in remaining:
            with pytest.raises(ListValidationError, match="detachment_id was not found"):
                validate_detachment_selection(
                    catalog=catalog, selection=DetachmentSelection(_WE, (key,))
                )
    assert offered == {"berzerker-warband", "brazen-engines", "vessels-of-wrath", "cult-of-blood"}
    assert offered | remaining == {d.detachment_id for d in faction.detachments}
    for slug, (disposition, count) in _DETACHMENTS.items():
        (det,) = (d for d in faction.detachments if d.detachment_id == slug)
        body = cards[_CARD + slug].operative_text
        assert det.force_disposition_id == disposition.lower().replace(" ", "-")
        assert body.splitlines()[1] == f"{det.detachment_point_cost}DP · {disposition}"
        assert body.count("\nWHEN\n") == body.count("\nEFFECT\n") == count
        for grant in det.enhancements:
            assert f"\n{grant.name.upper()}\n{grant.points} pts\n" in body
            assert grant.is_upgrade == (slug == "butchers-of-khorne")
