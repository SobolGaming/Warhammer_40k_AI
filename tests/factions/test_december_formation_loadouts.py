"""Physical loadouts in December Anvanth and Court formations."""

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
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_A = "anvanth-11th"
_E = "court-of-slaughter"
_VOID = "corsair-voidscarred"


def _request(
    name: str, leader: str, target: str, gear: tuple[str, ...], regulars: int = 6
) -> ArmyMusterRequest:
    catalog, _ = prices.roster_catalog(name)
    base = player_army_list_from_json_bytes(prices.roster_bytes(name))
    units = {u.selection.unit_selection_id: u for u in base.units}
    if target == _VOID:
        sheet = catalog.datasheet_by_id("000002532")
        profiles = tuple(
            ModelProfileSelection(
                c.model_profile_id,
                regulars if c.model_profile_id.endswith(":corsair-voidscarred") else 1,
            )
            for c in sheet.composition
        )
        units[target] = PlayerArmyListUnit(
            UnitMusterSelection(target, sheet.datasheet_id, profiles), 125
        )
    unit = units[leader]
    selection = unit.selection
    source = catalog.datasheet_by_id(selection.datasheet_id)
    choices: list[WargearSelection] = []
    for item in gear:
        gid = source.datasheet_id + ":" + item
        (option,) = (o for o in source.wargear_options if gid in o.allowed_wargear_ids)
        choices.append(WargearSelection(option.option_id, option.model_profile_id, (gid,)))
    row = (
        prices.roster_prices(base.faction_id)
        .faction_by_id(base.faction_id)
        .unit_by_id("lucius-the-eternal" if leader == "lucius" else leader)
    )
    unit = PlayerArmyListUnit(
        replace(selection, wargear_selections=tuple(choices)), row.cost_brackets[0].rows[0].points
    )
    warlord = base.warlord_selection
    assert warlord is not None
    roster = replace(
        base,
        units=(unit, units[target]),
        declared_total_points=unit.declared_points + units[target].declared_points,
        detachment_selection=replace(base.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        warlord_selection=replace(
            warlord,
            unit_selection_id=leader,
            model_profile_id=selection.model_profile_selections[0].model_profile_id,
        ),
        attachment_declarations=(AttachmentDeclaration(leader, target),),
    )
    return army_muster_request_from_player_army_list(
        army_list=roster, catalog=catalog, army_id="army-a", player_id="player-a"
    )


@pytest.mark.parametrize(
    ("name", "leader", "target", "gear", "other", "retained"),
    [
        (
            _A,
            "autarch-wayleaper",
            "warp-spiders-1",
            ("death-spinner", "banshee-blade"),
            "dragon-fusion-gun",
            (),
        ),
        (
            _A,
            "autarch-wayleaper",
            "swooping-hawks",
            ("reaper-launcher", "scorpion-chainsword"),
            "dragon-fusion-pistol",
            (),
        ),
        (
            _E,
            "lord-exultant",
            "tormentors",
            ("power-fist", "screamer-pistol"),
            "rapture-lash",
            ("bolt-pistol", "close-combat-weapon"),
        ),
        (
            _E,
            "lord-exultant",
            "infractors",
            ("rapture-lash", "master-crafted-power-sword"),
            "power-fist",
            ("bolt-pistol", "close-combat-weapon"),
        ),
        (_E, "lucius", "flawless-blades-3", (), None, ("blade-of-the-laer", "lash-of-torment")),
    ],
)
def test_leader_replacements_stay_on_one_model(
    name: str,
    leader: str,
    target: str,
    gear: tuple[str, ...],
    other: str | None,
    retained: tuple[str, ...],
) -> None:
    catalog, geometry = prices.roster_catalog(name)
    request = _request(name, leader, target, gear)
    assert calculate_mfm_army_points(catalog=catalog, request=request).matches_roster_points(
        request
    )
    army = muster_army(catalog=catalog, request=request, model_geometries=geometry)
    assert army.roster_legality_report.is_legal
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    (form,) = restored.attached_units
    assert form.bodyguard_unit_instance_id == "army-a:" + target
    assert form.leader_unit_instance_ids == ("army-a:" + leader,)
    (character,) = restored.source_unit_by_id("army-a:" + leader).own_models
    assert set(character.wargear_ids) == {
        character.datasheet_id + ":" + x for x in (*gear, *retained)
    }
    squad = restored.source_unit_by_id(form.bodyguard_unit_instance_id)
    assert all(set(m.wargear_ids).isdisjoint(character.wargear_ids) for m in squad.own_models)
    selected, body = request.unit_selections
    if other is not None:
        # A second swap of the same original weapon is not available.
        alternate = _request(name, leader, target, (other,)).unit_selections[0].wargear_selections
        invalid = replace(selected, wargear_selections=(*selected.wargear_selections, *alternate))
    else:
        # The named Epic Hero cannot be duplicated inside one selection.
        (profile,) = selected.model_profile_selections
        invalid = replace(selected, model_profile_selections=(replace(profile, model_count=2),))
    with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
        muster_army(
            catalog=catalog,
            request=replace(request, unit_selections=(invalid, body)),
            model_geometries=geometry,
        )


def test_voidscarred_optional_specialists_share_the_ten_model_limit() -> None:
    catalog, geometry = prices.roster_catalog(_A)
    request = _request(_A, "kharseth", _VOID, ())
    assert calculate_mfm_army_points(catalog=catalog, request=request).matches_roster_points(
        request
    )
    army = muster_army(catalog=catalog, request=request, model_geometries=geometry)
    assert army.roster_legality_report.is_legal
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    (form,) = restored.attached_units
    assert form.leader_unit_instance_ids == ("army-a:kharseth",)
    models = restored.source_unit_by_id(form.bodyguard_unit_instance_id).own_models
    assert len(models) == 10
    for role, item in (
        ("shade-runner", "paired-hekatarii-blades"),
        ("soul-weaver", "channeller-stones"),
        ("way-seeker", "witch-staff"),
    ):
        assert [m.model_profile_id for m in models if "000002532:" + item in m.wargear_ids] == [
            "000002532:" + role
        ]
    leader, body = request.unit_selections
    regular, *specialists = body.model_profile_selections
    assert regular.model_profile_id == "000002532:corsair-voidscarred"
    # Seven regulars are individually permitted, but the three specialists leave space for six.
    overflow = replace(
        body, model_profile_selections=(replace(regular, model_count=7), *specialists)
    )
    with pytest.raises(ArmyPointsError, match="invalid model profile selections"):
        calculate_mfm_army_points(
            catalog=catalog, request=replace(request, unit_selections=(leader, overflow))
        )
