"""December allied substitutions through the normal Shadow Legion muster."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import ArmyDefinition, ArmyMusteringError, muster_army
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
from warhammer40k_core.engine.weapon_abilities import (
    anti_keyword_critical_threshold,
    devastating_wounds_resolution,
    rapid_fire_attack_bonus,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


@pytest.mark.parametrize(
    ("slug", "size", "points", "skill"),
    [
        ("chaos-lord-in-terminator-armour", 1, 90, 3),
        ("sorcerer-in-terminator-armour", 1, 85, 4),
        ("chosen", 5, 130, 4),
        ("chosen", 10, 260, 4),
    ],
)
def test_thrall_combi_replacement(slug: str, size: int, points: int, skill: int) -> None:
    catalog, geometry = prices.roster_catalog("monster-mash")
    roster = player_army_list_from_json_bytes(prices.roster_bytes("cavalcade-shadow-bloodthirster"))
    [warlord] = [u for u in roster.units if u.selection.unit_selection_id == "belakor"]
    sid = "csm-v1008:" + slug
    sheet = catalog.datasheet_by_id(sid)
    gid = sid + ":combi-weapon"
    stock = sid + (":boltgun" if slug == "chosen" else ":combi-bolter")
    profiles = tuple(
        ModelProfileSelection(c.model_profile_id, c.max_models if size == 10 else c.min_models)
        for c in sheet.composition
    )
    unit = UnitMusterSelection(slug, sid, profiles)
    variant = replace(
        roster,
        army_list_id="allied-combi",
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

    def assemble(*choices: WargearSelection) -> ArmyDefinition:
        request = replace(
            base,
            unit_selections=tuple(
                replace(u, wargear_selections=choices) if u.unit_selection_id == slug else u
                for u in base.unit_selections
            ),
        )
        return muster_army(catalog=catalog, request=request, model_geometries=geometry)

    uid = "cav:" + slug
    original = assemble().unit_by_id(uid)
    assert len(original.own_models) == size
    assert all(stock in m.wargear_ids and gid not in m.wargear_ids for m in original.own_models)
    options = {o.model_profile_id: o for o in sheet.wargear_options if gid in o.allowed_wargear_ids}
    assert set(options) == {p.model_profile_id for p in profiles}

    def pick(profile: str, n: int, first: int = 1) -> WargearSelection:
        return WargearSelection(
            options[profile].option_id,
            profile,
            (gid,),
            bearer_assignments=tuple(
                WargearBearerAssignment(gid, i, 1) for i in range(first, first + n)
            ),
        )

    choices: tuple[WargearSelection, ...]
    if slug == "chosen":
        regular = sid + ":chosen"
        champion = sid + ":chosen-champion"
        cap = size // 5 * 2
        choices = (pick(champion, 1), pick(regular, cap - 1, first=2))
        regular_only = assemble(pick(regular, cap)).unit_by_id(uid)
        assert [m.model_profile_id for m in regular_only.own_models if gid in m.wargear_ids] == [
            regular
        ] * cap
        with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
            assemble(pick(champion, 1), pick(regular, cap))
    else:
        cap = 1
        choices = (pick(profiles[0].model_profile_id, 1),)
    army = assemble(*choices)
    assert army.roster_legality_report.is_legal
    assert ArmyDefinition.from_payload(army.to_payload()) == army
    models = army.unit_by_id(uid).own_models
    assert sum(gid in m.wargear_ids for m in models) == cap
    assert {m.model_profile_id for m in models if gid in m.wargear_ids} == set(options)
    selected_ids = set[str]()
    for choice in choices:
        bodies = [m for m in original.own_models if m.model_profile_id == choice.model_profile_id]
        selected_ids.update(
            bodies[a.model_ordinal - 1].model_instance_id for a in choice.bearer_assignments
        )
    assert {m.model_instance_id for m in models if gid in m.wargear_ids} == selected_ids
    for old, new in zip(original.own_models, models, strict=True):
        assert old.model_instance_id == new.model_instance_id
        assert sorted(new.wargear_ids) == sorted(
            gid if w == stock and old.model_instance_id in selected_ids else w
            for w in old.wargear_ids
        )
    [gear] = [w for w in catalog.wargear if w.wargear_id == gid]
    [weapon] = gear.weapon_profiles
    assert gear.source_ids == weapon.source_ids == sheet.source_ids
    assert weapon.profile_id == gid + ":standard"
    assert weapon.skill.final == skill
    assert weapon.range_profile.distance_inches == 24
    assert weapon.attack_profile.fixed_attacks == 1
    assert (
        weapon.strength.final,
        weapon.armor_penetration.final,
        weapon.damage_profile.fixed_damage,
    ) == (5, -1, 1)
    assert anti_keyword_critical_threshold(profile=weapon, target_keywords=("INFANTRY",)) == 4
    assert anti_keyword_critical_threshold(profile=weapon, target_keywords=("VEHICLE",)) is None
    resolution = devastating_wounds_resolution(weapon)
    assert resolution is not None
    assert resolution.value == "mortal_wounds"
    assert [rapid_fire_attack_bonus(weapon, target_within_half_range=v) for v in (True, False)] == [
        1,
        0,
    ]
    for o in sheet.wargear_options:
        if stock in o.default_wargear_ids:
            with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                assemble(WargearSelection(o.option_id, o.model_profile_id, (gid,)))
    for o in options.values():
        with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
            assemble(
                WargearSelection(
                    o.option_id,
                    o.model_profile_id,
                    ("csm-v1008:chaos-terminator-squad:combi-weapon",),
                )
            )

    if slug in {"chosen", "chaos-lord-in-terminator-armour"}:
        paired = sid + ":paired-accursed-weapons"
        melee = sid + (":accursed-weapon" if slug == "chosen" else ":exalted-weapon")
        swaps = {
            o.model_profile_id: o for o in sheet.wargear_options if paired in o.allowed_wargear_ids
        }
        assert set(swaps) == set(options)
        [paired_gear] = [w for w in catalog.wargear if w.wargear_id == paired]
        [profile] = paired_gear.weapon_profiles
        assert profile.source_ids == paired_gear.source_ids == sheet.source_ids
        assert profile.keywords == ("Twin-linked",)
        assert profile.profile_id == paired + ":standard"
        assert profile.range_profile.to_payload() == {"distance_inches": None, "kind": "melee"}
        assert (profile.attack_profile.fixed_attacks, profile.skill.final) == (
            (5, 3) if slug == "chosen" else (7, 2)
        )
        assert (
            profile.strength.final,
            profile.armor_penetration.final,
            profile.damage_profile.fixed_damage,
        ) == (5, -2, 1)

        def paired_pick(mid: str, count: int) -> WargearSelection:
            return WargearSelection(
                swaps[mid].option_id,
                mid,
                (paired,),
                bearer_assignments=tuple(
                    WargearBearerAssignment(paired, i, 1) for i in range(1, count + 1)
                ),
            )

        for mid in swaps:
            selected = paired_pick(mid, 1)
            for selection in (selected, replace(selected, bearer_assignments=())):
                equipped = assemble(selection)
                assert ArmyDefinition.from_payload(equipped.to_payload()) == equipped
                first = next(m for m in original.own_models if m.model_profile_id == mid)
                for prior, after in zip(
                    original.own_models, equipped.unit_by_id(uid).own_models, strict=True
                ):
                    assert prior.model_instance_id == after.model_instance_id
                    expected = set(prior.wargear_ids)
                    if prior.model_instance_id == first.model_instance_id:
                        expected.remove(stock)
                        expected.remove(melee)
                        expected.add(paired)
                    assert sorted(after.wargear_ids) == sorted(expected)
            conflict = pick(mid, 1)
            for order in ((selected, conflict), (conflict, selected)):
                with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                    assemble(*order)
        if slug == "chosen":
            allowance = size // 5
            ordinary = sid + ":chosen"
            leader = sid + ":chosen-champion"
            for combo in (
                (paired_pick(ordinary, allowance),),
                (paired_pick(leader, 1),) + ((paired_pick(ordinary, 1),) if allowance == 2 else ()),
            ):
                valid = assemble(*combo, pick(ordinary, cap, first=allowance + 1))
                group = valid.unit_by_id(uid).own_models
                assert sum(paired in m.wargear_ids for m in group) == allowance
                assert sum(gid in m.wargear_ids for m in group) == cap
                assert not any(paired in m.wargear_ids and gid in m.wargear_ids for m in group)
            with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                assemble(paired_pick(leader, 1), paired_pick(ordinary, allowance))

        fist = sid + ":power-fist"
        chain = sid + ":chainfist"
        expected_fists = (fist,) if slug == "chosen" else (fist, chain)
        for weapon_id in expected_fists:
            [item] = [w for w in catalog.wargear if w.wargear_id == weapon_id]
            [fp] = item.weapon_profiles
            assert fp.source_ids == item.source_ids == sheet.source_ids
            assert fp.profile_id == weapon_id + ":standard"
            assert fp.range_profile.to_payload()["kind"] == "melee"
            assert fp.attack_profile.fixed_attacks == (4 if slug == "chosen" else 5)
            assert fp.skill.final == (2 if slug != "chosen" and weapon_id == fist else 3)
            assert (
                fp.strength.final,
                fp.armor_penetration.final,
                fp.damage_profile.fixed_damage,
            ) == (8, -2, 2)
            assert anti_keyword_critical_threshold(profile=fp, target_keywords=("VEHICLE",)) == (
                3 if weapon_id == chain else None
            )
            assert anti_keyword_critical_threshold(profile=fp, target_keywords=("MONSTER",)) is None

        def fist_pick(mid: str, weapon_id: str, n: int = 1) -> WargearSelection:
            [swap] = [
                o
                for o in sheet.wargear_options
                if o.model_profile_id == mid and weapon_id in o.allowed_wargear_ids
            ]
            return WargearSelection(
                swap.option_id,
                mid,
                (weapon_id,),
                bearer_assignments=tuple(
                    WargearBearerAssignment(weapon_id, i, 1) for i in range(1, n + 1)
                ),
            )

        for mid in swaps:
            for weapon_id in expected_fists:
                arm = fist_pick(mid, weapon_id)
                for choice in (arm, replace(arm, bearer_assignments=())):
                    armed = assemble(choice)
                    assert ArmyDefinition.from_payload(armed.to_payload()) == armed
                    [model] = [
                        m for m in armed.unit_by_id(uid).own_models if weapon_id in m.wargear_ids
                    ]
                    assert model.model_profile_id == mid
                    assert stock in model.wargear_ids
                    assert melee not in model.wargear_ids
                collisions = [paired_pick(mid, 1)]
                if slug == "chosen":
                    collisions.append(pick(mid, 1))
                else:
                    collisions.append(fist_pick(mid, chain if weapon_id == fist else fist))
                    [model] = assemble(arm, pick(mid, 1)).unit_by_id(uid).own_models
                    assert set(model.wargear_ids) == {weapon_id, gid}
                for other_choice in collisions:
                    for order in ((arm, other_choice), (other_choice, arm)):
                        with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                            assemble(*order)
        if slug == "chosen":
            allowance = size // 5
            regular_id = sid + ":chosen"
            champ_id = sid + ":chosen-champion"
            mixed = (fist_pick(champ_id, fist),) + (
                (fist_pick(regular_id, fist),) if allowance == 2 else ()
            )
            for arms in ((fist_pick(regular_id, fist, allowance),), mixed):
                for picks in (
                    arms,
                    tuple(
                        replace(
                            a, selection_count=a.resolved_selection_count, bearer_assignments=()
                        )
                        for a in arms
                    ),
                ):
                    group = (
                        assemble(*picks, pick(regular_id, cap, first=allowance + 1))
                        .unit_by_id(uid)
                        .own_models
                    )
                    assert sum(fist in m.wargear_ids for m in group) == allowance
                    assert sum(gid in m.wargear_ids for m in group) == cap
                    assert all(stock in m.wargear_ids for m in group if fist in m.wargear_ids)
            with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                assemble(fist_pick(champ_id, fist), fist_pick(regular_id, fist, allowance))
            automatic = replace(pick(regular_id, cap), selection_count=cap, bearer_assignments=())
            others = (
                assemble(fist_pick(regular_id, fist, allowance), automatic)
                .unit_by_id(uid)
                .own_models
            )
            assert sum(gid in m.wargear_ids for m in others) == cap
            assert (
                sum(fist in m.wargear_ids and stock in m.wargear_ids for m in others) == allowance
            )
            full = (
                assemble(
                    fist_pick(regular_id, fist, allowance), paired_pick(champ_id, 1), automatic
                )
                .unit_by_id(uid)
                .own_models
            )
            assert sum(paired in m.wargear_ids for m in full) == 1
            assert sum(gid in m.wargear_ids for m in full) == cap
            assert sum(fist in m.wargear_ids and stock in m.wargear_ids for m in full) == allowance
