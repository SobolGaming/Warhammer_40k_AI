"""December allied substitutions through the normal Shadow Legion muster."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearBearerAssignment,
    WargearSelection,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


@pytest.mark.parametrize(("size", "points"), [(5, 85), (10, 165)])
def test_legionary_tome_and_distinct_special_exchanges(size: int, points: int) -> None:
    slug = "legionaries"
    catalog, geometry = prices.roster_catalog("monster-mash")
    roster = player_army_list_from_json_bytes(prices.roster_bytes("cavalcade-shadow-bloodthirster"))
    [warlord] = [u for u in roster.units if u.selection.unit_selection_id == "belakor"]
    sid = "csm-v1008:" + slug
    sheet = catalog.datasheet_by_id(sid)
    gid = sid + ":balefire-tome"
    stock = sid + ":boltgun"
    profiles = tuple(
        ModelProfileSelection(c.model_profile_id, c.max_models if size == 10 else c.min_models)
        for c in sheet.composition
    )
    unit = UnitMusterSelection(slug, sid, profiles)
    variant = replace(
        roster,
        army_list_id="allied-tome",
        provenance=replace(roster.provenance, source_format="test-variant-of-december-cavalcade"),
        units=(warlord, PlayerArmyListUnit(selection=unit, declared_points=points)),
        declared_total_points=warlord.declared_points + points,
        detachment_selection=replace(roster.detachment_selection, enhancement_ids=()),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    base = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=variant, army_id="cav", player_id="player-b"
    )

    def loadout(*choices: WargearSelection) -> ArmyMusterRequest:
        return replace(
            base,
            unit_selections=tuple(
                replace(u, wargear_selections=choices) if u.unit_selection_id == slug else u
                for u in base.unit_selections
            ),
        )

    def assemble(*choices: WargearSelection) -> ArmyDefinition:
        return muster_army(catalog=catalog, request=loadout(*choices), model_geometries=geometry)

    uid = "cav:" + slug
    original = assemble().unit_by_id(uid)
    assert len(original.own_models) == size
    mid = sid + ":legionary"
    [opt] = [o for o in sheet.wargear_options if gid in o.allowed_wargear_ids]
    assert opt.model_profile_id == mid
    body = [m for m in original.own_models if m.model_profile_id == mid]
    assert len(body) == size - 1
    assert all(stock in m.wargear_ids for m in body)
    assert all(gid not in m.wargear_ids for m in original.own_models)
    last = WargearBearerAssignment(gid, len(body), 1)
    choice = WargearSelection(opt.option_id, mid, (gid,), bearer_assignments=(last,))
    army = assemble(choice)
    assert army.roster_legality_report.is_legal
    assert ArmyDefinition.from_payload(army.to_payload()) == army
    for old, new in zip(original.own_models, army.unit_by_id(uid).own_models, strict=True):
        assert old.model_instance_id == new.model_instance_id
        assert sorted(new.wargear_ids) == sorted(
            gid if old == body[-1] and w == stock else w for w in old.wargear_ids
        )
    [gear] = [w for w in catalog.wargear if w.wargear_id == gid]
    [weapon] = gear.weapon_profiles
    assert weapon.source_ids == gear.source_ids == sheet.source_ids
    assert weapon.keywords == ("Psychic",)
    assert (
        weapon.range_profile.distance_inches,
        weapon.attack_profile.fixed_attacks,
        weapon.skill.final,
    ) == (18, 2, 3)
    assert (
        weapon.strength.final,
        weapon.armor_penetration.final,
        weapon.damage_profile.fixed_damage,
    ) == (5, -1, 1)
    for bad in (
        replace(
            choice,
            model_profile_id=sid + ":aspiring-champion",
            bearer_assignments=(WargearBearerAssignment(gid, 1, 1),),
        ),
        replace(choice, bearer_assignments=(WargearBearerAssignment(gid, 1, 1), last)),
    ):
        with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
            assemble(bad)

    group = sid + ":special"
    special = {
        o.option_id.removeprefix(mid + ":special:"): o
        for o in sheet.wargear_options
        if o.selection_limit is not None and o.selection_limit.selection_group_id == group
    }
    assert set(special) == {
        "pistol-and-chainsword",
        "flamer",
        "havoc-autocannon",
        "heavy-bolter",
        "lascannon",
        "meltagun",
        "missile-launcher",
        "plasma-gun",
        "reaper-chaincannon",
    }

    def pick(key: str, *ordinals: int) -> WargearSelection:
        option = special[key]
        return WargearSelection(
            option.option_id,
            mid,
            option.allowed_wargear_ids,
            bearer_assignments=tuple(
                WargearBearerAssignment(w, i, 1)
                for i in ordinals
                for w in option.allowed_wargear_ids
            ),
        )

    pair = pick("pistol-and-chainsword", 1)
    assert set(pair.wargear_ids) == {sid + ":plasma-pistol", sid + ":astartes-chainsword"}
    second = pick("heavy-bolter", 2)
    legal = (choice, pair, second) if size == 10 else (choice, pair)
    combined = assemble(*legal)
    assert (
        validate_roster_legality(
            catalog=catalog, request=loadout(*legal), model_geometries=geometry
        )
        == combined.roster_legality_report
    )
    assert ArmyDefinition.from_payload(combined.to_payload()) == combined
    actual = {m.model_instance_id: m.wargear_ids for m in combined.unit_by_id(uid).own_models}
    for model in original.own_models:
        expected = list(model.wargear_ids)
        for item in legal:
            for mark in item.bearer_assignments:
                if body[mark.model_ordinal - 1].model_instance_id == model.model_instance_id:
                    if stock in expected:
                        expected.remove(stock)
                    expected.append(mark.wargear_id)
        assert sorted(expected) == sorted(actual[model.model_instance_id])
    conflict = pick("pistol-and-chainsword", len(body))
    report = validate_roster_legality(
        catalog=catalog, request=loadout(choice, conflict), model_geometries=geometry
    )
    assert [(v.violation_code, v.unit_selection_id) for v in report.violations] == [
        ("unit_selection_invalid", slug)
    ]
    with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
        assemble(choice, conflict)
    for key in special:
        auto = pick(key)
        approved = assemble(auto)
        assert approved.roster_legality_report.is_legal
        assert (
            sum(
                set(auto.wargear_ids) <= set(m.wargear_ids)
                for m in approved.unit_by_id(uid).own_models
                if m.model_profile_id == mid
            )
            == 1
        )
        for duplicate in (replace(auto, selection_count=2), pick(key, 1, 2)):
            with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                assemble(duplicate)
    split = replace(
        pair,
        bearer_assignments=(
            pair.bearer_assignments[0],
            replace(pair.bearer_assignments[1], model_ordinal=2),
        ),
    )
    for invalid in (
        split,
        *(WargearSelection(pair.option_id, mid, (w,)) for w in pair.wargear_ids),
    ):
        with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
            assemble(invalid)
    excess = (pair, second, pick("flamer", 3)) if size == 10 else (pair, second)
    with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
        assemble(*excess)


def test_absolute_choice_limit_round_trip() -> None:
    from warhammer40k_core.core.wargear_selection_limits import (
        DatasheetWargearSelectionLimit,
        WargearSelectionLimitError,
    )

    original = DatasheetWargearSelectionLimit("example", 5, 1, 1)
    assert "max_option_selections" not in original.to_payload()
    fixed = replace(original, max_option_selections=1)
    assert DatasheetWargearSelectionLimit.from_payload(fixed.to_payload()) == fixed
    with pytest.raises(WargearSelectionLimitError, match="max_option_selections"):
        replace(original, max_option_selections=0)
    payload = fixed.to_payload()
    payload["max_option_selections"] = -1
    with pytest.raises(WargearSelectionLimitError, match="max_option_selections"):
        DatasheetWargearSelectionLimit.from_payload(payload)


def test_legionary_special_profiles_have_distinct_physical_owners() -> None:
    from warhammer40k_core.engine.weapon_abilities import (
        blast_attack_bonus_for_profile,
        melta_damage_bonus,
        rapid_fire_attack_bonus,
        sustained_hits_generated_hits,
    )

    catalog, _ = prices.roster_catalog("monster-mash")
    sid = "csm-v1008:legionaries"
    sheet = catalog.datasheet_by_id(sid)
    gear = {
        w.wargear_id.removeprefix(sid + ":"): w
        for w in catalog.wargear
        if w.wargear_id.startswith(sid + ":")
    }
    [flamer] = gear["flamer"].weapon_profiles
    assert set(flamer.keywords) == {"Torrent", "Ignores Cover"}
    [autocannon] = gear["havoc-autocannon"].weapon_profiles
    assert not autocannon.keywords
    assert autocannon.damage_profile.fixed_damage == 3
    [sword] = gear["astartes-chainsword"].weapon_profiles
    assert sword.attack_profile.fixed_attacks == 4
    [heavy] = gear["heavy-bolter"].weapon_profiles
    assert sustained_hits_generated_hits(heavy, critical_hit=True) == 2
    [melta] = gear["meltagun"].weapon_profiles
    assert melta_damage_bonus(melta, target_within_half_range=True) == 2
    frag, krak = gear["missile-launcher"].weapon_profiles
    assert [blast_attack_bonus_for_profile(w, target_model_count=10) for w in (frag, krak)] == [
        2,
        0,
    ]
    standard, over = gear["plasma-gun"].weapon_profiles
    assert ["Hazardous" in w.keywords for w in (standard, over)] == [False, True]
    assert all(
        rapid_fire_attack_bonus(w, target_within_half_range=True) == 1 for w in (standard, over)
    )
    [laser] = gear["lascannon"].weapon_profiles
    [reaper] = gear["reaper-chaincannon"].weapon_profiles
    for profile in (frag, krak, laser, heavy, reaper):
        assert "Heavy" in profile.keywords
        assert any(a.ability_kind.value == "heavy" for a in profile.abilities)
    for profile in (
        frag,
        krak,
        laser,
        heavy,
        reaper,
        standard,
        over,
        flamer,
        autocannon,
        sword,
        melta,
    ):
        assert profile.source_ids == sheet.source_ids
