"""Ordinary catalog boundary checks and synthetic World Eaters allies.

Synthetic fixtures remain outside the registered December supplement.

The initial shells are composition fixtures without weapons.
The bearer uses the ordinary December Lord, including his own geometry and wargear.
The detached registry substitutes test data only for the duration of each case.
"""

from dataclasses import replace
from functools import cache
from hashlib import sha256

import pytest
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.world_eaters_helpers import (
    _fixed_secondary_choice,
    _runtime_content_bundle,
)
from tests.phase11c_command_phase_helpers import complete_setup_through_gate
from tests.phase15c_fight_order_helpers import unit_placement_at

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetDefinition,
    ModelProfileDefinition,
    UnitCompositionDefinition,
)
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine import list_validation
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.datasheet_faction_access import (
    ConversionCapDisposition,
    DetachmentAllyAccess,
)
from warhammer40k_core.engine.effects import EffectExpirationBoundary, EffectExpirationKind
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
    disciple,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.phases.charge_modifier_ignore import charge_roll_modifiers_for_unit
from warhammer40k_core.engine.placement import create_deterministic_battlefield_scenario
from warhammer40k_core.engine.rules_units import (
    rules_unit_view_by_id,
    rules_unit_view_from_armies,
    rules_unit_view_with_retained_models,
)
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

WE = "world-eaters"
BL = "BLOOD LEGIONS"
DK = "khorne-daemonkin"
DISC = "disciple-of-khorne"
LORD = "lord-on-juggernaut"
MFM = "gw-11e-mfm-2026-12"
# Unregistered capture identity, for the isolated registry only.
RULE = "v1008:sha256:b0b5e9cd004ed9168f6e8a6784db93d21f744ffe0ae4df0a6eb4d7213870e254"
PAGES = {
    "bloodcrushers": "69957db5e7dede2dc4237c6557257995edaafacc905694278aabce42f1fee534",
    "bloodletters": "a93a6c52943022ec72d10fc743cb55e5ccf1ed09cc794751ed38d2bdc7ab7f98",
    "bloodthirster": "1aea3c4a2f311f8400f2946c1556942416084d26e3764d5566f4e93b64087770",
    "flesh-hounds": "cbc45dd2061a0e5b1918df81335450e7b6c7e70fe414fc0cbc1399d0551cd00d",
    "skarbrand": "b6e3b12da4e491ec3326ab6e35abbb6802bd56dd9da1732caa4a854d074532cd",
    LORD: "33370c7b6c5f04c0c6bf6d4e424ba97ac259dd4d65e6e4b75d28a841736f0d26",
}


def _shell(base: DatasheetDefinition, slug: str) -> DatasheetDefinition:
    # Only the allied composition shells are synthetic.
    dogs = slug == "flesh-hounds"
    name = slug.replace("-", " ").title()
    uid = "synthetic-" + slug if dogs else base.datasheet_id
    source: tuple[str, ...] = ("synthetic:v1008:" + PAGES[slug],)
    keywords = (*base.keywords.keywords, "SUMMONED")
    if dogs:
        keywords = ("BEAST", "CHAOS", "DAEMON", "FLESH HOUNDS", "KHORNE", "SUMMONED")
    profiles: list[ModelProfileDefinition] = []
    composition: list[UnitCompositionDefinition] = []
    for m in base.model_profiles:
        row = next(r for r in base.composition if r.model_profile_id == m.model_profile_id)
        label = m.name
        if dogs:
            label = "Gore Hound" if row.max_models == 1 else "Flesh Hounds"
            if row.max_models != 1:
                row = replace(row, min_models=4, max_models=9)
        pid = uid + ":" + label.lower().replace(" ", "-") if dogs else m.model_profile_id
        profiles.append(
            replace(
                m,
                model_profile_id=pid,
                name=label,
                source_ids=source,
                requires_geometry_record=False if dogs else m.requires_geometry_record,
            )
        )
        composition.append(replace(row, model_profile_id=pid))
    return replace(
        base,
        name=name,
        datasheet_id=uid,
        source_ids=source,
        keywords=replace(base.keywords, keywords=keywords, faction_keywords=(BL,)),
        model_profiles=tuple(profiles),
        composition=tuple(composition),
        max_unit_models=10 if dogs else base.max_unit_models,
        abilities=(),
        damaged_effects=(),
        attachment_eligibilities=(),
        wargear_options=(),
        mustering_options=(),
    )


@cache
def _geometry() -> tuple[ModelGeometryCatalogRecord, ...]:
    # Canonical geometry only for the native and four inherited composition IDs.
    return (
        *prices.roster_catalog("berzerkers")[1],
        *(
            g
            for g in prices.roster_catalog("monster-mash")[1]
            if g.model_profile_id.split(":")[0] in {T, S, C, B}
        ),
    )


@cache
def _data() -> tuple[ArmyCatalog, DetachmentAllyAccess]:
    catalog, _ = prices.roster_catalog("berzerkers")
    cd, _ = prices.roster_catalog("monster-mash")
    members = tuple(
        _shell(cd.datasheet_by_id(uid), slug)
        for slug, uid in (
            ("bloodcrushers", "000001115"),
            ("bloodletters", "000001114"),
            ("bloodthirster", "000002582"),
            ("skarbrand", "000001105"),
            ("flesh-hounds", "000001115"),
        )
    )
    lord = catalog.datasheet_by_id(J)
    faction = next(x for x in prices.source_package().factions if x.faction_id == WE)
    card = next(x for x in faction.detachments if x.detachment_id == DK)
    paid = next(x for x in card.enhancements if x.enhancement_id == DISC)
    enhancement = EnhancementDefinition(
        DISC,
        paid.name,
        paid.source_id,
        points=paid.points,
        target_required_keywords=("LORD ON JUGGERNAUT",),
    )
    assert card.force_disposition_id == "reconnaissance"
    det = DetachmentDefinition(
        DK,
        card.name,
        WE,
        DK,
        detachment_point_cost=card.detachment_point_cost,
        force_disposition_ids=(card.force_disposition_id,),
        rule_source_ids=(RULE,),
        unit_datasheet_ids=tuple(s.datasheet_id for s in (*members, lord)),
        enhancement_ids=(DISC,),
        source_ids=(card.source_id,),
    )
    assert det.detachment_point_cost == 2
    access = DetachmentAllyAccess(
        RULE,
        det,
        BL,
        members,
        MFM,
        (("incursion", 500), ("strike_force", 1000), ("onslaught", 1500)),
        (enhancement, lord),
        conversion_cap=disciple.disciple_cap_disposition,
    )
    merged = replace(
        catalog,
        catalog_id="synthetic-pact",
        datasheets=(*catalog.datasheets, *members),
        factions=(
            *catalog.factions,
            FactionDefinition(
                "blood-legions",
                "Blood Legions",
                (BL,),
                source_ids=(
                    "synthetic:v1008:9d8107951e4fb59c5f14afe6d4b9fab8cd3cb36e19b88f7b62f29bafc8a31217",
                ),
            ),
        ),
        detachments=(*catalog.detachments, det),
        enhancements=(*catalog.enhancements, enhancement),
    )
    return merged, access


@pytest.fixture
def catalog(monkeypatch: pytest.MonkeyPatch) -> ArmyCatalog:
    merged, access = _data()
    registry = replace(
        list_validation.default_datasheet_faction_access_registry(), detachment_bindings=(access,)
    )
    monkeypatch.setattr(
        list_validation, "default_datasheet_faction_access_registry", lambda: registry
    )
    return merged


T = "000002582"
S = "000001105"
C = "000001115"
B = "000001114"
H = "synthetic-flesh-hounds"
J = "000002625"
W = "000004103"


def _request(
    catalog: ArmyCatalog,
    size: BattleSize,
    ids: tuple[str, ...],
    *,
    disciple: bool = False,
    attach: bool = False,
    warlord: str = W,
) -> ArmyMusterRequest:
    units: list[UnitMusterSelection] = []
    for i, key in enumerate((warlord, *ids)):
        uid = key.removesuffix("+")
        sheet = catalog.datasheet_by_id(uid)
        units.append(
            UnitMusterSelection(
                f"u{i}",
                uid,
                tuple(
                    ModelProfileSelection(
                        c.model_profile_id, c.max_models if key.endswith("+") else c.min_models
                    )
                    for c in sheet.composition
                ),
            )
        )
    assignments: tuple[EnhancementAssignment, ...] = ()
    if disciple:
        assert ids[0] == J
        enhancement = next(x for x in catalog.enhancements if x.enhancement_id == DISC)
        assignments = (
            EnhancementAssignment(
                units[1].model_profile_selections[0].model_profile_id,
                1,
                DISC,
                "u1",
                enhancement.source_id,
            ),
        )
    req = ArmyMusterRequest(
        army_id="we",
        player_id="player-a",
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection(WE, (DK,), (DISC,) if disciple else ()),
        force_disposition_id="reconnaissance",
        unit_selections=tuple(units),
        attachment_declarations=(AttachmentDeclaration("u1", "u2"),) if attach else (),
        warlord_selection=WarlordSelection(
            units[0].model_profile_selections[0].model_profile_id, 1, "u0", "synthetic:warlord"
        ),
        battle_size=size,
        enhancement_assignments=assignments,
        roster_legality_required=True,
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=req)
    return replace(
        req,
        unit_points=cost.roster_unit_point_values(),
        enhancement_point_values=cost.roster_enhancement_point_values(),
        points_source_package_id=MFM,
    )


@pytest.mark.parametrize(
    ("size", "ids", "total"),
    [
        (BattleSize.INCURSION, (T, C + "+"), 500),
        (BattleSize.INCURSION, (S, C + "+"), 505),
        (BattleSize.STRIKE_FORCE, (T, T, C + "+", C + "+"), 1000),
        (BattleSize.STRIKE_FORCE, (T, S, C + "+", C + "+"), 1005),
        (BattleSize.ONSLAUGHT, (T, T, T, C, C + "+", B, B, B), 1500),
        (BattleSize.ONSLAUGHT, (T, T, T, C + "+", C + "+", B, B), 1505),
    ],
)
def test_cap(catalog: ArmyCatalog, size: BattleSize, ids: tuple[str, ...], total: int) -> None:
    request = _request(catalog, size, ids)
    costs = {p.unit_selection_id: p.points for p in request.unit_points}
    assert sum(costs.values()) - costs["u0"] == total
    if size is BattleSize.ONSLAUGHT:
        assert [costs[k] for k in ("u1", "u2", "u3")] == [310, 310, 325]
    if total % 500:
        report = validate_roster_legality(
            catalog=catalog, model_geometries=_geometry(), request=request
        )
        assert [v.violation_code for v in report.violations] == ["ally_points_exceeded"], (
            report.violations
        )
        with pytest.raises(ArmyMusteringError):
            muster_army(
                catalog=catalog,
                model_geometries=_geometry(),
                request=replace(request, roster_legality_required=False),
            )
    else:
        army = muster_army(catalog=catalog, model_geometries=_geometry(), request=request)
        assert army.roster_legality_report.is_legal
        assert army.unit_by_id("we:u1").own_models[0].faction_keywords == (BL,)


@pytest.mark.parametrize("target", [C, H])
def test_attached(catalog: ArmyCatalog, target: str) -> None:
    request = _request(catalog, BattleSize.STRIKE_FORCE, (J, target), disciple=True, attach=True)
    army = muster_army(catalog=catalog, model_geometries=_geometry(), request=request)
    assert len(army.attached_units) == 1
    bearer = army.source_unit_by_id("we:u1")
    assert bearer.datasheet_id == J
    assert bearer.own_models[0].faction_keywords == (BL,)
    assert [
        (a.ability_id, a.source_id)
        for a in bearer.datasheet_abilities
        if a.ability_id == "000008428"
    ] == [("000008428", "faction-app:world-eaters:army-rules")]
    assert army.attached_units[0].attachment_source_ids == (
        request.enhancement_assignments[0].source_id + ":leader",
    )


def _codes(catalog: ArmyCatalog, request: ArmyMusterRequest) -> set[str]:
    report = validate_roster_legality(
        catalog=catalog, request=request, model_geometries=_geometry()
    )
    return {v.violation_code for v in report.violations}


def test_requires_detachment_and_army_faction(catalog: ArmyCatalog) -> None:
    request = _request(catalog, BattleSize.STRIKE_FORCE, (C,))
    other = replace(
        request,
        detachment_selection=DetachmentSelection(WE, ("berzerker-warband",)),
        force_disposition_id="purge-the-foe",
    )
    assert "unit_selection_invalid" in _codes(catalog, other)
    with pytest.raises(ListValidationError, match="Pact of Blood"):
        list_validation.validate_detachment_selection(
            catalog=catalog, selection=DetachmentSelection("blood-legions", (DK,))
        )


def test_lookalike_sheet_and_detachment_denied(catalog: ArmyCatalog) -> None:
    request = _request(catalog, BattleSize.STRIKE_FORCE, (C,))
    wrong = replace(
        catalog,
        datasheets=tuple(
            replace(s, source_ids=("synthetic:wrong",)) if s.datasheet_id == C else s
            for s in catalog.datasheets
        ),
    )
    assert "unit_selection_invalid" in _codes(wrong, request)
    forged = replace(
        catalog,
        detachments=tuple(
            replace(d, rule_source_ids=("synthetic:wrong",)) if d.detachment_id == DK else d
            for d in catalog.detachments
        ),
    )
    with pytest.raises(ListValidationError, match="differs from its source"):
        list_validation.validate_detachment_selection(
            catalog=forged, selection=request.detachment_selection
        )


def test_ledger_cannot_discount_away_overage(catalog: ArmyCatalog) -> None:
    request = _request(catalog, BattleSize.INCURSION, (S, C + "+"))
    edited = tuple(
        replace(row, points=row.points - 5) if row.unit_selection_id == "u1" else row
        for row in request.unit_points
    )
    assert "ally_source_invalid" in _codes(catalog, replace(request, unit_points=edited))


@pytest.mark.parametrize(("uid", "paid"), [(J, True), (T, False), (J, False)])
def test_warlord_independent_of_attachment(catalog: ArmyCatalog, uid: str, paid: bool) -> None:
    request = _request(catalog, BattleSize.STRIKE_FORCE, (uid, C), disciple=paid)
    profile = request.unit_selections[1].model_profile_selections[0].model_profile_id
    request = replace(
        request, warlord_selection=WarlordSelection(profile, 1, "u1", "synthetic:warlord")
    )
    if paid or uid == T:
        assert "ally_warlord_forbidden" in _codes(catalog, request)
        with pytest.raises(ArmyMusteringError):
            muster_army(catalog=catalog, request=request, model_geometries=_geometry())
    else:
        army = muster_army(catalog=catalog, request=request, model_geometries=_geometry())
        assert army.unit_by_id("we:u1").faction_keywords == ("WORLD EATERS",)


@pytest.mark.parametrize(("target", "paid"), [(C, False), (H, False), (B, True)])
def test_attachment_requires_specific_grant_and_target(
    catalog: ArmyCatalog, target: str, paid: bool
) -> None:
    request = _request(catalog, BattleSize.STRIKE_FORCE, (J, target), disciple=paid, attach=True)
    assert "attachment_declaration_invalid" in _codes(catalog, request)


def test_unbound_conversion_remains_unresolved(
    catalog: ArmyCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = list_validation.default_datasheet_faction_access_registry()
    unbound = replace(registry, detachment_bindings=(replace(_data()[1], conversion_cap=None),))
    monkeypatch.setattr(
        list_validation, "default_datasheet_faction_access_registry", lambda: unbound
    )
    request = _request(catalog, BattleSize.INCURSION, (J, T, C), disciple=True)
    assert [p.points for p in request.unit_points] == [90, 105, 310, 95]
    assert [p.points for p in request.enhancement_point_values] == [15]
    assert _codes(catalog, request) == {"ally_points_unresolved"}


@pytest.mark.parametrize(("target", "ally_points", "models"), [(C + "+", 995, 6), (H, 880, 5)])
@pytest.mark.parametrize(("paid", "attached"), [(False, False), (True, False), (True, True)])
def test_disciple_owner_v1008_strike_force_cap(
    catalog: ArmyCatalog, target: str, ally_points: int, models: int, paid: bool, attached: bool
) -> None:
    """Owner observed 995 in v1008 on 2026-12-15. Both composition shells remain synthetic."""
    request = _owner_request(catalog, target, paid, attached)
    assert request.warlord_selection is not None
    assert request.warlord_selection.unit_selection_id == "u0"
    points = calculate_mfm_army_points(catalog=catalog, request=request)
    assert [p.total_points for p in points.unit_lines] == [
        350,
        105,
        315,
        310,
        90,
        90,
        190 if models == 6 else 75,
    ]
    assert [(e.target_unit_selection_id, e.points) for e in points.enhancement_lines] == (
        [("u1", 15)] if paid else []
    )
    assert points.total_points == ally_points + 350 + (120 if paid else 105)
    assert sum(p.total_points for p in points.unit_lines[2:]) == ally_points
    if paid:
        # At 880 the cap alone would not distinguish 880 from 1,000.
        assert (
            disciple.disciple_cap_disposition(
                _data()[1], points.unit_lines[1], points.enhancement_lines[0]
            )
            is ConversionCapDisposition.EXCLUDE_NATIVE_BEARER_AND_ENHANCEMENT
        )
    army = muster_army(catalog=catalog, model_geometries=_geometry(), request=request)
    assert army.roster_legality_report.is_legal
    lord = army.source_unit_by_id("we:u1")
    assert lord.datasheet_id == J
    assert lord.own_models[0].faction_keywords == (BL if paid else "WORLD EATERS",)
    assert len(army.source_unit_by_id("we:u6").own_models) == models
    assert len(army.attached_units) == int(attached)
    eligible = army_rule.eligible_blessings_unit_ids_for_army(army)
    if attached:
        assert army.attached_units[0].attached_unit_instance_id in eligible
    else:
        assert "we:u6" not in eligible


def _owner_request(
    catalog: ArmyCatalog, target: str, paid: bool, attached: bool
) -> ArmyMusterRequest:
    request = _request(
        catalog,
        BattleSize.STRIKE_FORCE,
        (J, S, T, B, B, target),
        disciple=paid,
        warlord="000002621",
    )
    if attached:
        return replace(request, attachment_declarations=(AttachmentDeclaration("u1", "u6"),))
    return request


def test_disciple_exclusion_requires_exact_origin_and_ledger(catalog: ArmyCatalog) -> None:
    req = _owner_request(catalog, C + "+", True, True)
    points = calculate_mfm_army_points(catalog=catalog, request=req)
    _, access = _data()
    assert access.conversion is not None
    enhancement, native = access.conversion
    page = next(
        p for p in prices.source_audit().observations if p.source_id == native.source_ids[0]
    )
    assert page.app_version == "1008"
    assert page.capture_sha256 == PAGES[LORD]
    unit = points.unit_lines[1]
    paid = points.enhancement_lines[0]
    unresolved = ConversionCapDisposition.UNRESOLVED
    for wrong in (
        replace(native, datasheet_id="synthetic-" + LORD),
        replace(native, source_ids=("synthetic:wrong",)),
        replace(native, keywords=replace(native.keywords, faction_keywords=(BL,))),
    ):
        assert (
            disciple.disciple_cap_disposition(
                replace(access, conversion=(enhancement, wrong)), unit, paid
            )
            is unresolved
        )
    for wrong_access in (
        replace(access, points_package_id="synthetic:other"),
        replace(access, detachment=replace(access.detachment, faction_id="blood-legions")),
        replace(access, detachment=replace(access.detachment, detachment_id="wrong")),
        replace(
            access,
            source_id="synthetic:other",
            detachment=replace(access.detachment, rule_source_ids=("synthetic:other",)),
        ),
        replace(access, conversion=(replace(enhancement, source_id="synthetic:wrong"), native)),
    ):
        assert disciple.disciple_cap_disposition(wrong_access, unit, paid) is unresolved
    for wrong_unit in (
        points.unit_lines[-1],
        replace(unit, mfm_unit_record_id="other"),
        replace(unit, base_points=100, total_points=100),
    ):
        assert disciple.disciple_cap_disposition(access, wrong_unit, paid) is unresolved
    for wrong_payment in (
        replace(paid, source_id="synthetic:wrong"),
        replace(paid, points=0),
        replace(paid, target_unit_selection_id="u6"),
        replace(paid, enhancement_id="other"),
    ):
        assert disciple.disciple_cap_disposition(access, unit, wrong_payment) is unresolved
    wrong_assignment = replace(req.enhancement_assignments[0], source_id="synthetic:wrong")
    with pytest.raises(ArmyMusteringError, match="assignment source must match"):
        replace(req, enhancement_assignments=(wrong_assignment,))
    wrong_price = tuple(
        replace(p, points=100) if p.unit_selection_id == "u1" else p for p in req.unit_points
    )
    assert "ally_source_invalid" in _codes(catalog, replace(req, unit_points=wrong_price))


@pytest.mark.parametrize("paid", [False, True])
def test_owner_v1008_strike_force_cap_negative(catalog: ArmyCatalog, paid: bool) -> None:
    # Owner-reported app v1008 warning on 2026-12-15, distinct from the printed FAQ.
    # "The combined points value of BLOOD LEGIONS allied units in you army (1,005)
    # has exceeded the limit (1,000)." The engine retains its own violation code.
    # With no Disciple, replace both ten-model Bloodletters units by six Bloodcrushers.
    request = _request(
        catalog,
        BattleSize.STRIKE_FORCE,
        (J, S, T, C + "+", C + "+"),
        warlord="000002621",
        disciple=paid,
    )
    assert bool(request.enhancement_point_values) == paid
    points = calculate_mfm_army_points(catalog=catalog, request=request)
    assert [p.total_points for p in points.unit_lines] == [350, 105, 315, 310, 190, 190]
    assert points.total_points == (1475 if paid else 1460)
    assert sum(p.total_points for p in points.unit_lines[2:]) == 1005
    assert _codes(catalog, request) == {"ally_points_exceeded"}
    with pytest.raises(ArmyMusteringError):
        muster_army(catalog=catalog, model_geometries=_geometry(), request=request)


@pytest.mark.parametrize("name", ["berzerkers", "vehicle-zerkers"])
def test_native_muster_unchanged(
    catalog: ArmyCatalog, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    native = current_tournament_muster(name, army_id="we", player_id="player-a")

    def payload() -> object:
        return muster_army(
            catalog=native.catalog, request=native.request, model_geometries=native.model_geometries
        ).to_payload()

    active = payload()
    registry = replace(
        list_validation.default_datasheet_faction_access_registry(), detachment_bindings=()
    )
    monkeypatch.setattr(
        list_validation, "default_datasheet_faction_access_registry", lambda: registry
    )
    assert payload() == active


def test_no_binding_no_admission(monkeypatch: pytest.MonkeyPatch) -> None:
    catalog, _ = _data()
    request = _request(catalog, BattleSize.STRIKE_FORCE, (C,))
    # The registered supplement rejects the synthetic detachment before unit selection.
    assert "detachment_selection_invalid" in _codes(catalog, request)
    registry = replace(
        list_validation.default_datasheet_faction_access_registry(), detachment_bindings=()
    )
    monkeypatch.setattr(
        list_validation, "default_datasheet_faction_access_registry", lambda: registry
    )
    assert "unit_selection_invalid" in _codes(catalog, request)


def test_matching_id_native_daemons_profile_cannot_substitute(catalog: ArmyCatalog) -> None:
    request = _request(catalog, BattleSize.STRIKE_FORCE, (C,))
    cd = prices.roster_catalog("monster-mash")[0]
    ids = {s.datasheet_id for s in cd.datasheets}
    wrong = replace(
        catalog,
        factions=catalog.factions + cd.factions,
        datasheets=tuple(s for s in catalog.datasheets if s.datasheet_id not in ids)
        + cd.datasheets,
        wargear=catalog.wargear + cd.wargear,
        army_rules=catalog.army_rules + cd.army_rules,
        detachments=catalog.detachments + cd.detachments,
        enhancements=catalog.enhancements + cd.enhancements,
        stratagems=catalog.stratagems + cd.stratagems,
        model_keyword_assignments=catalog.model_keyword_assignments + cd.model_keyword_assignments,
    )
    assert "unit_selection_invalid" in _codes(wrong, request)


def test_bearer_needs_native_source_and_exact_payment(catalog: ArmyCatalog) -> None:
    request = _request(catalog, BattleSize.STRIKE_FORCE, (J, C), disciple=True, attach=True)
    wrong = replace(
        catalog,
        datasheets=tuple(
            replace(s, source_ids=("synthetic:wrong",)) if s.datasheet_id == J else s
            for s in catalog.datasheets
        ),
    )
    assert "ally_bearer_invalid" in _codes(wrong, request)
    with pytest.raises(ArmyMusteringError, match="cover every assignment"):
        replace(request, enhancement_point_values=())
    unpaid = replace(
        request, enhancement_point_values=(replace(request.enhancement_point_values[0], points=0),)
    )
    assert {"ally_source_invalid", "attachment_declaration_invalid"} <= _codes(catalog, unpaid)


def _blessings_session(
    catalog: ArmyCatalog, target: str, *, full: bool = False
) -> LocalGameSession:
    """Stage synthetic formations through the setup gate; no deployment claim."""
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{layout}",
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        defender_player_id="player-b",
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="reconnaissance",
    )
    first = (
        _owner_request(catalog, target, True, True)
        if full
        else _request(
            catalog, BattleSize.STRIKE_FORCE, (J, target, target), disciple=True, attach=True
        )
    )
    second = replace(
        _request(catalog, BattleSize.STRIKE_FORCE, ()), player_id="player-b", army_id="beta"
    )
    config = GameConfig(
        game_id="synthetic-disciple",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=_geometry(),
        army_muster_requests=(first, second),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    lifecycle = GameLifecycle()
    lifecycle.start(config)
    state = lifecycle.state
    assert state is not None
    for request in (first, second):
        state.record_army_definition(
            muster_army(catalog=catalog, request=request, model_geometries=_geometry())
        )
        state.record_secondary_mission_choice(_fixed_secondary_choice(player_id=request.player_id))
    board = create_deterministic_battlefield_scenario(
        battlefield_id="synthetic-disciple",
        armies=tuple(state.army_definitions),
        battlefield_width_inches=mission.battlefield_width_inches,
        battlefield_depth_inches=mission.battlefield_depth_inches,
        terrain_features=mission.terrain_features,
    ).battlefield_state
    for army in state.army_definitions:
        for unit in army.units:
            uid = unit.unit_instance_id
            # Synthetic model footprints only. The leader occupies slot zero in the first group.
            x, y = {
                "we:u0": (5, 54),
                "we:u1": (10, 54),
                "we:u2": (23 if full else 10, 54),
                "we:u3": (30 if full else 26, 54),
                "we:u4": (6, 40),
                "we:u5": (25, 40),
                "we:u6": (10, 54),
                "beta:u0": (38, 5),
            }[uid]
            start = int(uid == ("we:u6" if full else "we:u2"))
            cols, dx, dy = (5, 1.6, 1.6) if uid in ("we:u4", "we:u5") else (3, 3.8, 2.7)
            poses = tuple(
                Pose.at(x + dx * (i % cols), y + dy * (i // cols))
                for i in range(start, start + len(unit.own_models))
            )
            board = board.with_unit_placement(
                unit_placement_at(unit, army_id=army.army_id, player_id=army.player_id, poses=poses)
            )
    state.record_battlefield_state(board)
    complete_setup_through_gate(state=state, decisions=lifecycle.decision_controller, config=config)
    _runtime_content_bundle(lifecycle)
    return LocalGameSession(lifecycle)


def _charge_bonus(session: LocalGameSession, uid: str) -> tuple[int, ...]:
    state = session.lifecycle.state
    assert state is not None
    bundle = _runtime_content_bundle(session.lifecycle)
    modifiers = charge_roll_modifiers_for_unit(
        state=state,
        ability_index=bundle.ability_indexes_by_player_id["player-a"],
        unit=rules_unit_view_by_id(state=state, unit_instance_id=uid),
        runtime_modifier_registry=bundle.runtime_modifier_registry,
    )
    assert all(m.source_id == army_rule.SOURCE_RULE_ID for m in modifiers)
    return tuple(m.operand for m in modifiers)


@pytest.mark.parametrize("target", [C, H])
@pytest.mark.parametrize("full", [False, True])
def test_disciple_round_activation_charge_and_expiry(
    catalog: ArmyCatalog, target: str, full: bool
) -> None:
    session = _blessings_session(
        catalog, target + "+" if full and target == C else target, full=full
    )
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("player-a")
    assert army is not None
    attached = army.attached_units[0].attached_unit_instance_id
    assert army.source_unit_by_id("we:u6" if full else "we:u2").datasheet_id == target
    if not full:
        assert army.unit_by_id("we:u3").datasheet_id == target
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    if full:
        # Resolve Angron's sequencing through ordinary choices first.
        choices = ContinuationChoices()
        for i in range(8):
            ids = [option.option_id for option in request.options]
            if (
                request.actor_id == "player-a"
                and "world_eaters:blessings:unbridled_bloodlust" in ids
            ):
                break
            option = (
                ids[0]
                if request.decision_type == "resolve_sequencing_order"
                else choices.choose_option(request=request)
            )
            result = session.submit_option(
                request_id=request.request_id, result_id=f"sequence-{i}", option_id=option
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID
            request = session.advance_until_decision_or_terminal().decision_request
            assert request is not None
        else:
            pytest.fail("No Blessings choice after Angron sequencing")
    assert request.actor_id == "player-a"
    assert request.decision_type == "select_faction_rule_battle_round_option"
    assert _charge_bonus(session, attached) == ()
    status = session.submit_option(
        request_id=request.request_id,
        result_id="activate-disciple",
        option_id="world_eaters:blessings:unbridled_bloodlust",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    (effect,) = (
        e for e in state.persisting_effects if e.source_rule_id == army_rule.SOURCE_RULE_ID
    )
    assert set(effect.target_unit_instance_ids) == {"we:u0", attached}
    assert _charge_bonus(session, attached) == (1,)
    assert _charge_bonus(session, "we:u0") == (1,)
    for other in ("we:u2", "we:u3", "we:u4", "we:u5") if full else ("we:u3",):
        assert _charge_bonus(session, other) == ()
    assert_exact_replay(session)
    # Exercise the actual end-round expiry operation on a separate restored copy.
    restored = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    for viewer in ("player-a", "player-b"):
        assert session.view(viewer_player_id=viewer) == restored.view(viewer_player_id=viewer)
    assert _charge_bonus(restored, attached) == (1,)
    copy = restored.lifecycle.state
    assert copy is not None
    expired = copy.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(
            expiration_kind=EffectExpirationKind.END_BATTLE_ROUND, battle_round=1
        )
    )
    assert effect in expired
    assert _charge_bonus(restored, attached) == ()
    assert _charge_bonus(restored, "we:u3") == ()


def test_invalid_blessing_or_attachment_cannot_extend_to_allies(catalog: ArmyCatalog) -> None:
    request = _request(catalog, BattleSize.STRIKE_FORCE, (J, C), disciple=True, attach=True)
    army = muster_army(catalog=catalog, request=request, model_geometries=_geometry())
    uid = army.attached_units[0].attached_unit_instance_id
    original = rules_unit_view_from_armies(armies=(army,), unit_instance_id=uid)
    lord = army.unit_by_id("we:u1")
    (model,) = lord.own_models
    assert army_rule.rules_unit_has_blessings(original, army)
    foreign = muster_army(
        catalog=catalog,
        request=replace(request, army_id="other", player_id="player-b"),
        model_geometries=_geometry(),
    )
    assert not army_rule.rules_unit_has_blessings(original, foreign)
    assert not army_rule.rules_unit_has_blessings(original, replace(army, player_id="player-b"))
    (assignment,) = army.enhancement_assignments
    for wrong_assignment in (
        replace(assignment, model_index=2),
        replace(assignment, model_profile_id="foreign-profile"),
    ):
        assert not army_rule.rules_unit_has_blessings(
            original, replace(army, enhancement_assignments=(wrong_assignment,))
        )

    dead = replace(lord, own_models=(replace(model, wounds_remaining=0),))
    after = replace(army, units=tuple(dead if u == lord else u for u in army.units))
    assert not army_rule.rules_unit_has_blessings(original, after)
    # Retention preserves a component for other rules, but cannot keep its bearer alive.
    retained = rules_unit_view_with_retained_models(
        view=rules_unit_view_from_armies(armies=(after,), unit_instance_id=uid),
        retained_model_ids=(model.model_instance_id,),
    )
    assert any(c.unit == dead for c in retained.rules_present_components)
    assert not army_rule.rules_unit_has_blessings(retained, after)

    (formation,) = army.attached_units
    bearer = army.source_unit_by_id("we:u1")
    (ability,) = (a for a in bearer.datasheet_abilities if a.ability_id == "000008428")
    assert formation.attached_unit_instance_id in army_rule.eligible_blessings_unit_ids_for_army(
        army
    )
    for invalid in (
        replace(ability, ability_id="000008429"),
        replace(ability, source_id="synthetic:lookalike"),
        replace(ability, source_kind=CatalogAbilitySourceKind.DATASHEET),
        replace(ability, source_id=army_rule.SOURCE_RULE_ID),
    ):
        wrong = replace(
            army,
            units=tuple(
                replace(
                    u,
                    datasheet_abilities=tuple(
                        invalid if a == ability else a for a in u.datasheet_abilities
                    ),
                )
                if u == bearer
                else u
                for u in army.units
            ),
        )
        assert army_rule.eligible_blessings_unit_ids_for_army(wrong) == ("we:u0",)
    wrong = replace(
        army,
        attached_units=(replace(formation, attachment_source_ids=("synthetic:wrong-leader",)),),
    )
    assert army_rule.eligible_blessings_unit_ids_for_army(wrong) == ("we:u0",)


# SHA-256 of individual shared lines in the retained v1008 Blood Legions pages.
# Compare with the registered Daemons page and its existing compiled descriptor.
# These are comparison pins only. They confer no catalog or source authority.
_ICON = "4212a82b9b995469e17484a2fc5c370d05c5a00de2a13cdbed1b7d557c1faff6"
_INSTRUMENT = "fb340cdad350805144ae177d08600068f745b774d52f391c7cbabce972682856"
_SHARED = {
    C: {
        C + ":brass-stampede": "3194a9e7a1d0c5256a094a71ac2740eb824d8fc6a6b6d4b224f49d9371bd3bb3",
        C + ":daemonic-icon": _ICON,
        C + ":instrument-of-chaos": _INSTRUMENT,
    },
    B: {
        B + ":bane-of-cowards": "d47f48a4d3f496b29d7221fefd6fcc4549cf41c19af5975a2a4b756e4cb29a98",
        B + ":daemonic-icon": _ICON,
        B + ":instrument-of-chaos": _INSTRUMENT,
    },
    S: {S + ":murderlust": "3b962e189ef91e2b01437ddb03958de07878e5e4ac8cdc68de92ab016cae37f1"},
}


def _equivalent_components(
    shell: DatasheetDefinition, source: DatasheetDefinition
) -> DatasheetDefinition:
    uid = source.datasheet_id
    assert shell.datasheet_id == uid
    slug = {C: "bloodcrushers", B: "bloodletters", S: "skarbrand"}[uid]
    assert shell.source_ids == ("synthetic:v1008:" + PAGES[slug],)
    (page,) = (
        row
        for row in prices.source_audit().observations
        if row.source_id == "faction-app:chaos-daemons:datasheet:" + slug
    )
    assert page.app_version == "1008"
    selected = tuple(a for a in source.abilities if a.ability_id in _SHARED[uid])
    assert len(selected) == len(_SHARED[uid])
    for descriptor in selected:
        # The historical compiler uses ASCII for these two punctuation characters.
        line = descriptor.effect_description.replace("'", "\u2019").replace(
            "Battle-shocked", "Battle\u2011shocked"
        )
        assert page.operative_text.splitlines().count(line) == 1
        assert sha256(line.encode()).hexdigest() == _SHARED[uid][descriptor.ability_id]
        assert descriptor.support is CatalogAbilitySupport.GENERIC_RULE_IR
        assert descriptor.rule_ir_payload is not None
    profiles = shell.model_profiles
    if uid == B:
        # Both Bloodreaper and Bloodletter have OC 1 in the Blood Legions view.
        profiles = tuple(
            replace(
                p,
                characteristics=tuple(
                    CharacteristicValue.from_raw(Characteristic.OBJECTIVE_CONTROL, 1)
                    if c.characteristic is Characteristic.OBJECTIVE_CONTROL
                    else c
                    for c in p.characteristics
                ),
            )
            for p in profiles
        )
    return replace(
        shell, abilities=selected, model_profiles=profiles, wargear_options=source.wargear_options
    )


def test_ordinary_catalog_daemonkin_source_boundary() -> None:
    """The normal catalogs do not turn MFM-only rows into legal World Eaters sheets."""
    member_ids = {C, B, T, S, "000001112"}
    faction = next(x for x in prices.source_package().factions if x.faction_id == WE)
    assert {r.record_id for r in faction.units if r.source_section_id == "blood-legions"} == {
        "blood-legions-" + slug for slug in PAGES if slug != LORD
    }
    assert not any(
        row.source_id.startswith("faction-app:blood-legions:")
        for row in prices.source_audit().observations
    )
    for roster in ("berzerkers", "vehicle-zerkers"):
        we_catalog, _ = prices.roster_catalog(roster)
        assert not member_ids.intersection(s.datasheet_id for s in we_catalog.datasheets)
        with pytest.raises(ListValidationError):
            list_validation.validate_detachment_selection(
                catalog=we_catalog, selection=DetachmentSelection(WE, (DK,))
            )
    for name, expected in (
        ("monster-mash", {"bloodletters": 100, "skarbrand": 330}),
        (
            "cavalcade-shadow-bloodthirster",
            {
                "bloodcrushers-1": 210,
                "bloodcrushers-2": 210,
                "bloodcrushers-3": 250,
                "bloodthirster": 310,
            },
        ),
    ):
        native = current_tournament_muster(name, army_id="cd", player_id="player-a")
        army = muster_army(
            catalog=native.catalog, request=native.request, model_geometries=native.model_geometries
        )
        assert army.roster_legality_report.is_legal
        assert {
            p.unit_selection_id: p.points
            for p in army.unit_points
            if p.unit_selection_id in expected
        } == expected
        for key in expected:
            assert army.source_unit_by_id("cd:" + key).faction_keywords == ("LEGIONES DAEMONICA",)


def test_synthetic_equivalent_components_reprice_and_keep_bearers_distinct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bind seven unchanged descriptors only in this test, never the Daemons auras."""
    base, access = _data()
    monster = current_tournament_muster("monster-mash", army_id="monster", player_id="player-a")
    cavalry = current_tournament_muster(
        "cavalcade-shadow-bloodthirster", army_id="cavalry", player_id="player-a"
    )
    cd = monster.catalog
    assert cd.datasheet_by_id(C) == cavalry.catalog.datasheet_by_id(C)
    variants = {
        u: _equivalent_components(base.datasheet_by_id(u), cd.datasheet_by_id(u)) for u in _SHARED
    }
    gear = {
        wid
        for s in variants.values()
        for opt in s.wargear_options
        for wid in opt.allowed_wargear_ids
    }
    catalog = replace(
        base,
        datasheets=tuple(variants.get(s.datasheet_id, s) for s in base.datasheets),
        wargear=(*base.wargear, *(w for w in cd.wargear if w.wargear_id in gear)),
    )
    policy = replace(access, members=tuple(variants.values()))
    registry = replace(
        list_validation.default_datasheet_faction_access_registry(), detachment_bindings=(policy,)
    )
    monkeypatch.setattr(
        list_validation, "default_datasheet_faction_access_registry", lambda: registry
    )
    request = _request(catalog, BattleSize.STRIKE_FORCE, (C + "+", C + "+", C + "+", B, S))
    selections = tuple(x for x in cavalry.request.unit_selections if x.datasheet_id == C) + tuple(
        x for x in monster.request.unit_selections if x.datasheet_id in (B, S)
    )
    by_key = {x.unit_selection_id: x for x in selections}
    ordered = ("bloodcrushers-1", "bloodcrushers-2", "bloodcrushers-3", "bloodletters", "skarbrand")
    request = replace(
        request,
        unit_selections=(
            request.unit_selections[0],
            *(replace(by_key[key], unit_selection_id=f"u{i}") for i, key in enumerate(ordered, 1)),
        ),
    )
    army = muster_army(catalog=catalog, request=request, model_geometries=_geometry())
    assert army.roster_legality_report.is_legal
    assert [p.points for p in army.unit_points] == [90, 190, 190, 210, 90, 315]
    for i, uid in enumerate((C, C, C, B, S), 1):
        unit = army.unit_by_id(f"we:u{i}")
        assert unit.faction_keywords == (BL,)
        assert "SUMMONED" in unit.keywords
        assert {a.ability_id for a in unit.datasheet_abilities} == set(_SHARED[uid])
        for a in unit.datasheet_abilities:
            assert a in cd.datasheet_by_id(uid).abilities
        if uid == S:
            continue
        icon, instrument = (uid + ":daemonic-icon", uid + ":instrument-of-chaos")
        for item in (icon, instrument):
            assert sum(item in model.wargear_ids for model in unit.own_models) == 1
        assert all(not {icon, instrument}.issubset(m.wargear_ids) for m in unit.own_models)
    for cat, oc in ((cd, 2), (catalog, 1)):
        assert [
            c.raw
            for p in cat.datasheet_by_id(B).model_profiles
            for c in p.characteristics
            if c.characteristic is Characteristic.OBJECTIVE_CONTROL
        ] == [oc, oc]


def test_daemonkin_text_matches_do_not_admit_incompatible_profiles() -> None:
    # Shared text only. Neither December Daemons roster supplies a Hounds profile.
    (hounds,) = (
        row
        for row in prices.source_audit().observations
        if row.source_id == "faction-app:chaos-daemons:datasheet:flesh-hounds"
    )
    assert hounds.app_version == "1008"
    shared_hound_lines = {
        "dd155389afcf219f676cea3e548341d6b6639e08690d820d6788deb349b0a5e9",  # Collar
        "a02fe3cd151bd69592d83afb59e3ed4062241b02dcaf0487690b01d3bec34a56",  # Hunters
    }
    assert shared_hound_lines <= {
        sha256(line.encode()).hexdigest() for line in hounds.operative_text.splitlines()
    }
    for name in ("monster-mash", "cavalcade-shadow-bloodthirster"):
        cd, _ = prices.roster_catalog(name)
        assert "000001112" not in {s.datasheet_id for s in cd.datasheets}
        # The allied Lash has nine attacks. The native profile must stay at six.
        (lash,) = (g for g in cd.wargear if g.wargear_id == T + ":lash-of-khorne")
        assert lash.weapon_profiles[0].attack_profile.fixed_attacks == 6
        (carnage,) = (
            a for a in cd.datasheet_by_id(T).abilities if a.ability_id == T + ":relentless-carnage"
        )
        assert sha256(carnage.effect_description.encode()).hexdigest() == (
            "686674f3e37a9e8933d7ea9e303c1876100a7a6d90a13e014ab4efd2c08b49c4"
        )
        # The separate Chaos Daemons Fight-end hook cannot be imported by copying a descriptor.
        assert carnage.rule_ir_payload is None
        assert T not in _SHARED
