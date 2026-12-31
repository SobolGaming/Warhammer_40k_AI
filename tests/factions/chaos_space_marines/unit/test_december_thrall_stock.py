"""Physical stock and bearer restrictions for attached December Shadow Legion allies."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
)
from warhammer40k_core.engine.army_points import ArmyPointsError, calculate_mfm_army_points
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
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

_NAME = "cavalcade-shadow-bloodthirster"
_LOADOUTS = {
    "chosen": (
        ("chosen-champion", "power-fist", 1),
        ("chosen", "paired-accursed-weapons", 2),
        ("chosen", "combi-weapon", 4),
    ),
    "legionaries": (("legionary", "balefire-tome", 1), ("legionary", "meltagun", 4)),
    "chaos-lord-in-terminator-armour": (
        ("chaos-lord-in-terminator-armour", "paired-accursed-weapons", 1),
    ),
    "sorcerer-in-terminator-armour": (("sorcerer-in-terminator-armour", "combi-weapon", 1),),
}


def _stock(key: str) -> PlayerArmyListUnit:
    catalog, _ = prices.roster_catalog(_NAME)
    sid = "csm-v1008:" + key
    sheet = catalog.datasheet_by_id(sid)
    profiles = tuple(
        ModelProfileSelection(x.model_profile_id, x.min_models) for x in sheet.composition
    )
    ledger = prices.roster_prices("chaos-space-marines").faction_by_id("chaos-space-marines")
    row = ledger.unit_by_id(key).cost_brackets[0].rows[0]
    assert row.model_count == sum(p.model_count for p in profiles)
    choices: list[WargearSelection] = []
    for role, gear, index in _LOADOUTS.get(key, ()):
        profile = sid + ":" + role
        gid = sid + ":" + gear
        (option,) = (
            w
            for w in sheet.wargear_options
            if w.model_profile_id == profile and gid in w.allowed_wargear_ids
        )
        choices.append(
            WargearSelection(
                option.option_id,
                profile,
                (gid,),
                bearer_assignments=(WargearBearerAssignment(gid, index, 1),),
            )
        )
    return PlayerArmyListUnit(UnitMusterSelection(key, sid, profiles, tuple(choices)), row.points)


def _request(leader: str, body: str, *, include_havocs: bool = True) -> ArmyMusterRequest:
    catalog, _ = prices.roster_catalog(_NAME)
    base = player_army_list_from_json_bytes(prices.roster_bytes(_NAME))
    (warlord,) = (u for u in base.units if u.selection.unit_selection_id == "belakor")
    units = (warlord, _stock(leader), _stock(body))
    extras = (_stock("havocs"),) if include_havocs else ()
    roster = replace(
        base,
        units=(*units, *extras),
        declared_total_points=sum(u.declared_points for u in (*units, *extras)),
        detachment_selection=replace(base.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        attachment_declarations=(AttachmentDeclaration(leader, body),),
    )
    return army_muster_request_from_player_army_list(
        army_list=roster, catalog=catalog, army_id="army-a", player_id="player-a"
    )


@pytest.mark.parametrize(
    ("leader", "body", "leader_role", "leader_item", "guard_role", "guard_item"),
    [
        (
            "dark-apostle",
            "legionaries",
            "dark-apostle",
            "accursed-crozius",
            "legionary",
            "meltagun",
        ),
        ("chaos-lord", "chosen", "chaos-lord", "power-fist", "chosen-champion", "power-fist"),
        (
            "master-of-possession",
            "possessed",
            "master-of-possession",
            "staff-of-possession",
            "possessed-champion",
            "chaos-icon",
        ),
        (
            "dark-commune",
            "accursed-cultists",
            "iconarch",
            "chaos-icon",
            "torment",
            "hideous-mutations",
        ),
        (
            "cultist-firebrand",
            "cultist-mob",
            "cultist-firebrand",
            "balefire-pike",
            "cultist-champion",
            "autopistol",
        ),
        (
            "traitor-enforcer",
            "traitor-guardsmen-squad",
            "traitor-ogryn",
            "ogryn-weapons",
            "traitor-sergeant",
            "corrupted-pistol",
        ),
        (
            "chaos-lord-with-jump-pack",
            "raptors",
            "chaos-lord-with-jump-pack",
            "plasma-pistol",
            "raptor-champion",
            "plasma-pistol",
        ),
        (
            "chaos-lord-in-terminator-armour",
            "chaos-terminator-squad",
            "chaos-lord-in-terminator-armour",
            "paired-accursed-weapons",
            "chaos-terminator-chainfist",
            "chainfist",
        ),
        (
            "sorcerer-in-terminator-armour",
            "chaos-terminator-squad",
            "sorcerer-in-terminator-armour",
            "combi-weapon",
            "terminator-champion",
            "combi-weapon",
        ),
    ],
)
def test_thrall_stock_roles(
    leader: str, body: str, leader_role: str, leader_item: str, guard_role: str, guard_item: str
) -> None:
    catalog, geometry = prices.roster_catalog(_NAME)
    request = _request(leader, body)
    assert calculate_mfm_army_points(catalog=catalog, request=request).matches_roster_points(
        request
    )
    army = muster_army(catalog=catalog, request=request, model_geometries=geometry)
    assert army.roster_legality_report.is_legal
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    (form,) = restored.attached_units
    assert form.leader_unit_instance_ids == ("army-a:" + leader,)
    assert form.bodyguard_unit_instance_id == "army-a:" + body
    for key, role, item in (
        (leader, leader_role, leader_item),
        (body, guard_role, guard_item),
        ("havocs", "havoc-champion", "plasma-gun"),
    ):
        unit = restored.source_unit_by_id("army-a:" + key)
        sid = unit.datasheet_id + ":"
        bearers = [m.model_profile_id for m in unit.own_models if sid + item in m.wargear_ids]
        if key == "cultist-mob":
            # The Champion shares the standard pistol with all nine Cultists.
            assert bearers.count(sid + role) == 1
            assert bearers.count(sid + "chaos-cultist") == 9
        else:
            assert set(bearers) == {sid + role}
        for profile, gear, index in _LOADOUTS.get(key, ()):
            carriers = [m for m in unit.own_models if m.model_profile_id == sid + profile]
            assert [i for i, m in enumerate(carriers, 1) if sid + gear in m.wargear_ids] == [index]
            if gear == "power-fist":
                assert sid + "boltgun" in carriers[index - 1].wargear_ids
            elif key in ("chosen", "legionaries"):
                assert sid + "boltgun" not in carriers[index - 1].wargear_ids

    # A legal standalone Havoc squad cannot be substituted as the recipient.
    wrong = replace(request, attachment_declarations=(AttachmentDeclaration(leader, "havocs"),))
    with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
        muster_army(catalog=catalog, request=wrong, model_geometries=geometry)

    for selection in request.unit_selections[1:3]:
        # A Leader or squad-mate cannot supply the missing bearer for this profile.
        for choice in selection.wargear_selections:
            count = next(
                p.model_count
                for p in selection.model_profile_selections
                if p.model_profile_id == choice.model_profile_id
            )
            (bearer,) = choice.bearer_assignments
            stale = replace(choice, bearer_assignments=(replace(bearer, model_ordinal=count + 1),))
            bad = replace(
                selection,
                wargear_selections=tuple(
                    stale if w == choice else w for w in selection.wargear_selections
                ),
            )
            with pytest.raises(ArmyPointsError, match="invalid wargear selections"):
                calculate_mfm_army_points(catalog=catalog, request=_substitute(request, bad))

    # Preserve the quoted headcount while dropping a required specialist profile.
    for selection in request.unit_selections[1:]:
        if selection.unit_selection_id == "havocs" and leader != "dark-apostle":
            continue
        profiles = selection.model_profile_selections
        if len(profiles) < 2:
            continue
        first, second, *rest = profiles
        inflated = replace(first, model_count=first.model_count + second.model_count)
        bad = replace(selection, model_profile_selections=(inflated, *rest))
        with pytest.raises(ArmyPointsError, match="invalid model profile selections"):
            calculate_mfm_army_points(catalog=catalog, request=_substitute(request, bad))


def _substitute(request: ArmyMusterRequest, bad: UnitMusterSelection) -> ArmyMusterRequest:
    return replace(
        request,
        unit_selections=tuple(
            bad if u.unit_selection_id == bad.unit_selection_id else u
            for u in request.unit_selections
        ),
    )
