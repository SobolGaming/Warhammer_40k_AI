"""Compare the independent component projection to both ordinary December catalog routes."""

import json
from dataclasses import dataclass, replace
from functools import cache
from math import isclose

import pytest
from tools.generate_december_blood_legions import load_candidate

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine import list_validation
from warhammer40k_core.engine import player_army_list as lists
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.datasheet_faction_access import DetachmentAllyAccess
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import disciple
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearBearerAssignment,
    WargearSelection,
)
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

S, T, B, C, H = "000004104", "000004105", "000004106", "000004107", "000004108"
LORD = "000002625"
ANGRON = "000002621"
DK = "khorne-daemonkin"
DISC = "disciple-of-khorne"
WE = "world-eaters"
BL = "BLOOD LEGIONS"
MFM = "gw-11e-mfm-2026-12"


@dataclass(frozen=True)
class Review:
    catalog: ArmyCatalog
    geometry: tuple[ModelGeometryCatalogRecord, ...]
    access: DetachmentAllyAccess

    def muster(self, request: ArmyMusterRequest) -> ArmyDefinition:
        return muster_army(catalog=self.catalog, request=request, model_geometries=self.geometry)

    def reject(self, request: ArmyMusterRequest, code: str) -> None:
        report = validate_roster_legality(
            catalog=self.catalog, request=request, model_geometries=self.geometry
        )
        assert code in {v.violation_code for v in report.violations}, report.violations
        with pytest.raises(ArmyMusteringError):
            self.muster(request)


@cache
def _review() -> Review:
    staged = load_candidate()
    base, geometry = prices.roster_catalog("berzerkers")
    lord = base.datasheet_by_id(LORD)
    faction = prices.source_package().faction_by_id(WE)
    (card,) = (d for d in faction.detachments if d.detachment_id == DK)
    assert card.force_disposition_id == "reconnaissance"
    paid = faction.enhancement_by_id(DISC)
    enhancement = EnhancementDefinition(
        DISC,
        paid.name,
        paid.source_id,
        points=paid.points,
        target_required_keywords=("LORD ON JUGGERNAUT",),
    )
    det = DetachmentDefinition(
        DK,
        card.name,
        WE,
        DK,
        detachment_point_cost=card.detachment_point_cost,
        force_disposition_ids=(card.force_disposition_id,),
        rule_source_ids=(staged.permission,),
        unit_datasheet_ids=tuple(s.datasheet_id for s in (*staged.sheets, lord)),
        enhancement_ids=(DISC,),
        source_ids=(card.source_id,),
    )
    access = DetachmentAllyAccess(
        staged.permission,
        det,
        BL,
        staged.sheets,
        MFM,
        (("incursion", 500), ("strike_force", 1000), ("onslaught", 1500)),
        (enhancement, lord),
        conversion_cap=disciple.disciple_cap_disposition,
    )
    pact = FactionDefinition("blood-legions", "Blood Legions", (BL,), source_ids=(staged.pact,))
    catalog = replace(
        base,
        catalog_id="isolated-december-blood-legions",
        datasheets=base.datasheets + staged.sheets,
        wargear=base.wargear + staged.gear,
        factions=(*base.factions, pact),
        detachments=(*base.detachments, det),
        enhancements=(*base.enhancements, enhancement),
    )
    return Review(catalog, geometry + staged.geometry, access)


@pytest.fixture(params=("berzerkers", "vehicle-zerkers"))
def review(request: pytest.FixtureRequest) -> Review:
    catalog, geometry = prices.roster_catalog(request.param, detachment_id=DK)
    owner, selected = list_validation.validate_detachment_selection(
        catalog=catalog, selection=DetachmentSelection(WE, (DK,))
    )
    (access,) = list_validation.default_datasheet_faction_access_registry().selected_ally_access(
        owner, selected
    )
    assert access == _review().access
    assert all(catalog.datasheet_by_id(s.datasheet_id) == s for s in access.members)
    return Review(catalog, geometry, access)


def _request(
    review: Review, *keys: str, paid: bool = False, attach: bool = False
) -> ArmyMusterRequest:
    cat = review.catalog
    units = tuple(
        UnitMusterSelection(
            f"u{i}",
            key.removesuffix("+"),
            tuple(
                ModelProfileSelection(
                    c.model_profile_id, c.max_models if key.endswith("+") else c.min_models
                )
                for c in cat.datasheet_by_id(key.removesuffix("+")).composition
            ),
        )
        for i, key in enumerate((ANGRON, LORD, *keys))
    )
    assert review.access.conversion
    request = ArmyMusterRequest(
        army_id="we",
        player_id="player-a",
        catalog_id=cat.catalog_id,
        source_package_id=cat.source_package_id,
        ruleset_id=cat.ruleset_id,
        detachment_selection=DetachmentSelection(WE, (DK,), (DISC,) if paid else ()),
        force_disposition_id="reconnaissance",
        unit_selections=units,
        attachment_declarations=(AttachmentDeclaration("u1", "u2"),) if attach else (),
        warlord_selection=WarlordSelection(
            units[0].model_profile_selections[0].model_profile_id, 1, "u0", "review:warlord"
        ),
        battle_size=BattleSize.STRIKE_FORCE,
        enhancement_assignments=(
            EnhancementAssignment(
                units[1].model_profile_selections[0].model_profile_id,
                1,
                DISC,
                "u1",
                review.access.conversion[0].source_id,
            ),
        )
        if paid
        else (),
        roster_legality_required=True,
    )
    result = calculate_mfm_army_points(catalog=cat, request=request)
    return replace(
        request,
        unit_points=result.roster_unit_point_values(),
        enhancement_point_values=result.roster_enhancement_point_values(),
        points_source_package_id=MFM,
    )


def test_unbound_candidate_rejected(review: Review, monkeypatch: pytest.MonkeyPatch) -> None:
    default = list_validation.default_datasheet_faction_access_registry()
    unbound = replace(default, detachment_bindings=())
    monkeypatch.setattr(
        list_validation, "default_datasheet_faction_access_registry", lambda: unbound
    )
    review.reject(_request(review, H), "unit_selection_invalid")


@pytest.mark.parametrize(("target", "cost"), [(C + "+", 190), (H + "+", 150)])
def test_disciple_and_real_allies(review: Review, target: str, cost: int) -> None:
    req = _request(review, target, S, T, B, B, paid=True, attach=True)
    prices_paid = calculate_mfm_army_points(catalog=review.catalog, request=req)
    assert prices_paid.total_points == 350 + 105 + 15 + 805 + cost
    army = review.muster(req)
    assert army.roster_legality_report.is_legal
    assert len(army.attached_units) == 1
    for n in range(1, 7):
        assert army.source_unit_by_id(f"we:u{n}").own_models[0].faction_keywords == (BL,)
    assert ArmyDefinition.from_payload(army.to_payload()).to_payload() == army.to_payload()
    review.reject(_request(review, target, attach=True), "attachment_declaration_invalid")


def test_actual_1005_and_wrong_bodyguard_rejected(review: Review) -> None:
    req = _request(review, C + "+", C + "+", S, T, paid=True)
    assert sum(p.points for p in req.unit_points if p.unit_selection_id not in {"u0", "u1"}) == 1005
    review.reject(req, "ally_points_exceeded")
    review.reject(_request(review, B, paid=True, attach=True), "attachment_declaration_invalid")


@pytest.mark.parametrize("uid", [S, T, B, C, H])
def test_only_exact_detachment_and_identity(review: Review, uid: str) -> None:
    req = _request(review, uid)
    assert review.muster(req).source_unit_by_id("we:u1").faction_keywords == ("WORLD EATERS",)
    review.reject(
        replace(
            req,
            detachment_selection=DetachmentSelection(WE, ("berzerker-warband",)),
            force_disposition_id="purge-the-foe",
        ),
        "unit_selection_invalid",
    )
    with pytest.raises(ListValidationError, match="Pact of Blood"):
        list_validation.validate_detachment_selection(
            catalog=review.catalog, selection=DetachmentSelection("blood-legions", (DK,))
        )
    sheets = tuple(
        replace(s, source_ids=("wrong:source",)) if s.datasheet_id == uid else s
        for s in review.catalog.datasheets
    )
    replace(review, catalog=replace(review.catalog, datasheets=sheets)).reject(
        req, "unit_selection_invalid"
    )


def _equipped(review: Review, uid: str, *selections: WargearSelection) -> ArmyMusterRequest:
    req = _request(review, uid)
    unit = replace(req.unit_selections[-1], wargear_selections=selections)
    return replace(req, unit_selections=(*req.unit_selections[:-1], unit))


@pytest.mark.parametrize("uid", [C, B])
def test_standard_and_instrument_need_different_regular_bearers(review: Review, uid: str) -> None:
    icon, instrument = (o for o in review.catalog.datasheet_by_id(uid).wargear_options if o.effects)
    assert (
        icon.model_profile_id
        == instrument.model_profile_id
        == uid + (":bloodcrusher" if uid == C else ":bloodletter")
    )
    first = uid + ":daemonic-icon"
    second = uid + ":instrument-of-chaos"
    flag = WargearSelection(
        icon.option_id,
        icon.model_profile_id,
        (first,),
        bearer_assignments=(WargearBearerAssignment(first, 1, 1),),
    )
    horn = WargearSelection(
        instrument.option_id,
        instrument.model_profile_id,
        (second,),
        bearer_assignments=(WargearBearerAssignment(second, 2, 1),),
    )
    models = review.muster(_equipped(review, uid, flag, horn)).source_unit_by_id("we:u2").own_models
    assert [m.wargear_ids[-1] for m in models if {first, second}.intersection(m.wargear_ids)] == [
        first,
        second,
    ]
    conflict = replace(horn, bearer_assignments=(WargearBearerAssignment(second, 1, 1),))
    with pytest.raises(ArmyMusteringError, match="unit selection is invalid") as err:
        review.muster(_equipped(review, uid, flag, conflict))
    assert "ineligible model" in str(err.value.__cause__)


def test_axe_swap_is_atomic(review: Review) -> None:
    swaps = tuple(
        WargearSelection(o.option_id, o.model_profile_id, o.allowed_wargear_ids)
        for o in review.catalog.datasheet_by_id(T).wargear_options
        if o.effects
    )
    assert len(swaps) == 2
    for swap, item in zip(swaps, ("bloodflail", "lash-of-khorne"), strict=True):
        model = review.muster(_equipped(review, T, swap)).source_unit_by_id("we:u2").own_models[0]
        assert set(model.wargear_ids) == {
            T + ":hellfire-breath",
            T + ":axe-of-khorne",
            T + ":" + item,
        }
        for single in swap.wargear_ids:
            with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                review.muster(_equipped(review, T, replace(swap, wargear_ids=(single,))))
    with pytest.raises(ArmyMusteringError):
        review.muster(_equipped(review, T, *swaps))


def test_hound_roles_and_provisional_geometry(review: Review) -> None:
    army = review.muster(_request(review, H + "+"))
    models = army.source_unit_by_id("we:u2").own_models
    assert len(models) == 10
    assert [m.model_profile_id for m in models if H + ":burning-roar" in m.wargear_ids] == [
        H + ":gore-hound"
    ]
    assert all(
        {H + ":collar-of-khorne", H + ":gore-drenched-fangs"}.issubset(m.wargear_ids)
        for m in models
    )
    staged = load_candidate()
    assert len(staged.geometry) == 8
    assert len(staged.gear) == 17
    assert sum(len(w.weapon_profiles) for w in staged.gear) == 15
    expected: dict[str, tuple[tuple[float, ...], float]] = {
        S: ((100,), 145),
        T: ((120, 92), 210),
        B: ((32,), 42),
        C: ((90, 52.5), 65),
        H: ((60, 35.5), 40),
    }
    for record in staged.geometry:
        size, height = expected[record.model_profile_id.split(":")[0]]
        base, estimate = record.evidence
        assert base.evidence_kind.value == "official_base_size"
        assert tuple(d for _, d in base.source_dimensions) == size
        assert estimate.evidence_kind.value == "user_supplied_estimate"
        assert estimate.reviewer_status.value == "provisional_estimate"
        assert estimate.source_dimensions == (("height", height),)
        assert isclose(record.height.height_inches, height / 25.4)


def test_native_and_allied_records_cannot_substitute_even_with_daemonkin(review: Review) -> None:
    native, geometry = prices.roster_catalog("monster-mash")
    original = native.to_payload()
    catalog = replace(
        review.catalog,
        datasheets=review.catalog.datasheets + native.datasheets,
        wargear=review.catalog.wargear + native.wargear,
        factions=review.catalog.factions + native.factions,
        army_rules=review.catalog.army_rules + native.army_rules,
        detachments=review.catalog.detachments + native.detachments,
        enhancements=review.catalog.enhancements + native.enhancements,
        stratagems=review.catalog.stratagems + native.stratagems,
    )
    mixed = replace(review, catalog=catalog, geometry=review.geometry + geometry)
    pairs = {S: "000001105", T: "000002582", B: "000001114", C: "000001115"}
    for ally, daemon in pairs.items():
        allied_request = _request(mixed, ally)
        assert mixed.muster(allied_request).roster_legality_report.is_legal
        native_sheet = native.datasheet_by_id(daemon)
        assert native_sheet.keywords.faction_keywords == ("LEGIONES DAEMONICA",)
        assert "SUMMONED" not in native_sheet.keywords.keywords
        allied_sheet = catalog.datasheet_by_id(ally)
        assert allied_sheet.keywords.faction_keywords == (BL,)
        assert "SUMMONED" in allied_sheet.keywords.keywords
        assert {a.name for a in allied_sheet.abilities if a.source_kind.value == "faction"} == {
            "Pact of Blood"
        }
        assert "The Shadow of Chaos" in {a.name for a in native_sheet.abilities}
        selected = allied_request.unit_selections[-1]
        with pytest.raises(ListValidationError, match="not legal for faction"):
            list_validation.validate_unit_selection_for_army(
                catalog=catalog,
                selection=selected,
                faction=catalog.faction_by_id("chaos-daemons"),
                detachment_selection=DetachmentSelection("chaos-daemons", ("daemonic-incursion",)),
            )
        mixed.reject(_request(mixed, daemon), "unit_selection_invalid")
    for uid, oc in ((B, 1), (pairs[B], 2)):
        assert all(
            m.characteristic(Characteristic.OBJECTIVE_CONTROL)
            == CharacteristicValue.from_raw(Characteristic.OBJECTIVE_CONTROL, oc)
            for m in catalog.datasheet_by_id(uid).model_profiles
        )
    for uid, attacks in ((T, 9), (pairs[T], 6)):
        (lash,) = (w for w in catalog.wargear if w.wargear_id == uid + ":lash-of-khorne")
        assert lash.weapon_profiles[0].attack_profile.fixed_attacks == attacks
    assert prices.roster_catalog("monster-mash")[0].to_payload() == original


def test_player_list_import_checks_paid_costs_before_muster(review: Review) -> None:
    req = _request(review, C + "+", S, T, B, B, paid=True, attach=True)
    units = tuple(
        lists.PlayerArmyListUnit(selection, points)
        for selection, points in zip(
            req.unit_selections, (350, 120, 190, 315, 310, 90, 90), strict=True
        )
    )
    roster = lists.PlayerArmyList(
        "isolated-995",
        "Isolated 995",
        WE,
        req.detachment_selection,
        "reconnaissance",
        BattleSize.STRIKE_FORCE,
        1465,
        units,
        lists.PlayerArmyListProvenance("isolated-test", "1008", "v1.7", MFM),
        attachment_declarations=req.attachment_declarations,
        enhancement_assignments=req.enhancement_assignments,
        warlord_selection=req.warlord_selection,
    )

    def imported(data: lists.PlayerArmyList) -> ArmyMusterRequest:
        parsed = lists.player_army_list_from_json_bytes(json.dumps(data.to_payload()).encode())
        return lists.army_muster_request_from_player_army_list(
            catalog=review.catalog, army_list=parsed, army_id="we", player_id="player-a"
        )

    assert imported(roster) == req
    assert review.muster(imported(roster)).roster_legality_report.is_legal
    underpaid = replace(
        roster,
        units=(units[0], replace(units[1], declared_points=105), *units[2:]),
        declared_total_points=1450,
    )
    with pytest.raises(lists.PlayerArmyListError, match="declared unit points"):
        imported(underpaid)


def test_damaged_scope_names_both_melee_modes_only(review: Review) -> None:
    (effect,) = review.catalog.datasheet_by_id(S).damaged_effects
    assert (effect.wounds_min, effect.wounds_max, effect.modifier) == (1, 7, 2)
    weapons = {w.wargear_id: w for w in review.catalog.wargear}
    melee = weapons[S + ":slaughter-and-carnage"].weapon_profiles
    assert (
        {p.name for p in melee}
        == set(effect.weapon_names)
        == {"Slaughter and Carnage - strike", "Slaughter and Carnage - sweep"}
    )
    assert all(
        p.name not in effect.weapon_names
        for p in weapons[S + ":bellow-of-endless-fury"].weapon_profiles
    )
    (penalty,) = review.catalog.datasheet_by_id(T).damaged_effects
    assert (penalty.wounds_min, penalty.wounds_max, penalty.modifier) == (1, 6, -1)


def test_real_allied_pricing_tiers_and_warlord_scope(review: Review) -> None:
    for uid, expected in ((T, [310, 310, 325]), (C, [95, 95, 115]), (C + "+", [190, 190, 210])):
        req = _request(review, uid, uid, uid)
        assert [
            p.points for p in req.unit_points if p.unit_selection_id not in {"u0", "u1"}
        ] == expected
        assert review.muster(req).roster_legality_report.is_legal
    for ordinal in (1, 2):
        req = _request(review, T, paid=True)
        unit = req.unit_selections[ordinal]
        leader = WarlordSelection(
            unit.model_profile_selections[0].model_profile_id,
            1,
            unit.unit_selection_id,
            "review:warlord",
        )
        review.reject(replace(req, warlord_selection=leader), "ally_warlord_forbidden")


@pytest.mark.parametrize("name", ["berzerkers", "vehicle-zerkers"])
def test_ordinary_exports_keep_their_identity(name: str) -> None:
    base, geometry = prices.roster_catalog(name)
    native = current_tournament_muster(name, army_id="we", player_id="player-a")
    before = muster_army(catalog=base, request=native.request, model_geometries=geometry)
    assert (
        sum(p.points for p in native.request.unit_points)
        + sum(p.points for p in native.request.enhancement_point_values)
        == 1990
    )
    expanded, _ = prices.roster_catalog(name, detachment_id=DK)
    assert expanded.catalog_id != base.catalog_id
    assert {s.datasheet_id for s in base.datasheets}.isdisjoint({S, T, B, C, H})
    assert all(d.detachment_id != DK for d in base.detachments)
    assert all(expanded.datasheet_by_id(s.datasheet_id) == s for s in base.datasheets)
    after = current_tournament_muster(name, army_id="we", player_id="player-a")
    assert after.request == native.request
    assert after.catalog == base
    assert after.model_geometries == geometry
    assert (
        muster_army(
            catalog=after.catalog, request=after.request, model_geometries=after.model_geometries
        ).to_payload()
        == before.to_payload()
    )


@pytest.mark.parametrize(
    "name", ["monster-mash", "cavalcade-shadow-bloodthirster", "court-of-slaughter", "anvanth-11th"]
)
def test_expansion_cannot_be_selected_for_another_owner(name: str) -> None:
    with pytest.raises(SourcePackageArtifactError, match="detachment"):
        prices.roster_catalog(name, detachment_id=DK)


def test_only_authenticated_conversion_is_excluded(review: Review) -> None:
    req = _request(review, C + "+", S, T, B, B, paid=True, attach=True)
    assert review.muster(req).roster_legality_report.is_legal
    (payment,) = req.enhancement_point_values
    review.reject(
        replace(req, enhancement_point_values=(replace(payment, points=10),)), "ally_source_invalid"
    )
    with pytest.raises(ArmyMusteringError, match="must belong to points_source_package_id"):
        replace(req, points_source_package_id="other-authority")
    (assignment,) = req.enhancement_assignments
    forged = MFM + ":forged"
    with pytest.raises(ArmyMusteringError, match="assignment source must match"):
        replace(req, enhancement_assignments=(replace(assignment, source_id=forged),))
    review.reject(
        replace(
            req,
            enhancement_assignments=(replace(assignment, source_id=forged),),
            enhancement_point_values=(replace(payment, source_id=forged),),
        ),
        "ally_source_invalid",
    )
    wrong_lord = replace(review.catalog.datasheet_by_id(LORD), source_ids=("forged:lord",))
    altered = replace(
        review.catalog,
        datasheets=tuple(
            wrong_lord if s.datasheet_id == LORD else s for s in review.catalog.datasheets
        ),
    )
    replace(review, catalog=altered).reject(req, "ally_bearer_invalid")
    unpaid = _request(review, C + "+", S, T, B, B)
    assert review.muster(unpaid).source_unit_by_id("we:u1").faction_keywords == ("WORLD EATERS",)
    over = _request(review, C + "+", C + "+", S, T, paid=True)
    tampered = tuple(
        replace(row, points=row.points - 5) if row.unit_selection_id == "u2" else row
        for row in over.unit_points
    )
    review.reject(replace(over, unit_points=tampered), "ally_source_invalid")
    review.reject(replace(over, roster_legality_required=False), "ally_points_exceeded")


def test_access_bound_to_exact_owner_and_permission(review: Review) -> None:
    req = _request(review, H)
    wrong = replace(
        review.catalog,
        detachments=tuple(
            replace(d, rule_source_ids=("wrong:permission",)) if d.detachment_id == DK else d
            for d in review.catalog.detachments
        ),
    )
    with pytest.raises(ListValidationError, match="differs from its source"):
        list_validation.validate_detachment_selection(
            catalog=wrong, selection=req.detachment_selection
        )
    forged = replace(
        review.catalog,
        datasheets=tuple(
            replace(s, keywords=replace(s.keywords, faction_keywords=("WORLD EATERS",)))
            if s.datasheet_id == H
            else s
            for s in review.catalog.datasheets
        ),
    )
    replace(review, catalog=forged).reject(req, "unit_selection_invalid")


def test_muster_supplement_preserves_existing_faction_bindings() -> None:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari import mustering

    registry = list_validation.default_datasheet_faction_access_registry()
    assert set(mustering.datasheet_faction_access_bindings()) <= set(registry.bindings)
    assert mustering.DISPARATE_PATHS_MUSTERING_CONSUMER_ID in registry.runtime_consumer_ids
    reference = _review()
    faction = reference.catalog.faction_by_id(WE)
    assert registry.selected_ally_access(faction, (reference.access.detachment,)) == (
        reference.access,
    )


def test_packaged_components_match_the_pinned_projection(review: Review) -> None:
    staged = load_candidate()
    assert all(item in review.catalog.wargear for item in staged.gear)
    assert all(record in review.geometry for record in staged.geometry)
    with pytest.raises(SourcePackageArtifactError, match="detachment"):
        prices.roster_catalog("berzerkers", detachment_id="forged-daemonkin")


def test_allied_collar_source_and_physical_bearers_with_disciple(review: Review) -> None:
    """Check the printed grant separately from the catalog's current execution status."""
    from warhammer40k_core.core.datasheet import CatalogAbilitySourceKind, CatalogAbilitySupport
    from warhammer40k_core.engine.catalog_rule_consumption import (
        CATALOG_IR_FEEL_NO_PAIN_SOURCE_CONSUMER_ID,
        catalog_rule_ir_consumers_for_rule,
    )
    from warhammer40k_core.engine.catalog_source_model_presence import (
        current_wargear_bearer_model_ids,
    )
    from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
    from warhammer40k_core.rules.rule_compiler import compile_rule_source_text
    from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleTargetKind, parameter_payload
    from warhammer40k_core.rules.source_data import RuleSourceText
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        datasheet_keyword_lexicon_2026_06_14 as lexicon,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_daemonkin_v1008 as pact,
    )

    page = "faction-app:blood-legions:datasheet:flesh-hounds"
    gear = H + ":collar-of-khorne"
    (card,) = (r for r in pact.source_audit().observations if r.source_id == page)
    assert card.app_version == "1008"
    sheet = review.catalog.datasheet_by_id(H)
    assert set(sheet.source_ids) == {
        page,
        "v1008:sha256:" + card.capture_sha256,
        MFM + ":faction:world-eaters:unit:blood-legions-flesh-hounds",
    }
    (collar,) = (a for a in sheet.abilities if a.ability_id == gear)
    assert collar.source_id == page
    assert collar.source_kind is CatalogAbilitySourceKind.WARGEAR
    assert collar.source_wargear_id == gear
    assert collar.support is CatalogAbilitySupport.GENERIC_RULE_IR
    assert collar.effect_description in card.operative_text.splitlines()
    rule = compile_rule_source_text(
        RuleSourceText.from_raw(
            objective_scope=ObjectiveRuleScope.NON_CORE_RULES,
            source_id=collar.source_id,
            raw_text=collar.effect_description,
        ),
        source_keyword_sequence_parts=lexicon.canonical_datasheet_keyword_sequence_parts(),
    ).rule_ir
    assert rule.is_supported
    assert rule.source_id == page
    assert collar.rule_ir_payload == rule.to_payload()
    (clause,) = rule.clauses
    assert clause.target is not None
    assert clause.target.kind is RuleTargetKind.THIS_MODEL
    (effect,) = clause.effects
    assert effect.kind is RuleEffectKind.GRANT_ABILITY
    assert parameter_payload(effect.parameters) == {
        "ability": "Feel No Pain",
        "attack_condition": "psychic_attack",
        "threshold": 3,
    }
    assert catalog_rule_ir_consumers_for_rule(rule) == (CATALOG_IR_FEEL_NO_PAIN_SOURCE_CONSUMER_ID,)

    request = _request(review, H, paid=True, attach=True)
    (price,) = (row for row in request.unit_points if row.unit_selection_id == "u2")
    assert price.points == 75
    army = review.muster(request)
    assert army.roster_legality_report.is_legal
    assert len(army.attached_units) == 1
    for current in (army, ArmyDefinition.from_payload(army.to_payload())):
        hounds = current.source_unit_by_id("we:u2")
        lord = current.source_unit_by_id("we:u1")
        assert lord.faction_keywords == hounds.faction_keywords == (BL,)
        assert collar in hounds.datasheet_abilities
        ids = hounds.own_model_ids()
        assert len(ids) == 5
        (gore,) = (m for m in hounds.own_models if m.model_profile_id == H + ":gore-hound")
        for present in (ids, tuple(mid for mid in ids if mid != gore.model_instance_id)):
            assert current_wargear_bearer_model_ids(
                unit=hounds, current_model_instance_ids=present, wargear_id=gear
            ) == tuple(sorted(present))
        assert (
            current_wargear_bearer_model_ids(
                unit=lord, current_model_instance_ids=lord.own_model_ids(), wargear_id=gear
            )
            == ()
        )
