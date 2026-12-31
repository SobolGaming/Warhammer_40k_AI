"""Joined Leaders do not enlarge the stock or equipment allowance of their Bodyguard."""

from dataclasses import replace

import pytest
from tests.factions.world_eaters.december_master import WAR, roster

from warhammer40k_core.engine.army_mustering import ArmyDefinition, ArmyMusteringError, muster_army
from warhammer40k_core.engine.army_points import ArmyPointsError, calculate_mfm_army_points
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_BERZ = "khorne-berzerkers-1"
_REGULAR = "eightbound-1"
_EXALTED = "exalted-eightbound-1"


def _squad(stock: PlayerArmyListUnit, size: int, slots: int) -> PlayerArmyListUnit:
    s = stock.selection
    profiles = tuple(
        replace(x, model_count=size - 1) if x.model_count != 1 else x
        for x in s.model_profile_selections
    )
    picks: list[WargearSelection] = []
    for w in s.wargear_selections:
        if w.bearer_assignments:
            count = 1 if w.wargear_ids == ("000002627:icon-of-khorne",) else slots
            w = replace(
                w,
                bearer_assignments=tuple(
                    replace(
                        w.bearer_assignments[0], model_ordinal=size - 1 if count == 1 else j + 1
                    )
                    for j in range(count)
                ),
            )
        picks.append(w)
    return replace(
        stock,
        selection=replace(s, model_profile_selections=profiles, wargear_selections=tuple(picks)),
        declared_points=340 if size > 10 else 2 * stock.declared_points,
    )


@pytest.mark.parametrize(
    ("leader", "allowed", "size"),
    [
        ("master", (_BERZ,), 14),
        ("kharn-the-betrayer", (_BERZ,), 15),
        ("lord-invocatus", (_BERZ, _REGULAR, _EXALTED), 14),
        ("lord", (_BERZ, _REGULAR, _EXALTED), 15),
        ("slaughterbound", (_REGULAR, _EXALTED), 14),
    ],
)
def test_bodyguard_limits_before_joining(leader: str, allowed: tuple[str, ...], size: int) -> None:
    name = "berzerkers"
    catalog, geometry = prices.roster_catalog(name, detachment_id=WAR)
    base = roster(name)
    units = {
        u.selection.unit_selection_id: u
        for u in player_army_list_from_json_bytes(prices.roster_bytes(name)).units
    }
    units["master"] = base.units[0]
    units["lord"] = PlayerArmyListUnit(
        UnitMusterSelection(
            "lord", "000002625", (ModelProfileSelection("000002625:lord-on-juggernaut", 1),)
        ),
        105,
    )
    lead = units[leader]
    warlord = base.warlord_selection
    assert warlord is not None
    for target in (_BERZ, _REGULAR, _EXALTED):
        n = size if target == _BERZ else 6
        stock = units[target]
        body = _squad(stock, n, n // 5)
        army_list = replace(
            base,
            units=(lead, body),
            declared_total_points=lead.declared_points + body.declared_points,
            warlord_selection=replace(
                warlord,
                unit_selection_id=leader,
                model_profile_id=lead.selection.model_profile_selections[0].model_profile_id,
            ),
            attachment_declarations=(AttachmentDeclaration(leader, target),),
        )
        request = army_muster_request_from_player_army_list(
            army_list=army_list, catalog=catalog, army_id="side", player_id="owner"
        )
        assert calculate_mfm_army_points(catalog=catalog, request=request).matches_roster_points(
            request
        )
        if target not in allowed:
            with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
                muster_army(catalog=catalog, request=request, model_geometries=geometry)
            continue
        army = muster_army(catalog=catalog, request=request, model_geometries=geometry)
        assert army.roster_legality_report.is_legal
        restored = ArmyDefinition.from_payload(army.to_payload())
        assert restored == army
        (joined,) = restored.attached_units
        assert joined.leader_unit_instance_ids == ("side:" + leader,)
        assert joined.bodyguard_unit_instance_id == "side:" + target
        models = restored.source_unit_by_id(joined.bodyguard_unit_instance_id).own_models
        assert len(models) == n
        if target == _BERZ:
            _check_gear(restored, target, n)
            # Vary one option at a time. The attached Leader cannot supply another bearer.
            gear = body.selection.wargear_selections
            excess = _squad(stock, n, n // 5 + 1).selection.wargear_selections
            invalid: list[UnitMusterSelection] = []
            for i, option in enumerate(gear):
                if not option.bearer_assignments:
                    continue
                wrong = excess[i]
                if option.wargear_ids == ("000002627:icon-of-khorne",):
                    wrong = replace(
                        option,
                        bearer_assignments=(
                            replace(option.bearer_assignments[0], model_ordinal=n),
                        ),
                    )
                invalid.append(
                    replace(body.selection, wargear_selections=(*gear[:i], wrong, *gear[i + 1 :]))
                )
            assert len(invalid) == 3
            reason = "invalid wargear selections"
        else:
            assert all(
                m.wargear_ids == (body.selection.datasheet_id + ":chainblades",) for m in models
            )
            invalid = [_squad(stock, 7, 0).selection]
            reason = "invalid model profile selections"
        for faulty in invalid:
            with pytest.raises(ArmyPointsError, match=reason):
                calculate_mfm_army_points(
                    catalog=catalog,
                    request=replace(request, unit_selections=(lead.selection, faulty)),
                )


def _check_gear(army: ArmyDefinition, target: str, size: int) -> None:
    models = army.source_unit_by_id("side:" + target).own_models
    regular = [m for m in models if m.model_profile_id == "000002627:khorne-berzerkers"]
    assert len(regular) == size - 1
    for i, m in enumerate(regular, 1):
        gear = (
            {"plasma-pistol", "khornate-eviscerator"}
            if i <= size // 5
            else {"bolt-pistol", "chainblade"}
        )
        if i == size - 1:
            gear.add("icon-of-khorne")
        assert set(m.wargear_ids) == {"000002627:" + g for g in gear}
    (champion,) = (m for m in models if m.model_profile_id == "000002627:khorne-berzerker-champion")
    assert set(champion.wargear_ids) == {"000002627:plasma-pistol", "000002627:chainblade"}
