"""December prices, real loadouts and roster legality for the two EC candidates."""

from dataclasses import replace

import pytest

from tests.factions.emperors_children.december_muster import BRUTES, HOST, muster_config
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.list_validation import (
    DetachmentSelection,
    validate_detachment_selection,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    ec_detachments_v1008 as cards,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as december,
)


@pytest.mark.parametrize(
    ("seat", "enhancement", "detachment", "disposition", "units", "attached", "costs"),
    [
        (
            0,
            "euphoric-crown",
            BRUTES,
            "take-and-hold",
            14,
            3,
            {"cacophonic-accompaniment": 20, "frenzied-ferocity": 15},
        ),
        (1, "euphoric-crown", HOST, "reconnaissance", 15, 5, {"euphoric-crown": 20}),
        (1, "howling-plate", HOST, "reconnaissance", 15, 5, {"howling-plate": 20}),
    ],
    ids=["elegant-brutes", "frenzied-host-crown", "frenzied-host-plate"],
)
def test_december_strike_force(
    seat: int,
    enhancement: str,
    detachment: str,
    disposition: str,
    units: int,
    attached: int,
    costs: dict[str, int],
) -> None:
    config = muster_config(enhancement)
    catalog = config.army_catalog
    assert catalog is not None
    request = config.army_muster_requests[seat]
    assert request.points_source_package_id == "gw-11e-mfm-2026-12"
    assert request.roster_legality_required
    prices = calculate_mfm_army_points(catalog=catalog, request=request)
    assert prices.total_points == 2000
    assert {row.enhancement_id: row.points for row in prices.enhancement_lines} == costs
    army = muster_army(catalog=catalog, request=request, model_geometries=config.model_geometries)
    assert army.detachment_selection.detachment_ids == (detachment,)
    assert army.force_disposition_id == disposition
    assert army.roster_legality_report.is_legal
    assert len(army.units) == units
    assert len(army.attached_units) == attached
    assert army.warlord_selection is not None
    assert army.warlord_selection.unit_selection_id == "fulgrim"
    assert ArmyDefinition.from_payload(army.to_payload()) == army


def test_kakophonist_cannot_join_the_upgraded_squad() -> None:
    config = muster_config()
    assert config.army_catalog is not None
    request = config.army_muster_requests[0]
    redirected = tuple(
        replace(a, bodyguard_unit_selection_id="terminators-2")
        if a.source_unit_selection_id == "lord-kakophonist-1"
        else a
        for a in request.attachment_declarations
    )
    report = validate_roster_legality(
        catalog=config.army_catalog,
        request=replace(request, attachment_declarations=redirected),
        model_geometries=config.model_geometries,
    )
    assert {v.violation_code for v in report.violations} == {
        "attached_squad_enhancement_limit_exceeded"
    }


@pytest.mark.parametrize(
    ("seat", "enhancement", "wrong_unit", "code"),
    [
        (0, "cacophonic-accompaniment", "lord-exultant", "enhancement_target_keyword_required"),
        (0, "frenzied-ferocity", "tormentors", "enhancement_target_unit_keyword_required"),
        (1, "euphoric-crown", "lord-kakophonist-1", "enhancement_target_keyword_required"),
        (1, "howling-plate", "lord-kakophonist-2", "enhancement_target_keyword_required"),
    ],
)
def test_candidate_bearer_is_restricted(
    seat: int, enhancement: str, wrong_unit: str, code: str
) -> None:
    config = muster_config(enhancement if seat else "euphoric-crown")
    assert config.army_catalog is not None
    request = config.army_muster_requests[seat]
    (target,) = (u for u in request.unit_selections if u.unit_selection_id == wrong_unit)
    wrong_bearer = replace(
        request,
        enhancement_assignments=tuple(
            replace(
                a,
                target_unit_selection_id=wrong_unit,
                model_profile_id=target.model_profile_selections[0].model_profile_id,
            )
            if a.enhancement_id == enhancement
            else a
            for a in request.enhancement_assignments
        ),
        enhancement_point_values=tuple(
            replace(p, target_unit_selection_id=wrong_unit)
            if p.enhancement_id == enhancement
            else p
            for p in request.enhancement_point_values
        ),
    )
    report = validate_roster_legality(
        catalog=config.army_catalog, request=wrong_bearer, model_geometries=config.model_geometries
    )
    assert {(v.violation_code, v.unit_selection_id) for v in report.violations} == {
        (code, wrong_unit)
    }


@pytest.mark.parametrize(
    ("key", "dp", "dispositions", "prices"),
    [
        ("carnival-of-excess", 3, ("disruption", "priority-assets"), (10, 15, 35, 35)),
        ("peerless-bladesmen", 2, ("priority-assets",), (25, 25, 15, 30)),
        ("rapid-evisceration", 2, ("disruption",), (35, 35, 20, 25)),
        ("slaaneshs-chosen", 1, ("purge-the-foe",), (15, 20, 25, 15)),
    ],
)
def test_december_prices_do_not_authorize_rule_execution(
    key: str, dp: int, dispositions: tuple[str, ...], prices: tuple[int, ...]
) -> None:
    package = december.source_package()
    assert package.source_version == "v1.7"
    faction = package.faction_by_id(cards.FACTION)
    (row,) = (d for d in faction.detachments if d.detachment_id == key)
    assert row.source_id == f"gw-11e-mfm-2026-12:faction:emperors-children:detachment:{key}"
    assert row.detachment_point_cost == dp
    assert row.allowed_force_disposition_ids == dispositions
    assert tuple(e.points for e in row.enhancements) == prices
    owner = "legions-of-excess" if key == "carnival-of-excess" else "emperors-children"
    assert f"faction-app:{owner}:detachment:{key}" not in cards.source_audit().selected_source_ids

    base, _ = december.roster_catalog("court-of-slaughter")
    catalog = cards.detachment_catalog(base)
    with pytest.raises(ListValidationError, match="detachment_id was not found"):
        validate_detachment_selection(
            catalog=catalog, selection=DetachmentSelection(cards.FACTION, (key,))
        )
    assert {e.enhancement_id for e in row.enhancements}.isdisjoint(
        e.enhancement_id for e in catalog.enhancements
    )


@pytest.mark.parametrize("cargo", ["tormentors", "flawless-blades-2"])
def test_rapid_rhino_manifest_and_price(cargo: str) -> None:
    from tests.factions.emperors_children.december_muster import rapid_transport_config
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_rhino_v1008 as rhino

    config = rapid_transport_config(cargo=(cargo,))
    catalog = config.army_catalog
    assert catalog is not None
    sheet = catalog.datasheet_by_id(rhino.RHINO)
    assert rhino.advance_disembark_grant() in sheet.abilities
    assert sheet.keywords.faction_keywords == ("EMPEROR'S CHILDREN",)
    (obs,) = rhino.source_audit().observations
    assert obs.app_version == "1008"
    assert rhino.advance_disembark_grant().effect_description in obs.operative_text
    request = config.army_muster_requests[0]
    report = validate_roster_legality(
        catalog=catalog, request=request, model_geometries=config.model_geometries
    )
    if cargo == "tormentors":
        assert report.is_legal, report.violations
        assert calculate_mfm_army_points(catalog=catalog, request=request).total_points == 1990
    else:
        assert {(v.violation_code, v.unit_selection_id) for v in report.violations} == {
            ("transport_manifest_cargo_ineligible", cargo)
        }


def test_post_advance_disembark_rejects_fall_back_and_forged_source() -> None:
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.transport_disembark_state import (
        DisembarkModeKind,
        TransportMovementStatus,
        TransportRestrictionOverride,
        TransportRestrictionOverrideKind,
        validate_disembark_mode_status,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_rhino_v1008 as rhino

    permission = TransportRestrictionOverride(
        TransportRestrictionOverrideKind.RAPID_MOVEMENT_GRANT, rhino.SOURCE
    )
    with pytest.raises(GameLifecycleError, match="Invalid Rapid Disembark movement grant"):
        validate_disembark_mode_status(
            disembark_mode=DisembarkModeKind.ASSAULT_DISEMBARK,
            transport_movement_status=TransportMovementStatus.ADVANCE,
            restriction_overrides=(permission,),
        )
    for status, override in (
        (TransportMovementStatus.FALL_BACK, permission),
        (TransportMovementStatus.NORMAL_MOVE, permission),
        (TransportMovementStatus.ADVANCE, replace(permission, source_rule_id="wrong-source")),
    ):
        with pytest.raises(GameLifecycleError, match="Invalid Rapid Disembark movement grant"):
            validate_disembark_mode_status(
                disembark_mode=DisembarkModeKind.RAPID_DISEMBARK,
                transport_movement_status=status,
                restriction_overrides=(override,),
            )
