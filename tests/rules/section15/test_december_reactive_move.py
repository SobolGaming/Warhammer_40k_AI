"""Paid Normal moves from the December detachment cards."""

from collections import Counter

import pytest

from tests.support.reactive_enemy import move_enemy
from tests.support.reactive_movement import MOVE, TARGET, accept_move
from tests.support.section04_fixtures import choose
from tests.support.section09_fixtures import events
from tests.support.section12_fixtures import begin
from tests.support.selected_target_defence import Defence, defence_session
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems import stratagem_decline_option
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.reactive_move_v1008 import (
    ReactiveMove,
    profiles,
)


def test_source_owners() -> None:
    cards = profiles()
    assert len({p.card.source_id for p in cards}) == len({p.card.stratagem_id for p in cards}) == 12
    assert len({p.owner for p in cards}) == 11
    assert sum(len(p.views) for p in cards) == 25
    assert Counter(p.trigger for p in cards) == {
        "nearby": 8,
        "fall_back": 2,
        "shot": 1,
        "phase_end": 1,
    }
    assert Counter(p.distance for p in cards) == {"d3_plus_3": 10, "d6": 1, "fixed6": 1}
    assert {p.cost for p in cards} == {1}
    for p in cards:
        assert p.rule().source_id == p.card.source_id
        assert len(p.views) == {"space-marines": 12, "adeptus-custodes": 2}.get(p.owner, 1)


NEAR = tuple(p for p in profiles() if p.trigger == "nearby")


def component(
    p: ReactiveMove, *, keywords: tuple[str, ...] | None = None, cp: int = 1
) -> LocalGameSession:
    faction = (
        p.faction[0]
        if p.faction
        else {
            "chaos-space-marines": "HERETIC ASTARTES",
            "adeptus-custodes": "ADEPTUS CUSTODES",
            "genestealer-cults": "GENESTEALER CULTS",
            "leagues-of-votann": "LEAGUES OF VOTANN",
        }[p.owner]
    )
    spec = Defence(
        "nearby",
        p.owner,
        faction,
        p.parent,
        p.detachment,
        p.card.stratagem_id,
        None,
        p.faction,
        p.rule().ir_hash(),
        other_keywords=keywords if keywords is not None else p.required or ("INFANTRY",),
    )
    return defence_session(
        spec, BattlePhase.MOVEMENT, profile=p, second_attacker=True, initial_cp=cp
    )


@pytest.mark.parametrize("p", NEAR, ids=[p.detachment for p in NEAR])
def test_paid_response(p: ReactiveMove) -> None:
    game = component(p)
    request = move_enemy(game, 0.5)
    assert f"use-stratagem:{p.card.stratagem_id}:target:{TARGET}" in {
        o.option_id for o in request.options
    }
    accept_move(game, p)


@pytest.mark.parametrize("p", NEAR, ids=[p.detachment for p in NEAR])
def test_wrong_keyword(p: ReactiveMove) -> None:
    game = component(p, keywords=("VEHICLE",))
    request = move_enemy(game, 0.5)
    assert request.decision_type == "select_movement_unit"
    assert not events(game, MOVE)


@pytest.mark.parametrize("case", ["decline", "outside", "unfunded"])
def test_no_spend(case: str) -> None:
    p = next(p for p in NEAR if p.distance == "d6")
    game = component(p, keywords=("MOUNTED",), cp=0 if case == "unfunded" else 1)
    request = move_enemy(game, -2 if case == "outside" else 0.5)
    if case == "decline":
        choose(game, request, stratagem_decline_option().option_id)
    else:
        assert request.decision_type == "select_movement_unit"
    assert not events(game, "command_points_spent")
    assert not events(game, MOVE)


@pytest.mark.parametrize("detachment", [p.detachment for p in NEAR])
def test_stock_response(detachment: str) -> None:
    from tests.support.reactive_movement import game_for

    p = next(p for p in NEAR if p.detachment == detachment)
    game = game_for(detachment, 8.5)
    if detachment == "farseekers":
        state = game.lifecycle.state
        assert state is not None
        (warlord,) = (
            unit
            for army in state.army_definitions
            for unit in army.units
            if unit.unit_instance_id == "army-alpha:warlord"
        )
        (kahl,) = warlord.own_models
        assert set(kahl.wargear_ids) == {
            "kahl:stock:autoch-pattern-combi-bolter",
            "kahl:stock:forgewrought-plasma-axe",
            "kahl:stock:rampart-crest",
        }
    selection = begin(game)
    assert selection.decision_type == "select_movement_unit"
    game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
    assert begin(game) == selection
    move_enemy(game, -0.5)
    accept_move(game, p)


@pytest.mark.parametrize("case", ["outside", "engaged", "shocked", "insufficient"])
def test_stock_boundaries(case: str) -> None:
    from tests.support.reactive_movement import game_for

    game = game_for(
        "gladius-task-force",
        8.501 if case == "outside" else 7,
        second_enemy=case == "engaged",
        cp=0 if case == "insufficient" else 1,
        shocked=case == "shocked",
    )
    request = move_enemy(game, -0.5)
    assert not any("use-stratagem:v1008:" in o.option_id for o in request.options)
    assert not events(game, MOVE)
    assert not events(game, "command_points_spent")


def test_all_owner_and_inherited_bindings() -> None:
    from dataclasses import replace

    from tests.support.reactive_stock import stock_control
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.reactive_move_v1008 import (
        contributions_for_catalog,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError

    catalog, _, prices = stock_control()
    checked: set[tuple[str, str]] = set()
    for p in profiles():
        det = next(d for d in catalog.detachments if d.detachment_id == p.detachment)
        owner = next(f for f in catalog.factions if f.faction_id == p.owner)
        price = next(
            d for d in prices.faction_by_id(p.owner).detachments if d.detachment_id == p.detachment
        )
        assert det.detachment_point_cost == price.detachment_point_cost
        for view in p.views:
            f = replace(owner, faction_id=view)
            child = replace(det, faction_id=view, detachment_id=f"{view}:{p.detachment}")
            routed = replace(
                catalog,
                detachments=(child,),
                factions=(f, *(o for o in catalog.factions if o.faction_id != view)),
            )
            assert not contributions_for_catalog(routed, ())
            (binding,) = contributions_for_catalog(routed, (child.detachment_id,))
            (record,) = binding.stratagem_records
            assert record.detachment_id == child.detachment_id
            assert record.definition.source_id == p.card.source_id
            assert record.definition.stratagem_id == p.card.stratagem_id
            checked.add((view, p.card.source_id))
        drift = replace(det, source_ids=("fixture:unrelated",))
        with pytest.raises(GameLifecycleError, match="source binding drifted"):
            contributions_for_catalog(replace(catalog, detachments=(drift,)), (det.detachment_id,))
    assert len(checked) == 25


def test_second_move_of_same_phase_cannot_reopen_paid_response() -> None:
    from tests.support.selected_target_defence import A
    from warhammer40k_core.engine.triggered_movement_selection import (
        triggered_normal_move_ineligibility,
    )

    p = next(p for p in NEAR if p.distance == "d6")
    game = component(p, cp=2)
    move_enemy(game, 0.5)
    game = accept_move(game, p)
    state = game.lifecycle.state
    assert state is not None
    assert (
        triggered_normal_move_ineligibility(state, A, TARGET)
        == "already_made_normal_move_this_phase"
    )
    request = move_enemy(game, 2.5, unit_id="army-beta:second")
    assert not any(p.card.stratagem_id in o.option_id for o in request.options)
    assert len(events(game, MOVE)) == len(events(game, "command_points_spent")) == 1


def test_stock_model_heights_and_base_provenance() -> None:
    from tests.support.reactive_stock import stock_control
    from warhammer40k_core.core.model_geometry_catalog import GeometryMeasurementKind

    catalog, geometries, _ = stock_control()
    by_id = {g.model_profile_id: g for g in geometries}
    # The owner supplies a separate Nob estimate. The Justicar and Havoc Champion
    # inherit their respective unit estimates in the December height inventory.
    heights = {
        "Nob": 56,
        "Stormboy": 52,
        "Warboss in Mega Armour": 65,
        "Interceptor": 44,
        "Interceptor Justicar": 44,
        "Brotherhood Champion": 44,
        "Havoc Champion": 44,
        "Havoc": 44,
        "Chaos Lord": 52,
        "Custodian Wardens": 52,
        "Hernkyn Pioneer": 46,
        "Kâhl": 46,
        "Purestrain Genestealer": 38,
        "Sanguinary Guard": 58,
        "Lokhust Heavy Destroyer": 68,
    }
    checked: set[str] = set()
    for sheet in catalog.datasheets:
        for model in sheet.model_profiles:
            if model.name not in heights:
                continue
            geo = by_id[model.model_profile_id]
            assert geo.height.height_inches == heights[model.name] / 25.4
            parts = {e.measurement_kind: e for e in geo.evidence}
            height = parts[GeometryMeasurementKind.HEIGHT]
            assert height.document_reference is not None
            assert "december_v1008/heights.json" in height.document_reference
            base = parts[GeometryMeasurementKind.FOOTPRINT]
            assert base.document_reference is not None
            assert "Event Companion" in base.document_reference
            if model.name == "Hernkyn Pioneer":
                assert dict(base.source_dimensions) == {"length": 90, "width": 52.5}
            else:
                assert dict(base.source_dimensions) == {"diameter": model.base_size.diameter_mm}
            checked.add(model.name)
    assert checked == set(heights)
