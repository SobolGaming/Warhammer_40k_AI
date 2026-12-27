from __future__ import annotations

import json
from dataclasses import replace

import pytest

from warhammer40k_core.core import army_catalog as ac
from warhammer40k_core.core import attributes as at
from warhammer40k_core.core import datasheet as d
from warhammer40k_core.core.content_scope import CatalogContentScope
from warhammer40k_core.core.datasheet import (
    DatasheetWargearOption as Option,
)
from warhammer40k_core.core.datasheet import (
    DatasheetWargearOptionEffect as Effect,
)
from warhammer40k_core.core.datasheet import (
    WargearOptionEffectKind as Kind,
)
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.core.ruleset import RulesetId
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.core.wargear_selection_limits import DatasheetWargearSelectionLimit as Cap
from warhammer40k_core.engine.list_validation import resolve_wargear_selections
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.structured_wargear_allocation import allocate_structured_wargear
from warhammer40k_core.engine.unit_factory import UnitFactoryError, model_wargear_ids_by_model_id
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
)
from warhammer40k_core.engine.wargear_selections import (
    WargearBearerAssignment as Assign,
)
from warhammer40k_core.engine.wargear_selections import (
    WargearSelection as Choice,
)


def _apply(
    stock: tuple[str, ...],
    *items: tuple[Option, Choice],
    n: int = 5,
    other_models: int = 0,
    catalog_options: tuple[Option, ...] | None = None,
) -> dict[str, tuple[str, ...]]:
    C = at.Characteristic
    chars = tuple(
        at.CharacteristicValue(k, v, v, v)
        for k, v in zip(
            (C.MOVEMENT, C.TOUGHNESS, C.SAVE, C.WOUNDS, C.LEADERSHIP, C.OBJECTIVE_CONTROL),
            (6, 5, 3, 2, 6, 2),
            strict=True,
        )
    ) + tuple(
        at.CharacteristicValue.source_dash(k)
        for k in (C.WEAPON_SKILL, C.BALLISTIC_SKILL, C.INVULNERABLE_SAVE)
    )
    profile = d.ModelProfileDefinition(
        "p", "Model", chars, d.BaseSizeDefinition(d.BaseSizeKind.CIRCULAR, diameter_mm=32)
    )
    options = (
        Option("stock", "p", stock, stock, max_selections=len(stock)),
        *(opt for opt, _ in items),
    )
    profiles = (
        (profile, replace(profile, model_profile_id="other", name="Non-recipient"))
        if other_models
        else (profile,)
    )
    models = {"p": tuple(str(i) for i in range(n))}
    if other_models:
        models["other"] = tuple(f"other-{i}" for i in range(other_models))
    sheet = d.DatasheetDefinition(
        "fixture",
        "Fixture",
        CatalogContentScope.MATCHED_PLAY,
        d.DatasheetKeywordSet((), ("fixture",)),
        profiles,
        tuple(d.UnitCompositionDefinition(pid, 1, 10) for pid in models),
        wargear_options=options,
    )
    gear = sorted({g for opt in options for g in opt.allowed_wargear_ids})
    catalog = ac.ArmyCatalog(
        "test",
        RulesetId.warhammer_40000_eleventh(),
        "fixture",
        (
            sheet
            if catalog_options is None
            else replace(sheet, wargear_options=(options[0], *catalog_options)),
        ),
        tuple(Wargear(g, g) for g in gear),
        (FactionDefinition("fixture", "Fixture", ("fixture",)),),
    )
    requested = tuple(
        Choice.from_payload(json.loads(json.dumps(pick.to_payload()))) for _, pick in items
    )
    resolved = resolve_wargear_selections(
        catalog=catalog,
        datasheet=sheet,
        requested_selections=requested,
        model_profile_selections=tuple(
            ModelProfileSelection(pid, len(ids)) for pid, ids in models.items()
        ),
    )
    return model_wargear_ids_by_model_id(
        datasheet=sheet,
        model_ids_by_profile=models,
        wargear_selections=resolved,
        selected_mustering_options=(),
    )


def _pick(
    oid: str, gear: str, old: str | None = None, ordinal: int | None = None, count: int = 1
) -> tuple[Option, Choice]:
    effect = Effect(Kind.ADD_WARGEAR if old is None else Kind.REPLACE_WARGEAR, gear, 1, 1, old)
    opt = Option(
        oid,
        "p",
        (),
        (gear,),
        effects=(effect,),
        selection_limit=Cap("drones" if old is None else oid, 1, 2 if old is None else 1, 1),
    )
    return opt, Choice(
        oid, "p", (gear,), count, () if ordinal is None else (Assign(gear, ordinal, count),)
    )


@pytest.mark.parametrize("extra", [False, True])
def test_required_outputs_share_one_bearer(extra: bool) -> None:
    pair = ("rifle", "knives")
    old = ("boltgun", "sword")
    opt = Option(
        "pair",
        "p",
        (),
        pair,
        max_selections=2,
        effects=(
            Effect(Kind.REPLACE_WARGEAR, "rifle", 1, 1, "boltgun"),
            Effect(
                Kind.ADD_WARGEAR if extra else Kind.REPLACE_WARGEAR,
                "knives",
                1,
                1,
                None if extra else "sword",
            ),
        ),
        selection_limit=Cap("pairs", 5, 1, 1),
    )
    shield = _pick("a", "shield", "boltgun")
    implicit = (opt, Choice("pair", "p", pair))
    result = _apply(old, shield, implicit)
    assert result == _apply(old, implicit, shield)
    assert set(pair) <= set(result["1"])
    assert "knives" not in result["0"]
    marks = (Assign("rifle", 2, 1), Assign("knives", 2, 1))
    for count in (None, 1):
        assert _apply(old, shield, (opt, Choice("pair", "p", pair, count, marks))) == result
    with pytest.raises(ListValidationError, match="same bearer"):
        _apply(
            old, (opt, Choice("pair", "p", pair, None, (marks[0], Assign("knives", 1, 1)))), n=10
        )
    with pytest.raises(ListValidationError):
        _apply(old, (opt, Choice("pair", "p", ("rifle",))))


@pytest.mark.parametrize("first", [None, 1])
def test_group_limit_includes_automatic_choices(first: int | None) -> None:
    items = (_pick("a", "marker", ordinal=first), _pick("b", "shield"), _pick("c", "gun"))
    result = _apply(("base",), *items, n=2)
    assert sorted(map(len, result.values())) == [2, 3]
    with pytest.raises(ListValidationError, match="group exceeds its model-count-scaled limit"):
        _apply(("base",), *(_pick(g, g, count=2) for g in ("a", "b", "c")), n=2)


def test_opposite_swaps_on_distinct_original_stock() -> None:
    one = _pick("one", "plasma", "missile", 1)
    two = _pick("two", "missile", "plasma", 2)
    assert _apply(("missile", "plasma"), one, two, n=2) == {
        "0": ("plasma", "plasma"),
        "1": ("missile", "missile"),
    }
    with pytest.raises(UnitFactoryError, match="cycle"):
        _apply(("missile", "plasma"), one, _pick("two", "missile", "plasma", 1), n=2)
    assert _apply(("missile",), _pick("first", "final", "plasma", 1), one, n=1) == {"0": ("final",)}


def test_group_uses_actual_bearers_and_backtracks_for_later_repeated_choice() -> None:
    first = _pick("a", "marker", ordinal=1)
    second = _pick("b", "shield")
    last = _pick("c", "gun", count=2)
    stock = ("base",)
    assert _apply(stock, first, second, last, n=2) == {
        "0": ("base", "marker", "gun"),
        "1": ("base", "shield", "gun"),
    }
    with pytest.raises(UnitFactoryError, match="group limit"):
        _apply(stock, first, second, _pick("c", "gun"), n=1, other_models=1)
    with pytest.raises(ListValidationError, match="group limit"):
        _apply(stock, first, _pick("b", "shield", ordinal=1), _pick("c", "gun", ordinal=1), n=2)


def test_independent_choices_cannot_claim_a_compound_discount() -> None:
    ids = ("one", "two")
    marks = tuple(Assign(g, 1, 1) for g in ids)
    opt = Option(
        "guns",
        "p",
        (),
        ids,
        max_selections=2,
        effects=tuple(Effect(Kind.ADD_WARGEAR_IF_SELECTED, g, 1, 1) for g in ids),
        selection_limit=Cap("group", 1, 2, 2),
    )
    assert _apply(("base",), (opt, Choice("guns", "p", ids, 2, marks)), n=1) == {
        "0": ("base", *ids)
    }
    with pytest.raises(ListValidationError, match="must match selection_count"):
        _apply(("base",), (opt, Choice("guns", "p", ids, 1, marks)), n=1)


def _bundle(
    removed: str, primary: str, secondary: str, cap: Cap, ordinal: int
) -> tuple[Option, Choice]:
    outputs = (primary, secondary)
    option = Option(
        primary,
        "p",
        (),
        outputs,
        max_selections=2,
        effects=(
            Effect(Kind.REPLACE_WARGEAR, primary, 1, 1, removed),
            Effect(Kind.ADD_WARGEAR, secondary, 1, 1),
        ),
        selection_limit=cap,
    )
    return option, Choice(primary, "p", outputs, 1, tuple(Assign(g, ordinal, 1) for g in outputs))


def test_sanctifier_compound_swaps_keep_distinct_bearers() -> None:
    # Only the four eligible models can take either swap in a nine-model unit.
    melee = "sanctifier melee weapon"
    close = "close combat weapon"
    hand = _bundle(melee, "ministorum hand flamer", close, Cap("hand", 9, 1, 1), 1)
    icon, selected = _bundle(melee, "simulacrum imperialis", close, Cap("icon", 9, 1, 1), 4)
    result = _apply((melee,), hand, (icon, selected), n=4, other_models=5)
    assert sorted(result["0"]) == [close, "ministorum hand flamer"]
    assert sorted(result["3"]) == [close, "simulacrum imperialis"]
    assert result["1"] == result["2"] == (melee,)
    split = replace(
        selected,
        selection_count=None,
        bearer_assignments=(Assign("simulacrum imperialis", 4, 1), Assign(close, 2, 1)),
    )
    with pytest.raises(ListValidationError, match="same bearer"):
        _apply((melee,), hand, (icon, split), n=4, other_models=5)


def test_holy_fire_requires_plasma_on_the_selected_missionary() -> None:
    plasma = "plasma gun"
    gun, gun_pick = _pick("plasma", plasma, ordinal=2)
    fire, fire_pick = _pick("holy", "holy fire", ordinal=2)
    gun = replace(gun, selection_limit=Cap("plasma", 9, 1, 1))
    fire = replace(
        fire,
        selection_limit=Cap("holy", 9, 1, 1),
        conditions=(
            d.DatasheetWargearOptionCondition(
                d.WargearOptionConditionKind.MODEL_EQUIPPED_WITH, (plasma,)
            ),
        ),
    )
    stock = ("close combat weapon",)
    flamer, flamer_pick = _pick("flamer", "ministorum flamer", ordinal=1)
    fixed = (replace(flamer, selection_limit=Cap("flamer", 9, 1, 1)), flamer_pick)
    result = _apply(stock, (fire, fire_pick), (gun, gun_pick), fixed, n=2, other_models=7)
    assert result["0"] == (*stock, "ministorum flamer")
    assert result["1"] == (*stock, plasma, "holy fire")
    wrong = replace(fire_pick, bearer_assignments=(Assign("holy fire", 1, 1),))
    with pytest.raises(UnitFactoryError, match="ineligible model"):
        _apply(stock, (fire, wrong), (gun, gun_pick), fixed, n=2, other_models=7)
    melta, melta_pick = _pick("melta", "meltagun", ordinal=2)
    substitute = (replace(melta, selection_limit=Cap("melta", 9, 1, 1)), melta_pick)
    with pytest.raises(ListValidationError, match="condition"):
        _apply(stock, (fire, fire_pick), fixed, substitute, n=2, other_models=7)


@pytest.mark.parametrize("weapon", ["gauss scalpel", "tesla caster"])
def test_macrocyte_pair_consumes_one_choice(weapon: str) -> None:
    option, pick = _bundle(
        weapon,
        "atomiser beam",
        "nanoscarab projector",
        Cap("special", 1, 1, 1, max_group_selections=1),
        5,
    )
    stock = ("claws", weapon)
    result = _apply(stock, (option, pick))
    assert sorted(result["4"]) == ["atomiser beam", "claws", "nanoscarab projector"]
    assert all(result[str(i)] == stock for i in range(4))
    split = replace(
        pick,
        selection_count=None,
        bearer_assignments=(Assign("atomiser beam", 1, 1), Assign("nanoscarab projector", 2, 1)),
    )
    with pytest.raises(ListValidationError, match="same bearer"):
        _apply(stock, (option, split))
    with pytest.raises(ListValidationError, match="count must match"):
        _apply(stock, (option, replace(pick, selection_count=2)))


def test_broadside_optional_swap_retains_unselected_rail_rifles() -> None:
    stock = ("crushing bulk", "heavy rail rifle")
    option, pick = _pick("missiles", "high-yield missile pods", stock[1], 2)
    unchanged = _apply(stock, (option, Choice("missiles", "p", ())), n=2)
    assert unchanged == {"0": stock, "1": stock}
    assert _apply(stock, (option, pick), n=2) == {
        "0": stock,
        "1": ("crushing bulk", "high-yield missile pods"),
    }


def test_two_for_one_consumes_both_items_on_one_bearer() -> None:
    stock = ("bolter", "sword")
    option, pick = _pick("axe", "axe", "bolter", ordinal=1)
    helper = Effect(Kind.REMOVE_WARGEAR_IF_SELECTED, "axe", 1, 0, "sword")
    option = replace(option, effects=(*option.effects, helper))
    expected = {"0": ("axe",), "1": stock}
    assert _apply(stock, (option, pick), n=2) == expected
    assert _apply(stock, (option, replace(pick, bearer_assignments=())), n=2) == expected
    shield = _pick("shield", "shield", "sword", ordinal=1)
    with pytest.raises(UnitFactoryError, match="effect capacity"):
        _apply(stock, (option, pick), shield, n=2)


def test_equal_bundle_totals_still_require_matching_bearers() -> None:
    option, pick = _bundle("stock", "gun", "blade", Cap("pair", 1, 1, 1), 1)
    marks = tuple(Assign(g, i, 1) for g in pick.wargear_ids for i in (1, 2))
    for count in (None, 2):
        both = replace(pick, selection_count=count, bearer_assignments=marks)
        assert _apply(("stock",), (option, both), n=3) == {
            "0": ("gun", "blade"),
            "1": ("gun", "blade"),
            "2": ("stock",),
        }
    split = replace(
        pick, selection_count=None, bearer_assignments=(*marks[:-1], Assign("blade", 3, 1))
    )
    with pytest.raises(ListValidationError, match="same bearer"):
        _apply(("stock",), (option, split), n=3)


def test_double_exchange_requires_both_copies_on_one_bearer() -> None:
    option, pick = _pick("twin", "new", "old", ordinal=1)
    helper = Effect(Kind.REMOVE_WARGEAR_IF_SELECTED, "new", 1, 0, "old")
    option = replace(option, effects=(replace(option.effects[0], wargear_count=2), helper))
    for choice in (pick, replace(pick, bearer_assignments=())):
        stocks = {"a": ["old", "old"], "b": ["old"]}
        allocate_structured_wargear(
            selections=((option, choice),),
            model_ids_by_profile={"p": ("a", "b")},
            stocks=stocks,
            error_type=UnitFactoryError,
        )
        assert stocks == {"a": ["new", "new"], "b": ["old"]}
        split = {"a": ["old"], "b": ["old"]}
        with pytest.raises(UnitFactoryError):
            allocate_structured_wargear(
                selections=((option, choice),),
                model_ids_by_profile={"p": ("a", "b")},
                stocks=split,
                error_type=UnitFactoryError,
            )
        assert split == {"a": ["old"], "b": ["old"]}


def test_exchange_with_removal_and_bonus_spends_one_slot() -> None:
    option, pick = _bundle("gun", "spear", "orb", Cap("relic", 1, 1, 1, max_group_selections=1), 1)
    helper = Effect(Kind.REMOVE_WARGEAR_IF_SELECTED, "spear", 1, 0, "blade")
    option = replace(option, effects=(option.effects[0], helper, option.effects[1]))
    stock = ("blade", "gun")
    for choice in (pick, replace(pick, bearer_assignments=())):
        assert _apply(stock, (option, choice), n=2) == {"0": ("spear", "orb"), "1": stock}
    split = replace(
        pick, selection_count=None, bearer_assignments=(Assign("spear", 1, 1), Assign("orb", 2, 1))
    )
    with pytest.raises(ListValidationError, match="same bearer"):
        _apply(stock, (option, split), n=2)
    with pytest.raises(ListValidationError, match="every output"):
        _apply(stock, (option, Choice("spear", "p", ("spear",))), n=2)


@pytest.mark.parametrize("outputs", [("cannon",), ("cannon", "bolter")])
def test_counted_additions_consume_one_selection_per_bearer(outputs: tuple[str, ...]) -> None:
    option = Option(
        "sponsons",
        "p",
        (),
        outputs,
        max_selections=len(outputs),
        effects=tuple(Effect(Kind.ADD_WARGEAR, gear, 1, 2) for gear in outputs),
        selection_limit=Cap("mount", 1, 1, 1, max_group_selections=1),
    )
    marks = tuple(Assign(g, 1, 1) for g in outputs)
    for assignments in ((), marks):
        for count in (None, 1):
            pick = Choice("sponsons", "p", outputs, count, assignments)
            result = _apply(("hull",), (option, pick), n=2)
            assert result == {
                "0": ("hull", *(g for g in sorted(outputs) for _ in range(2))),
                "1": ("hull",),
            }
    with pytest.raises(ListValidationError):
        _apply(("hull",), (option, Choice("sponsons", "p", outputs, 2)), n=2)
    if len(outputs) == 2:
        split = Choice("sponsons", "p", outputs, None, (marks[0], Assign(outputs[1], 2, 1)))
        with pytest.raises(ListValidationError, match="same bearer"):
            _apply(("hull",), (option, split), n=2)
        for gear in outputs:
            partial = Choice("sponsons", "p", (gear,))
            stocks = {"0": ["hull"]}
            with pytest.raises(UnitFactoryError, match="every output"):
                allocate_structured_wargear(
                    selections=((option, partial),),
                    model_ids_by_profile={"p": ("0",)},
                    stocks=stocks,
                    error_type=UnitFactoryError,
                )
            assert stocks == {"0": ["hull"]}

    assert _apply(("hull",), (option, Choice("sponsons", "p", ())), n=1) == {"0": ("hull",)}
    original = replace(option, effects=tuple(replace(e, wargear_count=1) for e in option.effects))
    with pytest.raises(ListValidationError, match="structured wargear option effect count"):
        _apply(
            ("hull",), (option, Choice("sponsons", "p", outputs)), n=1, catalog_options=(original,)
        )


def test_conditional_counted_grants_are_independent() -> None:
    ids = ("bolter", "flamer")
    option = Option(
        "mounts",
        "p",
        (),
        ids,
        max_selections=2,
        effects=tuple(Effect(Kind.ADD_WARGEAR_IF_SELECTED, gear, 1, 2) for gear in ids),
        selection_limit=Cap("mount", 1, 1, 1),
    )
    assert _apply(("hull",), (option, Choice("mounts", "p", ids[:1])), n=1) == {
        "0": ("hull", "bolter", "bolter")
    }
    with pytest.raises(UnitFactoryError, match="group limit"):
        _apply(("hull",), (option, Choice("mounts", "p", ids)), n=1)
