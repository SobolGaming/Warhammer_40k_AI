"""December source package boundaries and ordinary roster isolation."""

from dataclasses import replace

import pytest

from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.source_authority_registry import (
    SourceAuthorityRegistryError,
    source_authority_registry,
)
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as mfm

_VECTORS = (
    (
        "december-v1008-daemons-and-thralls-2026-12-16",
        "daemons-rules-audit.json",
        "2d62aace84b7ef993472646535b488e31603a65f53f013245c1129cf79666253",
        12,
    ),
    (
        "december-v1008-daemons-gnarlmaw-2026-12-15",
        "daemons-gnarlmaw-audit.json",
        "269a9d7fd30e97ce55a3a46b52c3dbd63950fb51beac66975289a1be99abb7aa",
        1,
    ),
    (
        "december-v1008-daemons-beasts-of-nurgle-2026-12-16",
        "daemons-beasts-of-nurgle-audit.json",
        "6694a2b9a10d766765ff317b2d80e7248721daed9b828da312083f6a0bbec6cd",
        1,
    ),
    (
        "december-v1008-daemons-pink-horrors-2026-12-16",
        "daemons-pink-horrors-audit.json",
        "22cbd8938b182a7b0e2884046678763bc21fe72522f47fd395d7b032208b64f4",
        1,
    ),
    (
        "december-v1008-shadow-legion-csm-2026-12-17",
        "shadow-legion-csm-audit.json",
        "f7498bdee9efb50a03f5e8b0a224c1596c899147f67770ac3cd9130ce4736e00",
        20,
    ),
)


@pytest.mark.parametrize(
    "index", range(len(_VECTORS)), ids=["legacy", "tree", "beasts", "pink", "thralls"]
)
def test_december_audits_bind_one_registered_catalog(index: int) -> None:
    audit_id, name, expected_hash, count = _VECTORS[index]
    raw = package_artifact_bytes(mfm.__name__.rpartition(".")[0], "december_2026/" + name)
    audit = sources.load_audit_bytes(audit_id, raw)
    assert len(audit.observations) == count
    catalog = sources.source_package(audit_id).source_catalog
    assert catalog.catalog_sha256() == expected_hash

    with pytest.raises(FactionSourceError, match="Unregistered December"):
        sources.load_audit_bytes(audit_id, raw + b" ")
    for other_id, _, other_hash, _ in _VECTORS:
        if other_id == audit_id:
            continue
        with pytest.raises(FactionSourceError, match="Unregistered December"):
            sources.load_audit_bytes(other_id, raw)
        with pytest.raises(SourceAuthorityRegistryError, match="catalog hash"):
            source_authority_registry().authorize_source_package(
                scope_id="warhammer_40000_11th_factions",
                namespace=catalog.package_id.namespace,
                package_name=catalog.package_id.package_name,
                version=audit.package_version(),
                rule_source_ids=tuple(sorted(audit.selected_source_ids)),
                catalog_sha256=other_hash,
            )
    if audit_id != sources.GNARLMAW_ID:
        old = b"core-v2-faction-source-audit-v2"
        changed = raw.replace(b"core-v2-faction-source-audit-v3", old, 1)
        assert changed != raw
        with pytest.raises(FactionSourceError):
            validate_faction_source_audit_bytes(changed)


def test_december_owner_catalogs_keep_their_identity_and_isolate_berzerkers() -> None:
    first, geometry = mfm.roster_catalog("monster-mash")
    second, other_geometry = mfm.roster_catalog("cavalcade-shadow-bloodthirster")
    assert first.catalog_id != second.catalog_id
    assert replace(first, catalog_id=second.catalog_id) == second
    assert geometry == other_geometry
    for name in ("monster-mash", "cavalcade-shadow-bloodthirster"):
        base, original_geometry = mfm.retained_roster_catalog(name)
        expanded, records = mfm.roster_catalog(name)
        assert expanded.catalog_id == base.catalog_id
        assert all(sheet in expanded.datasheets for sheet in base.datasheets)
        assert all(record in records for record in original_geometry)
    assert mfm.roster_catalog("berzerkers") == mfm.retained_roster_catalog("berzerkers")
    court, court_geometry = mfm.roster_catalog("court-of-slaughter")
    stock, existing = mfm.retained_roster_catalog("court-of-slaughter")
    assert len(court.datasheets) == len(stock.datasheets) + 1
    assert len(court_geometry) == len(existing) + 1
    (rhino,) = tuple(sheet for sheet in court.datasheets if sheet not in stock.datasheets)
    assert rhino.name.casefold() == "chaos rhino"
    assert rhino not in first.datasheets
    assert not any(sheet.datasheet_id.startswith("csm-v1008:") for sheet in court.datasheets)
    assert not any(record.model_profile_id.startswith("csm-v1008:") for record in court_geometry)


def test_legion_review_covers_named_and_printed_damned_sources() -> None:
    from warhammer40k_core.engine.list_validation import (
        SHADOW_LEGION_ALLOWED_HERETIC_ASTARTES_NAMES,
    )

    audit = sources.source_audit("december-v1008-shadow-legion-csm-2026-12-17")
    named: set[str] = set()
    damned: set[str] = set()
    owner = "faction-app:chaos-space-marines"
    for observation in audit.observations:
        assert observation.owning_faction_source_id == owner
        assert observation.app_version == "1008"
        slug = observation.source_url.rsplit("/", 1)[-1]
        assert observation.source_id == f"{owner}:datasheet:{slug}"
        text = observation.operative_text
        assert "\nSTATS\n" not in text
        assert "\nIN ARMY LISTS\n" not in text
        assert text.count("\nKEYWORDS\n") == text.count("\nCOSTS\n") == 1
        section = text.split("\nKEYWORDS\n")[1].split("\nCOSTS\n")[0]
        if "DAMNED" in section.splitlines():
            damned.add(slug)
        else:
            named.add(slug.upper().replace("-", ""))

    # The solo Sorcerer is already bound by the earlier package.
    assert named == SHADOW_LEGION_ALLOWED_HERETIC_ASTARTES_NAMES - {"SORCERER"}
    assert damned == {
        "accursed-cultists",
        "cultist-firebrand",
        "cultist-mob",
        "dark-commune",
        "fellgor-beastmen",
        "traitor-enforcer",
        "traitor-guardsmen-squad",
    }
    assert len(damned) + len(named) == len(audit.observations) == 20


def test_december_runtime_sources_preserve_legacy_inventory() -> None:
    from warhammer40k_core.engine.faction_content.bundle import (
        combine_runtime_content_contributions,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        datasheets as chaos_daemons_datasheets,
    )

    previous = chaos_daemons_datasheets.runtime_contribution()
    december = chaos_daemons_datasheets.december_contribution()
    contribution = combine_runtime_content_contributions(
        contribution_id=previous.contribution_id,
        contributions=(previous, december),
    )
    source_ids = frozenset(
        (
            *(binding.source_id for binding in contribution.hit_roll_modifier_bindings),
            *(binding.source_id for binding in contribution.movement_budget_modifier_bindings),
            *(binding.source_id for binding in contribution.objective_control_modifier_bindings),
            *(binding.source_id for binding in contribution.weapon_profile_modifier_bindings),
            *(binding.source_id for binding in contribution.hook_bindings),
        )
    )

    sorcerer = "40k-app:v1008:chaos-space-marines:sorcerer"
    bell = (
        "review:gw-2026-12-09:chaos-daemons:p66:"
        "f260c49b87bb07bc0e11c42aa8dcf6bdfffd5dab9e938742bab011d20a80a834"
        ":reverberating-summons"
    )
    assert all(binding.source_id != sorcerer for binding in previous.hit_roll_modifier_bindings)
    assert all(binding.source_id != bell for binding in previous.unit_destroyed_hook_bindings)
    assert tuple(
        binding.modifier_id
        for binding in contribution.hit_roll_modifier_bindings
        if binding.source_id == sorcerer
    ) == ("000000938:prescience",)
    assert tuple(
        binding.hook_id
        for binding in contribution.unit_destroyed_hook_bindings
        if binding.source_id == bell
    ) == ("000001130:reverberating-summons",)
    prefix = "40k-app:v1008:chaos-daemons:"
    seed = prefix + "horticulous-slimux:000001466:seed-the-garden-of-nurgle"
    formless = prefix + "the-changeling:000001118:formless-horror"
    mischief = prefix + "the-changeling:000001118:mischief-and-confusion"
    fascination = prefix + "contorted-epitome:000001647:horrible-fascination"
    exploding = prefix + "blue-horrors:000002583:exploding-horrors"
    assert tuple(b.source_id for b in december.turn_end_hook_bindings) == (seed,)
    assert tuple(b.source_id for b in december.battle_shock_hook_bindings) == (formless,)
    assert tuple(b.source_id for b in december.shooting_target_restriction_hook_bindings) == (
        formless,
    )
    assert {b.source_id for b in december.shooting_phase_start_hook_bindings} == {
        mischief,
        fascination,
    }
    assert {b.source_id for b in december.hit_roll_modifier_bindings} == {
        sorcerer,
        mischief,
        fascination,
    }
    assert tuple(b.source_id for b in december.fight_unit_selected_grant_hook_bindings) == (
        exploding,
    )
    assert {b.source_id for b in december.mortal_wound_feel_no_pain_hook_bindings} == {
        fascination,
        exploding,
    }
    assert source_ids == frozenset(
        {
            chaos_daemons_datasheets.BLOODTHIRSTER_DAEMON_LORD_ABILITY_ID,
            chaos_daemons_datasheets.BLOODTHIRSTER_RELENTLESS_CARNAGE_ABILITY_ID,
            chaos_daemons_datasheets.SKARBRAND_RAGE_EMBODIED_ABILITY_ID,
            chaos_daemons_datasheets.LORD_OF_CHANGE_DAEMON_LORD_ABILITY_ID,
            chaos_daemons_datasheets.PLAGUEBEARERS_INFECTED_OUTBREAK_ABILITY_ID,
            chaos_daemons_datasheets.KEEPER_DAEMON_LORD_SLAANESH_ABILITY_ID,
            chaos_daemons_datasheets.ROTIGUS_DELUGE_ABILITY_ID,
            chaos_daemons_datasheets.NURGLINGS_MISCHIEF_MAKERS_ABILITY_ID,
            chaos_daemons_datasheets.POXBRINGER_FECULENT_DESPAIR_ABILITY_ID,
            sorcerer,
            bell,
            seed,
            formless,
            mischief,
            fascination,
            exploding,
        }
    )


@pytest.mark.parametrize("owner", ["monster-mash", "cavalcade-shadow-bloodthirster"])
def test_stock_daemon_attachments_match_december_mfm(owner: str) -> None:
    from warhammer40k_core.core.attachment_eligibility import AttachmentRole
    from warhammer40k_core.engine.army_points import catalog_with_mfm_attachment_allowances

    stock, _ = mfm.roster_catalog(owner)
    overlay = catalog_with_mfm_attachment_allowances(
        catalog=stock, faction_id="chaos-daemons", source_package=mfm.source_package()
    )
    assert stock == overlay
    for sheet_id, slug in (("000001462", "changecaster"), ("000001464", "fluxmaster")):
        sheet = stock.datasheet_by_id(sheet_id)
        (eligibility,) = sheet.attachment_eligibilities
        assert eligibility.role is AttachmentRole.LEADER
        assert tuple(target.bodyguard_datasheet_id for target in eligibility.targets) == (
            "000002583",
            "000002584",
        )
        for target in eligibility.targets:
            assert target.required_wargear_ids == ()
            assert target.source_ids == (
                "40k-app:v1008:chaos-daemons:" + slug,
                "gw-11e-mfm-2026-12:faction:chaos-daemons:unit:units-" + slug + ":leader",
            )
