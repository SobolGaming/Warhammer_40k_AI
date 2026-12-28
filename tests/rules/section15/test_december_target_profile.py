"""December defence on components and strict, independently priced Marine rosters."""

import hashlib
import json
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest

from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support import reactive_stock
from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.faction_batch01 import events
from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.section04_fixtures import choose, finish_attacks, shooting_request, weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section12_fixtures import begin
from tests.support.selected_target_defence import (
    A,
    B,
    Defence,
    declare_target_attack,
    defence_session,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import (
    DatasheetAbilityDescriptor,
    DatasheetKeywordSet,
)
from warhammer40k_core.core.datasheet import (
    DatasheetWargearOption as Option,
)
from warhammer40k_core.core.datasheet import (
    DatasheetWargearOptionEffect as Effect,
)
from warhammer40k_core.core.datasheet import (
    WargearOptionEffectKind as Kind,
)
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.core.wargear_selection_limits import DatasheetWargearSelectionLimit as Limit
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.target_profile_v1008 import (
    contributions_for_catalog,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListProvenance,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems_generic_metadata import stratagem_turn_unavailable_reason
from warhammer40k_core.engine.stratagems_model import StratagemEligibilityContext
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mfm_source import MfmSourcePackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.target_profile_v1008 import (
    TargetProfile,
    profiles,
    stock_control,
)


def test_owners() -> None:
    cards = profiles()
    assert len(cards) == 15
    assert sum(len(p.views) for p in cards) == 62
    assert len({p.card.stratagem_id for p in cards}) == 15
    assert sum(p.damage for p in cards) == 4
    assert len({p.owner for p in cards}) == 10


def _spec(p: TargetProfile, scenario: str = "guard0") -> Defence:
    return Defence(
        scenario,
        p.owner,
        p.faction_keyword,
        p.parent,
        p.detachment,
        p.card.stratagem_id,
        None,
        (),
        p.rule().ir_hash(),
        other_keywords=p.required or p.any_of[:1] or ("INFANTRY",),
    )


def _outcomes(game: LocalGameSession) -> tuple[list[int], list[int]]:
    aps: list[int] = []
    damages: list[int] = []
    for row in events(game, "attack_sequence_step"):
        payload = row["payload"]
        if not isinstance(payload, dict):
            continue
        if row["step"] == "save":
            options = payload["save_options"]
            assert isinstance(options, list)
            for option in options:
                assert isinstance(option, dict)
                ap = option["armor_penetration"]
                assert isinstance(ap, int)
                aps.append(ap)
        if row["step"] == "damage":
            damage = payload["damage_application"]
            if isinstance(damage, dict):
                value = damage["requested_damage"]
                assert isinstance(value, int)
                damages.append(value)
    return aps, damages


@pytest.mark.parametrize("p", profiles(), ids=[p.detachment for p in profiles()])
def test_response(p: TargetProfile) -> None:
    phase = BattlePhase.SHOOTING
    # Fixed replay seeds which reach both the saving throw and damage application.
    scenario = {
        "guardians-of-the-throne": "guard1",
        "abhuman-auxiliaries": "guard1",
        "the-phaerons-armoury": "guard3",
        "tactical-brethren": "guard1",
        "terminator-storm-force": "guard1",
        "xenocult-masses": "guard7",
    }.get(p.detachment, "guard0")
    spec = _spec(p, scenario)
    game = defence_session(spec, phase, profile=p, rifle=(-2, 2), second_attacker=not p.terrain)
    state = game.lifecycle.state
    assert state is not None
    trigger = TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET
    index = runtime_content_bundle(game.lifecycle).stratagem_indexes_by_player_id[A]
    cards = [
        r.definition for r in index.records_for(trigger) if r.definition.stratagem_id == spec.card
    ]
    context = StratagemEligibilityContext.from_state(state=state, player_id=A, trigger_kind=trigger)
    ranged = p.detachment in ("hunting-warpack", "xenocult-masses")
    assert {c.timing.phase for c in cards} == ({phase} if ranged else {phase, BattlePhase.FIGHT})
    for card in cards:
        assert card.timing.phase is not None
        for active in (A, B):
            assert stratagem_turn_unavailable_reason(
                definition=card,
                context=replace(context, phase=card.timing.phase, active_player_id=active),
            ) == (
                "stratagem_requires_opponent_turn"
                if active == A and card.timing.phase is phase
                else None
            )
    declare_target_attack(spec, game, phase)
    request = begin(game)
    option = f"use-stratagem:{spec.card}:target:army-alpha:target"
    assert request.actor_id == A
    assert [o.option_id for o in request.options if spec.card in o.option_id] == [option]
    saved = game.to_persistence_payload()
    declined = LocalGameSession.from_persistence_payload(saved)
    choose(declined, begin(declined), "decline_stratagem_window")
    assert not events(declined, "command_points_spent")
    choose(game, request, option)
    begin(game)
    aps, damages = _outcomes(game)
    assert set(aps) == {-2 if p.damage else -1}
    assert set(damages) == {1 if p.damage else 2}
    (spend,) = events(game, "command_points_spent")
    assert spend["applied_amount"] == p.card.command_point_cost
    (used,) = events(game, "stratagem_used")
    assert used["source_id"] == p.card.source_id
    assert events(game, "generic_rule_attack_sequence_effects_expired")
    assert (
        ReplayRunner.from_payload(game.replay_artifact(artifact_id=spec.scenario))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize(
    "p",
    [p for p in profiles() if p.terrain or p.objective],
    ids=[p.detachment for p in profiles() if p.terrain or p.objective],
)
def test_wrong_position(p: TargetProfile) -> None:
    spec = _spec(p)
    game = defence_session(spec, BattlePhase.SHOOTING, profile=p, in_position=False)
    declare_target_attack(spec, game, BattlePhase.SHOOTING)
    assert events(game, "attack_sequence_step")
    assert not events(game, "command_points_spent")


@pytest.mark.parametrize(
    ("detachment", "keywords"),
    [
        ("guardians-of-the-throne", ("IMPERIUM", "INFANTRY", "TRUSTED SENTINEL")),
        ("emperors-chosen", ("IMPERIUM", "INFANTRY", "TRUSTED SENTINEL")),
        ("the-phaerons-armoury", ("FLY",)),
        ("the-phaerons-armoury", ("TITANIC",)),
        ("champions-of-fenris", ("INFANTRY",)),
        ("lions-of-the-emperor", ("INFANTRY",)),
        ("crusher-stampede", ("INFANTRY",)),
        ("tools-of-torment", ("INFANTRY",)),
        ("terminator-storm-force", ("INFANTRY",)),
        ("abhuman-auxiliaries", ("OGRYN",)),
        ("lords-of-the-forge", ("INFANTRY",)),
        ("hunting-warpack", ("TITANIC",)),
        ("xenocult-masses", ("INFANTRY",)),
    ],
)
def test_wrong_keywords(detachment: str, keywords: tuple[str, ...]) -> None:
    p = next(p for p in profiles() if p.detachment == detachment)
    spec = _spec(p)
    game = defence_session(
        spec,
        BattlePhase.SHOOTING,
        profile=p,
        alternate_name="Custodian Wardens" if "TRUSTED SENTINEL" in keywords else "Ordinary",
        alternate=DatasheetKeywordSet(keywords=keywords, faction_keywords=(p.faction_keyword,)),
    )
    declare_target_attack(spec, game, BattlePhase.SHOOTING)
    assert events(game, "attack_sequence_step")
    assert not events(game, "command_points_spent")


def _play(game: LocalGameSession, spec: Defence, phase: BattlePhase) -> None:
    declare_target_attack(spec, game, phase)
    choose(game, begin(game), f"use-stratagem:{spec.card}:target:army-alpha:target")
    begin(game)


@pytest.mark.parametrize("detachment", ["crusher-stampede", "assault-brethren"])
def test_second_attacker_same_phase(detachment: str) -> None:
    p = next(p for p in profiles() if p.detachment == detachment)
    spec = _spec(p, "guard9")
    game = defence_session(
        spec, BattlePhase.SHOOTING, profile=p, rifle=(-2, 2), second_attacker=True
    )
    _play(game, spec, BattlePhase.SHOOTING)
    first_ap, first_damage = _outcomes(game)
    assert set(first_ap) == {-2 if p.damage else -1}
    if p.damage:
        assert first_damage == [1]
    assert events(game, "generic_rule_attack_sequence_effects_expired")
    game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
    request = shooting_request(game, "army-beta:second")
    submit(
        game, [weapon_rows(request)[0]], ["army-alpha:target"], "normal", result_id="second-shot"
    )
    aps, damage = _outcomes(game)
    assert set(aps[len(first_ap) :]) == {-2}
    assert set(damage[len(first_damage) :]) == {2}
    assert len(events(game, "command_points_spent")) == 1
    assert (
        ReplayRunner.from_payload(game.replay_artifact(artifact_id=spec.scenario))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize("detachment", ["crusher-stampede", "assault-brethren"])
def test_profile_floor(detachment: str) -> None:
    p = next(p for p in profiles() if p.detachment == detachment)
    spec = _spec(p, "guard1" if p.damage else "guard0")
    game = defence_session(
        spec,
        BattlePhase.SHOOTING,
        profile=p,
        rifle=(-2 if p.damage else 0, 1),
        second_attacker=True,
    )
    _play(game, spec, BattlePhase.SHOOTING)
    aps, damage = _outcomes(game)
    assert set(aps) == {-2 if p.damage else 0}
    if p.damage:
        assert set(damage) == {1}


@pytest.mark.parametrize("detachment", ["hunting-warpack", "xenocult-masses"])
def test_shooting_only(detachment: str) -> None:
    p = next(p for p in profiles() if p.detachment == detachment)
    game = defence_session(_spec(p), BattlePhase.FIGHT, profile=p, in_position=False)
    declare_target_attack(_spec(p), game, BattlePhase.FIGHT)
    assert events(game, "attack_sequence_step")
    assert not events(game, "command_points_spent")


@pytest.mark.parametrize(
    "p",
    [p for p in profiles() if not p.ranged],
    ids=[p.detachment for p in profiles() if not p.ranged],
)
def test_fight(p: TargetProfile) -> None:
    spec = _spec(p)
    if p.any_of:
        spec = replace(spec, other_keywords=("OGRYN SQUAD",))
    game = defence_session(spec, BattlePhase.FIGHT, profile=p, active=A)
    _play(game, spec, BattlePhase.FIGHT)
    assert events(game, "command_points_spent")
    assert events(game, "generic_rule_attack_sequence_effects_expired")


_STOCK: dict[str, tuple[tuple[str, int], ...]] = {
    "adeptus-custodes": (("shield-captain-in-allarus-terminator-armour", 175),),
    "adeptus-mechanicus": (("tech-priest-enginseer", 65),),
    "astra-militarum": (("ogryn-squad", 60), ("commissar", 30)),
    "chaos-knights": (("war-dog-stalker", 135), ("knight-rampager", 350)),
    "drukhari": (("haemonculus", 50),),
    "genestealer-cults": (("neophyte-hybrids", 70), ("primus", 75)),
    "necrons": (("obelisk", 280), ("overlord", 90)),
    "tyranids": (("hive-tyrant", 195),),
    "space-marines": (("bladeguard-ancient", 70),),
    "space-wolves": (("bladeguard-ancient", 70),),
}


def _stock_army(det: str, disp: str, player: str, army_id: str, unit: str) -> ArmyMusterRequest:
    catalog, _, pkg = stock_control()
    owner = next(p.owner for p in profiles() if p.detachment == det)
    stock = (
        (("captain-in-terminator-armour", 90),)
        if det == "terminator-storm-force"
        else _STOCK[owner]
    )
    return _priced_army(catalog, pkg, stock, det, disp, player, army_id, unit, owner)


def _priced_army(
    catalog: ArmyCatalog,
    pkg: MfmSourcePackage,
    stock: tuple[tuple[str, int], ...],
    det: str,
    disp: str,
    player: str,
    army_id: str,
    unit: str,
    owner: str,
    *,
    exchange: WargearSelection | None = None,
    full_first_unit: bool = False,
) -> ArmyMusterRequest:
    units: list[PlayerArmyListUnit] = []
    for i, (sheet, cost) in enumerate(stock):
        composition = catalog.datasheet_by_id(sheet).composition
        selection = UnitMusterSelection(
            "warlord" if i else unit,
            sheet,
            tuple(
                ModelProfileSelection(
                    row.model_profile_id,
                    row.max_models if full_first_unit and i == 0 else row.min_models,
                )
                for row in composition
            ),
        )
        if i == 0 and exchange is not None:
            selection = replace(selection, wargear_selections=(exchange,))
        units.append(PlayerArmyListUnit(selection, cost))
    leader = units[-1].selection
    al = PlayerArmyList(
        det,
        det,
        owner,
        DetachmentSelection(owner, (det,)),
        disp,
        BattleSize.INCURSION,
        sum(cost for _, cost in stock),
        tuple(units),
        PlayerArmyListProvenance("stock-control", "40k.app", "1008", pkg.source_package_id),
        warlord_selection=WarlordSelection(
            leader.model_profile_selections[0].model_profile_id,
            1,
            leader.unit_selection_id,
            "core:muster-warlord-selection",
        ),
    )
    return army_muster_request_from_player_army_list(
        catalog=catalog, army_list=al, points_source_package=pkg, army_id=army_id, player_id=player
    )


def _stock_poses(p: TargetProfile, shooting: bool) -> dict[str, tuple[Pose, ...]]:
    positions: dict[str, tuple[Pose, ...]] = {
        "target": (Pose.at(4, 3),),
        "enemy": (Pose.at(9 if shooting else 6, 3),),
    }
    if p.owner == "tyranids":
        positions["enemy"] = (Pose.at(6.4, 3),)
    if p.detachment == "the-phaerons-armoury":
        positions = {"target": (Pose.at(40, 4),), "enemy": (Pose.at(40, 10.5),)}
    if p.detachment == "lords-of-the-forge":
        positions = {"target": (Pose.at(37.5, 10),), "enemy": (Pose.at(42, 10),)}
    if p.detachment == "hunting-warpack":
        positions = {"target": (Pose.at(5, 49.12),), "enemy": (Pose.at(5, 54),)}
    if p.detachment == "abhuman-auxiliaries":
        positions = {
            "target": tuple(Pose.at(5.5, y) for y in (28.45, 30.25, 32.05)),
            "enemy": (Pose.at(1.5, 30.25),),
        }
    if p.terrain:
        positions = {
            "target": tuple(Pose.at(5, 15.7 + i * 1.1) for i in range(6))
            + tuple(Pose.at(x, y) for x in (6.1, 7.2) for y in (18.1, 19.3)),
            "enemy": (Pose.at(1.5, 18),),
        }
    if len(_STOCK[p.owner]) == 2:
        positions["warlord"] = (Pose.at(4, 4) if p.owner == "necrons" else Pose.at(39, 4),)
    return positions


@pytest.mark.parametrize("p", profiles(), ids=[p.detachment for p in profiles()])
def test_stock_response(p: TargetProfile) -> None:
    det = p.detachment
    catalog, geo, _ = stock_control()
    d = next(d for d in catalog.detachments if d.detachment_id == det)
    disp = d.force_disposition_ids[0]
    opposing = {
        "priority-assets": "tactical-brethren",
        "purge-the-foe": "devastator-brethren",
        "take-and-hold": "assault-brethren",
        "disruption": "tactical-brethren",
        "reconnaissance": "tactical-brethren",
    }[disp]
    enemy_disp = next(
        v for v in catalog.detachments if v.detachment_id == opposing
    ).force_disposition_ids[0]
    armies = (
        _stock_army(det, disp, A, "army-alpha", "target"),
        _stock_army(opposing, enemy_disp, B, "army-beta", "enemy"),
    )
    assert all(x.roster_legality_required for x in armies)
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{disp}-vs-{enemy_disp}-layout-3",
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id=disp,
        defender_force_disposition_id=enemy_disp,
    )
    shooting = not p.damage and det != "devastator-brethren"
    phase = BattlePhase.SHOOTING if shooting else BattlePhase.FIGHT
    # Fixed fixture seeds reach a saving throw and, for Damage responses, an unsaved wound.
    seed = {
        "assault-brethren": "assault-brethren",
        "tactical-brethren": "assault-brethren",
        "devastator-brethren": det,
        "champions-of-fenris": det,
        "lions-of-the-emperor": det,
        "hunting-warpack": "stock0",
        "guardians-of-the-throne": "stock0",
        "emperors-chosen": "stock0",
        "abhuman-auxiliaries": "stock0",
        "lords-of-the-forge": "stock1",
        "terminator-storm-force": "stock1",
        "crusher-stampede": "stock1",
        "tools-of-torment": "stock2",
        "the-phaerons-armoury": "stock10",
        "xenocult-masses": "stock7",
    }[det]
    positions = _stock_poses(p, shooting)
    config = GameConfig(
        private_rng_seed=fixture_private_rng_seed(seed),
        game_id=seed,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=armies,
        model_geometries=geo,
        player_ids=(A, B),
        turn_order=(A, B),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    life, _ = fight_lifecycle(
        game_id=config.game_id,
        alpha_unit_ids=tuple(k for k in positions if k != "enemy"),
        enemy_unit_ids=("enemy",),
        origins={k: v[0] for k, v in positions.items()},
        poses_by_unit_key=positions,
        config=config,
        battle_phase=phase,
        turn_player_id=B,
        fights_first_unit_keys=() if shooting else ("enemy",),
    )
    assert life.state is not None
    grant_cp(life.state, player_id=A, amount=p.cost)
    game = LocalGameSession(life)
    if begin(game).decision_type == "start_mission_action":
        choose(game, begin(game), "continue_to_shooting")
    declare_target_attack(_spec(p), game, phase)
    request = begin(game)
    saved = game.to_persistence_payload()
    game = LocalGameSession.from_persistence_payload(saved)
    assert begin(game) == request
    choose(game, request, f"use-stratagem:{p.card.stratagem_id}:target:army-alpha:target")
    finish_attacks(game)
    assert len(events(game, "generic_rule_attack_sequence_effects_expired")) == 1
    assert events(game, "command_points_spent")[0]["applied_amount"] == p.cost
    assert ReplayRunner.from_payload(game.replay_artifact(artifact_id=det)).run().reproduced_exactly
    aps, damage = _outcomes(game)
    assert set(aps) == {0 if shooting else (-2 if p.damage else -1)}
    if p.damage:
        assert set(damage) == {1}


def test_view_bindings_and_prices() -> None:
    from warhammer40k_core.engine.army_mustering import validate_roster_legality
    from warhammer40k_core.engine.army_points import calculate_mfm_army_points
    from warhammer40k_core.engine.player_army_list import PlayerArmyListError

    base, geometry, package = stock_control()
    req = _stock_army("xenocult-masses", "reconnaissance", A, "army-alpha", "target")
    saved = PlayerArmyList(
        "xenocult-masses",
        "xenocult-masses",
        req.detachment_selection.faction_id,
        req.detachment_selection,
        req.force_disposition_id,
        req.battle_size,
        145,
        tuple(
            PlayerArmyListUnit(u, cost)
            for u, cost in zip(req.unit_selections, (70, 75), strict=True)
        ),
        PlayerArmyListProvenance("stock-control", "40k.app", "1008", package.source_package_id),
        warlord_selection=req.warlord_selection,
    )
    assert (
        army_muster_request_from_player_army_list(
            catalog=base, army_list=saved, army_id=req.army_id, player_id=req.player_id
        )
        == req
    )
    original = package.faction_by_id(saved.faction_id)
    stale = replace(
        original, units=tuple(replace(u, source_id=u.source_id + ":stale") for u in original.units)
    )
    with pytest.raises(PlayerArmyListError, match="differ from current MFM"):
        army_muster_request_from_player_army_list(
            catalog=base,
            army_list=saved,
            army_id=req.army_id,
            player_id=req.player_id,
            points_source_package=replace(package, factions=(stale,)),
        )
    assert calculate_mfm_army_points(catalog=base, request=req).matches_roster_points(req)
    for index, point in enumerate(req.unit_points):
        lines = list(req.unit_points)
        lines[index] = replace(point, points=point.points + 1)
        report = validate_roster_legality(
            catalog=base,
            request=replace(req, unit_points=tuple(lines)),
            model_geometries=geometry,
        )
        assert "source_backed_points_invalid" in {v.violation_code for v in report.violations}

    chapters = {
        "space-marines",
        "ultramarines",
        "blood-angels",
        "space-wolves",
        "white-scars",
        "salamanders",
        "deathwatch",
        "dark-angels",
        "imperial-fists",
        "raven-guard",
        "iron-hands",
        "black-templars",
    }
    for p in profiles():
        owners = {p.owner}
        if p.owner == "space-marines":
            owners = chapters
        elif p.owner == "adeptus-custodes":
            owners.add("anathema-psykana")
        assert set(p.views) == owners
        faction = package.faction_by_id(p.owner)
        price = next(x for x in faction.detachments if x.detachment_id == p.detachment)
        assert price.force_disposition_ids is not None
        assert p.cost == (
            2
            if p.detachment
            in {
                "crusher-stampede",
                "champions-of-fenris",
                "terminator-storm-force",
                "lions-of-the-emperor",
            }
            else 1
        )
        for view in p.views:
            # Only catalog routing is exercised here. No model is mustered for a view.
            owner = replace(
                base.factions[0],
                faction_id=view,
                name=view,
                faction_keywords=(p.faction_keyword,),
                source_ids=(f"faction-app:{view}",),
            )
            det = replace(
                next(d for d in base.detachments if d.detachment_id == p.detachment),
                faction_id=view,
                name=price.name,
                canonical_detachment_id=p.detachment,
                detachment_id=f"{view}:{p.detachment}",
                source_ids=(p.parent, price.source_id),
                rule_source_ids=(p.parent,),
                stratagem_ids=(p.card.stratagem_id,),
                detachment_point_cost=price.detachment_point_cost,
                force_disposition_ids=price.force_disposition_ids,
            )
            catalog = replace(
                base,
                factions=(owner, *(f for f in base.factions if f.faction_id != view)),
                detachments=(det,),
                stratagems=(p.card,),
            )
            assert not contributions_for_catalog(catalog, ())
            (contribution,) = contributions_for_catalog(catalog, (det.detachment_id,))
            records = contribution.stratagem_records
            assert len(records) == len(p.card.timing_tags)
            assert {r.definition.source_id for r in records} == {p.card.source_id}
            assert {r.definition.stratagem_id for r in records} == {p.card.stratagem_id}
            assert {r.detachment_id for r in records} == {det.detachment_id}


def test_parent_binding_drift() -> None:
    base, _, _ = stock_control()
    det = base.detachments[0]
    other = replace(det, source_ids=("fixture:wrong-parent",))
    with pytest.raises(GameLifecycleError, match="source binding drifted"):
        contributions_for_catalog(replace(base, detachments=(other,)), (det.detachment_id,))


def test_one_neophyte_outside_terrain() -> None:
    p = next(p for p in profiles() if p.terrain)
    spec = _spec(p)
    game = defence_session(spec, BattlePhase.SHOOTING, profile=p, partial_terrain=True)
    declare_target_attack(spec, game, BattlePhase.SHOOTING)
    assert events(game, "attack_sequence_step")
    assert not events(game, "command_points_spent")


def test_insufficient_points() -> None:
    p = next(p for p in profiles() if p.detachment == "crusher-stampede")
    spec = _spec(p)
    game = defence_session(spec, BattlePhase.SHOOTING, profile=p, initial_cp=1)
    declare_target_attack(spec, game, BattlePhase.SHOOTING)
    assert events(game, "attack_sequence_step")
    state = game.lifecycle.state
    assert state is not None
    assert state.command_point_total(A) == 1
    assert not events(game, "stratagem_used")


DEMAGOGUE = "40k-app:v1008:7291fa506aedd55ddab084be0ae6d23dbed9119933de1046e8e0bb3ab92a6920"


@cache
def _primus_formation(*, attached: bool) -> str:
    """Share only the immutable formation before CP, prior casualties or shooting."""
    from warhammer40k_core.core.attachment_eligibility import (
        AttachmentEligibility,
        AttachmentRole,
        AttachmentTargetEligibility,
    )
    from warhammer40k_core.engine.event_log import canonical_json
    from warhammer40k_core.engine.list_validation import AttachmentDeclaration

    catalog, geo, pkg = stock_control()
    leader = catalog.datasheet_by_id("primus")
    allowance = pkg.faction_by_id("genestealer-cults").unit_by_id("primus").leader_allowance
    assert allowance is not None
    assert "neophyte-hybrids" in allowance.allowed_bodyguard_unit_ids
    target = AttachmentTargetEligibility("neophyte-hybrids", (allowance.source_id,))
    assert leader.attachment_eligibilities == (
        AttachmentEligibility(AttachmentRole.LEADER, (target,)),
    )
    demagogue, unresolved = leader.abilities
    assert demagogue.source_id == DEMAGOGUE
    assert demagogue.rule_ir_payload is not None
    assert "Cult Demagogue" not in unresolved.effect_description
    assert "Decoys and Misdirection" in unresolved.effect_description
    own = _stock_army("xenocult-masses", "reconnaissance", A, "army-alpha", "target")
    if attached:
        own = replace(own, attachment_declarations=(AttachmentDeclaration("warlord", "target"),))
    enemy = _stock_army("tactical-brethren", "priority-assets", B, "army-beta", "enemy")
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-reconnaissance-vs-priority-assets-layout-3",
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="priority-assets",
    )
    cfg = GameConfig(
        private_rng_seed=fixture_private_rng_seed("demagogue"),
        game_id="demagogue",
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=(own, enemy),
        model_geometries=geo,
        player_ids=(A, B),
        turn_order=(A, B),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    pos = _stock_poses(next(p for p in profiles() if p.detachment == "xenocult-masses"), True)
    pos["warlord"] = (Pose.at(6.25, 16.8),)
    life, _ = fight_lifecycle(
        game_id=cfg.game_id,
        alpha_unit_ids=("target", "warlord"),
        enemy_unit_ids=("enemy",),
        origins={k: v[0] for k, v in pos.items()},
        poses_by_unit_key=pos,
        config=cfg,
        battle_phase=BattlePhase.SHOOTING,
        prepare_formations=True,
        turn_player_id=A,
    )
    assert life.state is not None
    assert all(a.roster_legality_report.is_legal for a in life.state.army_definitions)
    return canonical_json(life.to_payload())


def _primus_game(*, attached: bool, casualties: bool = False) -> LocalGameSession:
    import json

    from warhammer40k_core.engine.lifecycle import GameLifecycle

    life = GameLifecycle.from_payload(json.loads(_primus_formation(attached=attached)))
    assert life.state is not None
    if attached and not casualties:
        grant_cp(life.state, player_id=A, amount=1)
    if casualties:
        from tests.phase11c_command_phase_helpers import (
            destroy_models_with_recorded_mortal_wounds,
            unit_by_id,
        )

        target = unit_by_id(life.state, "army-alpha:target")
        for i, model in enumerate(target.own_model_ids()):
            destroy_models_with_recorded_mortal_wounds(
                state=life.state,
                decisions=life.decision_controller,
                unit_instance_id="attached-unit:army-alpha:target",
                model_instance_ids=(model,),
                application_id=f"prior-loss-{i}",
                destroying_player_id=B,
            )
    game = LocalGameSession(life)
    if begin(game).decision_type == "use_stratagem":
        choose(game, begin(game), "decline_stratagem_window")
    if begin(game).decision_type == "start_mission_action":
        choose(game, begin(game), "continue_to_shooting")
    return game


@pytest.mark.parametrize("scenario", ["bodyguard", "leader", "survivor", "solo"])
def test_primus_reroll(scenario: str) -> None:
    from copy import deepcopy

    from tests.support.section04_fixtures import body, declare_shooting
    from warhammer40k_core.adapters.access_control import ViewerContext
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.replay import ReplayArtifact

    game = _primus_game(attached=scenario != "solo", casualties=scenario == "survivor")
    leader = scenario != "bodyguard"
    initial = deepcopy(game.lifecycle.to_payload())
    request = shooting_request(
        game, "army-alpha:warlord" if scenario == "solo" else "attached-unit:army-alpha:target"
    )
    selected = next(
        r
        for r in weapon_rows(request)
        if str(r["weapon_profile_id"]).endswith(
            "scoped-needle-pistol:26" if leader else "hybrid-firearm:75"
        )
    )
    if scenario in ("leader", "bodyguard"):
        from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
        from warhammer40k_core.engine.faction_content.warhammer_40000_11th.space_marines import (
            army_rule,
        )

        # Opposing Oath inspects gathered groups before any Wound dice.
        state = game.lifecycle.state
        assert state is not None
        assert game.lifecycle.config is not None
        model_id = selected["model_instance_id"]
        assert isinstance(model_id, str)
        weapon = next(
            profile
            for gear in game.lifecycle.config.army_catalog.wargear
            for profile in gear.weapon_profiles
            if profile.profile_id == selected["weapon_profile_id"]
        )
        gathering = WoundGatheringContext(
            state,
            BattlePhase.SHOOTING,
            "attached-unit:army-alpha:target",
            model_id,
            "army-beta:enemy",
            weapon,
        )
        assert army_rule.oath_of_moment_wound_gathering_modifier(gathering) == 0
        owner = "army-alpha:warlord" if leader else "army-alpha:target"
        other = "army-alpha:target" if leader else "army-alpha:warlord"
        assert (
            army_rule.oath_of_moment_wound_gathering_modifier(
                replace(gathering, attacking_unit_instance_id=owner)
            )
            == 0
        )
        with pytest.raises(GameLifecycleError, match="does not own this model"):
            army_rule.oath_of_moment_wound_gathering_modifier(
                replace(gathering, attacking_unit_instance_id=other)
            )
        with pytest.raises(GameLifecycleError, match="not in the rules unit"):
            army_rule.oath_of_moment_wound_gathering_modifier(
                replace(gathering, attacker_model_instance_id="missing")
            )
    declare_shooting(game, request, [selected], ["army-beta:enemy"])
    if scenario != "solo":
        req = begin(game)
        assert req.decision_type == "select_dice_reroll"
        assert req.actor_id == A
        assert [o.option_id for o in req.options] == ["decline", "reroll:0"]
        data = body(req)

        assert data["roll_type"] == "attack_sequence.hit"
        ctx = data["attack_context"]
        assert isinstance(ctx, dict)
        assert ctx["weapon_profile_id"] == selected["weapon_profile_id"]
        source = ctx["source_payload"]
        assert isinstance(source, dict)
        assert source["source_unit_instance_id"] == "army-alpha:warlord"
        assert source["source_rule_id"] == DEMAGOGUE
        saved = deepcopy(game.lifecycle.to_payload())
        with pytest.raises(GameLifecycleError, match="does not own"):
            game.submit_viewer_option(
                viewer=ViewerContext.for_player(B),
                request_id=req.request_id,
                option_id="reroll:0",
                result_id="wrong",
            )
        assert game.lifecycle.to_payload() == saved
        game = LocalGameSession(GameLifecycle.from_payload(saved))
        assert begin(game) == req
        choose(game, req, "reroll:0" if leader else "decline")
        if scenario in ("bodyguard", "leader"):
            paid = begin(game)
            assert paid.decision_type == "use_stratagem"
            window = body(paid)["opportunity_window"]
            assert isinstance(window, dict)
            metadata = window["metadata"]
            assert isinstance(metadata, dict)
            # Declining keeps Command Re-roll available. Accepting consumes the die.
            assert (metadata["roll_id"] == data["roll_id"]) == (not leader)
        if scenario == "leader":
            for drift in ("owner", "step"):
                damaged = deepcopy(saved)
                pending = damaged["decisions"]["queue"]["pending_requests"][0]
                issued = next(
                    event["payload"]
                    for event in damaged["decisions"]["event_log"]
                    if event["event_type"] == "decision_requested"
                    and isinstance(event["payload"], dict)
                    and event["payload"]["request_id"] == req.request_id
                )
                for row in (pending, issued):
                    assert isinstance(row, dict)
                    payload = row["payload"]
                    assert isinstance(payload, dict)
                    context = payload["attack_context"]
                    assert isinstance(context, dict)
                    source_row = context["source_payload"]
                    assert isinstance(source_row, dict)
                    if drift == "owner":
                        source_row["source_unit_instance_id"] = "army-alpha:target"
                    else:
                        payload["roll_type"] = "attack_sequence.save.armour"
                with pytest.raises(GameLifecycleError, match="current source authority"):
                    GameLifecycle.from_payload(damaged)

    finish_attacks(game)
    assert not events(game, "command_points_spent")
    offers = [
        e for e in events(game, "decision_requested") if e["decision_type"] == "select_dice_reroll"
    ]
    assert len(offers) == {"solo": 0, "leader": 1, "survivor": 1, "bodyguard": 2}[scenario]
    artifact = ReplayArtifact.capture(
        artifact_id=scenario, initial_lifecycle_payload=initial, final_lifecycle=game.lifecycle
    )
    assert ReplayRunner.from_payload(artifact.to_payload()).run().reproduced_exactly


def test_primus_dead_source_removes_melee_grant() -> None:
    from tests.support.faction_batch01 import Scene, casualty_checkpoint
    from warhammer40k_core.engine.runtime_modifiers import (
        unified_attack_reroll_permission_contexts_for_unit,
    )

    game = _primus_game(attached=True)
    state = game.lifecycle.state
    assert state is not None
    units = {u.unit_instance_id: u for army in state.army_definitions for u in army.units}
    scene = Scene(game, state, units)
    registry = runtime_content_bundle(game.lifecycle).runtime_modifier_registry

    def grants() -> tuple[object, ...]:
        return unified_attack_reroll_permission_contexts_for_unit(
            state=scene.state,
            player_id=A,
            attacking_unit_instance_id="attached-unit:army-alpha:target",
            attacker_model_instance_id=units["army-alpha:target"].own_model_ids()[0],
            target_unit_instance_id="army-beta:enemy",
            source_phase=BattlePhase.FIGHT,
            attack_kind="melee",
            roll_type="attack_sequence.hit",
            registry=registry,
        )

    assert len(grants()) == 1
    casualty_checkpoint(scene, units["army-alpha:warlord"].own_model_ids())
    assert not grants()


def _lokhust_catalog(catalog: ArmyCatalog) -> ArmyCatalog:
    raw = (Path(__file__).parents[2] / "data" / "lokhust-wounds-v1008.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "a3c6d21f49cf684ca3775412ec9e20c01a5dd2b7412ac582cb09da0eda8c432b"
    )
    b = json.loads(raw)
    ability = DatasheetAbilityDescriptor.from_payload(b["ability"])
    weapon = Wargear.from_payload(b["gear"])
    sid = "lokhust-heavy-destroyers"
    d = catalog.datasheet_by_id(sid)
    (old,) = d.abilities
    heading = ability.name + " "
    assert (
        old.effect_description.split(heading)[-1].replace("VEHICLE ,", "VEHICLE,")
        == ability.effect_description
    )
    opt = Option(
        sid + ":enmitic-swap",
        d.composition[0].model_profile_id,
        (),
        (weapon.wargear_id,),
        source_ids=d.source_ids,
        effects=(
            Effect(Kind.REPLACE_WARGEAR, weapon.wargear_id, 1, 1, sid + ":stock:gauss-destructor"),
        ),
        selection_limit=Limit(sid + ":replacement", 1, 1, 1),
    )
    new = replace(
        d,
        abilities=(
            replace(old, effect_description=old.effect_description.split(" UNIT ABILITIES ")[0]),
            ability,
        ),
        wargear_options=(*d.wargear_options, opt),
    )
    return replace(
        catalog,
        datasheets=tuple(new if s == d else s for s in catalog.datasheets),
        wargear=(*catalog.wargear, weapon),
    )


def _lokhust_game(monster: bool, enmitic: bool, seed: str | int) -> LocalGameSession:
    cfg = replace(
        reactive_stock.config("skyshroud-spearhead", "lokhust"),
        private_rng_seed=fixture_private_rng_seed(seed),
    )
    catalog = _lokhust_catalog(cfg.army_catalog)
    other = cfg.army_muster_requests[1]
    mission = cfg.mission_setup
    geometry = cfg.model_geometries
    assert mission is not None
    if monster:
        b, geo, prices = stock_control()
        det = next(d for d in b.detachments if d.detachment_id == "crusher-stampede")
        tyrant = b.datasheet_by_id("hive-tyrant")
        records = tuple(w for w in b.wargear if set(w.source_ids).intersection(tyrant.source_ids))
        a = catalog
        catalog = replace(
            a,
            catalog_id="paired-v1008",
            source_package_id="paired-v1008",
            factions=(*a.factions, next(f for f in b.factions if f.faction_id == det.faction_id)),
            datasheets=(*a.datasheets, tyrant),
            wargear=(*a.wargear, *records),
            stratagems=a.stratagems
            + tuple(s for s in b.stratagems if s.stratagem_id in det.stratagem_ids),
            detachments=(*a.detachments, det),
            source_ids=tuple(sorted({*a.source_ids, *tyrant.source_ids, *det.source_ids})),
        )
        other = _priced_army(
            catalog,
            prices,
            _STOCK["tyranids"],
            det.detachment_id,
            "purge-the-foe",
            B,
            "army-beta",
            "enemy",
            "tyranids",
        )
        mission = MissionSetup.from_mission_pack(
            mission_pack=current_tournament_mission_pack(),
            mission_pool_entry_id="mission-purge-the-foe-vs-reconnaissance-layout-3",
            attacker_player_id=B,
            defender_player_id=A,
            attacker_force_disposition_id="purge-the-foe",
            defender_force_disposition_id="reconnaissance",
        )
        assert cfg.model_geometries is not None
        geometry = cfg.model_geometries + tuple(
            g for g in geo if g.model_profile_id == tyrant.model_profiles[0].model_profile_id
        )

    exchange = None
    if enmitic:
        (option,) = (
            o
            for o in catalog.datasheet_by_id("lokhust-heavy-destroyers").wargear_options
            if o.option_id == "lokhust-heavy-destroyers:enmitic-swap"
        )
        exchange = WargearSelection(
            option.option_id, option.model_profile_id, option.allowed_wargear_ids
        )
    own = _priced_army(
        catalog,
        reactive_stock.stock_control()[2],
        (("lokhust-heavy-destroyers", 50), ("overlord", 90)),
        "skyshroud-spearhead",
        "reconnaissance",
        A,
        "army-alpha",
        "target",
        "necrons",
        exchange=exchange,
    )
    cfg = replace(
        cfg,
        army_catalog=catalog,
        army_muster_requests=(own, other),
        model_geometries=geometry,
        mission_setup=mission,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
    )
    pos = {"target": Pose.at(4, 3), "warlord": Pose.at(39, 4), "enemy": Pose.at(10, 3)}
    life, _ = fight_lifecycle(
        game_id=cfg.game_id,
        alpha_unit_ids=("target", "warlord"),
        enemy_unit_ids=("enemy",),
        origins=pos,
        config=cfg,
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id=A,
        prepare_formations=True,
    )
    assert life.state is not None
    assert all(a.roster_legality_report.is_legal for a in life.state.army_definitions)
    (unit,) = [
        u
        for army in life.state.army_definitions
        for u in army.units
        if u.unit_instance_id == "army-alpha:target"
    ]
    assert set(unit.own_models[0].wargear_ids) == {
        "lokhust-heavy-destroyers:stock:close-combat-weapon",
        "lokhust-heavy-destroyers:"
        + ("v1008:enmitic-exterminator" if enmitic else "stock:gauss-destructor"),
    }
    g = LocalGameSession(life)
    if begin(g).decision_type == "start_mission_action":
        choose(g, begin(g), "continue_to_shooting")
    return g


@pytest.mark.parametrize(
    ("monster", "enmitic", "seed"),
    [(True, False, 17), (False, False, 7), (False, True, "lokhust"), (True, True, 17)],
)
def test_lokhust_wound_ones(monster: bool, enmitic: bool, seed: str | int) -> None:
    from copy import deepcopy

    from tests.support.section04_fixtures import declare_shooting
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.replay import ReplayArtifact

    game = _lokhust_game(monster, enmitic, seed)
    initial = deepcopy(game.lifecycle.to_payload())
    request = shooting_request(game, "army-alpha:target")
    (row,) = weapon_rows(request)
    profile = "lokhust-heavy-destroyers:" + (
        "v1008:enmitic-exterminator:34" if enmitic else "stock:gauss-destructor:34"
    )
    assert row["weapon_profile_id"] == profile
    declare_shooting(game, request, [row], ["army-beta:enemy"])
    eligible = monster != enmitic
    if eligible:
        pending = begin(game)
        assert pending.decision_type == "select_dice_reroll"
        game = LocalGameSession(GameLifecycle.from_payload(game.lifecycle.to_payload()))
        assert begin(game) == pending
    finish_attacks(game)
    source = "40k-app:v1008:4472f9218386f0e70310f3a2d92929fe591bfccdcf82f1faa64c286cf74c515c"
    clause = "001" if enmitic else "002"
    _assert_mandatory_ones(
        game, "attack_sequence.wound", profile, f"{source}:clause:{clause}", eligible=eligible
    )
    artifact = ReplayArtifact.capture(
        artifact_id="lokhust", initial_lifecycle_payload=initial, final_lifecycle=game.lifecycle
    )
    assert ReplayRunner.from_payload(artifact.to_payload()).run().reproduced_exactly


def _scanner_game() -> tuple[LocalGameSession, str, str]:
    from warhammer40k_core.engine.list_validation import resolve_wargear_selections
    from warhammer40k_core.engine.list_validation_errors import ListValidationError
    from warhammer40k_core.engine.unit_factory import (
        UnitFactoryError,
        model_wargear_ids_by_model_id,
    )
    from warhammer40k_core.engine.wargear_selections import WargearBearerAssignment

    raw = (Path(__file__).parents[2] / "data" / "hernkyn-scanner-v1008.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "4a2b0b28e2d900b9a9695f3085e89984ffbce61ffaddddce0fd0750c19ccd061"
    )
    data = json.loads(raw)
    cfg = replace(
        reactive_stock.config("farseekers", "scanner"), private_rng_seed=fixture_private_rng_seed(2)
    )
    catalog = cfg.army_catalog
    sheet = catalog.datasheet_by_id("hernkyn-pioneers")
    gear = Wargear.from_payload(data["gear"])
    option = replace(
        Option.from_payload(data["option"]), model_profile_id=sheet.composition[0].model_profile_id
    )
    assert option in sheet.wargear_options
    assert gear in catalog.wargear
    (ability,) = (a for a in sheet.abilities if a.source_wargear_id == gear.wargear_id)
    assert (ability.source_id,) == gear.source_ids
    assert ability.effect_description == data["ability"]
    assert ability.rule_ir_payload is not None
    selection = WargearSelection(
        option.option_id,
        option.model_profile_id,
        (gear.wargear_id,),
        1,
        (WargearBearerAssignment(gear.wargear_id, 2, 1),),
    )
    profile = option.model_profile_id
    picks = (ModelProfileSelection(profile, 3),)

    def allocate(other: WargearSelection) -> dict[str, tuple[str, ...]]:
        resolved = resolve_wargear_selections(
            catalog=catalog,
            datasheet=sheet,
            requested_selections=(selection, other),
            model_profile_selections=picks,
        )
        return model_wargear_ids_by_model_id(
            datasheet=sheet,
            model_ids_by_profile={profile: ("m1", "m2", "m3")},
            wargear_selections=resolved,
            selected_mustering_options=(),
        )

    (condition,) = option.conditions
    assert len(condition.wargear_ids) == 4
    for excluded in condition.wargear_ids:
        (alternate,) = (o for o in sheet.wargear_options if o.allowed_wargear_ids == (excluded,))
        other = WargearSelection(
            alternate.option_id, profile, (excluded,), 1, (WargearBearerAssignment(excluded, 1, 1),)
        )
        assigned = allocate(other)
        assert [excluded in assigned[m] for m in ("m1", "m2", "m3")] == [True, False, False]
        assert [gear.wargear_id in assigned[m] for m in ("m1", "m2", "m3")] == [
            False,
            True,
            False,
        ]
        with pytest.raises(UnitFactoryError, match="ineligible model"):
            allocate(replace(other, bearer_assignments=(WargearBearerAssignment(excluded, 2, 1),)))
    with pytest.raises(ListValidationError, match="limit"):
        resolve_wargear_selections(
            catalog=catalog,
            datasheet=sheet,
            model_profile_selections=picks,
            requested_selections=(
                replace(
                    selection,
                    selection_count=2,
                    bearer_assignments=(
                        WargearBearerAssignment(gear.wargear_id, 1, 1),
                        WargearBearerAssignment(gear.wargear_id, 2, 1),
                    ),
                ),
            ),
        )
    from warhammer40k_core.engine.army_mustering import muster_army
    from warhammer40k_core.engine.player_army_list import PlayerArmyListError

    def roster(cost: int, *, full: bool) -> ArmyMusterRequest:
        return _priced_army(
            catalog,
            reactive_stock.stock_control()[2],
            (("hernkyn-pioneers", cost), ("kahl", 75)),
            "farseekers",
            "reconnaissance",
            A,
            "army-alpha",
            "target",
            "leagues-of-votann",
            exchange=replace(
                selection,
                bearer_assignments=(WargearBearerAssignment(gear.wargear_id, 6 if full else 2, 1),),
            ),
            full_first_unit=full,
        )

    assert (sheet.composition[0].min_models, sheet.composition[0].max_models) == (3, 6)
    with pytest.raises(PlayerArmyListError, match="declared unit points"):
        roster(85, full=True)
    large = muster_army(
        catalog=catalog, request=roster(170, full=True), model_geometries=cfg.model_geometries
    )
    assert large.roster_legality_report.is_legal
    (pioneers,) = (u for u in large.units if u.unit_instance_id == "army-alpha:target")
    assert [gear.wargear_id in m.wargear_ids for m in pioneers.own_models] == [False] * 5 + [True]
    own = roster(85, full=False)
    cfg = replace(cfg, army_muster_requests=(own, cfg.army_muster_requests[1]))
    positions = reactive_stock.poses("farseekers", 7.0)
    life, _ = fight_lifecycle(
        game_id=cfg.game_id,
        alpha_unit_ids=("target", "warlord"),
        enemy_unit_ids=("enemy",),
        origins={k: v[0] for k, v in positions.items()},
        poses_by_unit_key=positions,
        config=cfg,
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id=A,
        prepare_formations=True,
    )
    assert life.state is not None
    assert all(a.roster_legality_report.is_legal for a in life.state.army_definitions)
    (unit,) = (
        u
        for army in life.state.army_definitions
        for u in army.units
        if u.unit_instance_id == "army-alpha:target"
    )
    assert [gear.wargear_id in m.wargear_ids for m in unit.own_models] == [False, True, False]

    return (
        LocalGameSession(life),
        unit.own_models[1].model_instance_id,
        unit.own_models[0].model_instance_id,
    )


def _assert_mandatory_ones(
    game: LocalGameSession,
    roll_type: str,
    profile: str,
    clause: str,
    *,
    eligible: bool,
    attacker: str = "army-alpha:target",
) -> None:
    ones: list[str] = []
    for roll in events(game, "dice_rolled"):
        spec = roll["spec"]
        assert isinstance(spec, dict)
        if spec["roll_type"] == roll_type and roll["values"] == [1]:
            roll_id = roll["roll_id"]
            assert isinstance(roll_id, str)
            ones.append(roll_id)
    assert ones
    offered: list[str] = []
    for event in events(game, "decision_requested"):
        if event["decision_type"] != "select_dice_reroll":
            continue
        assert event["actor_id"] == A
        options = event["options"]
        assert isinstance(options, list)
        (option,) = options
        assert isinstance(option, dict)
        assert option["option_id"] == "reroll:0"
        payload = event["payload"]
        assert isinstance(payload, dict)
        assert payload["roll_type"] == roll_type
        assert payload["current_values"] == [1]
        context = payload["attack_context"]
        assert isinstance(context, dict)
        assert context["weapon_profile_id"] == profile
        assert context["unit_instance_id"] == attacker
        if roll_type == "attack_sequence.wound":
            assert context["target_unit_instance_id"] == "army-beta:enemy"
        assert payload["source_rule_id"] == f"catalog-ir:datasheet:army-alpha:target:{clause}"
        roll_id = payload["roll_id"]
        assert isinstance(roll_id, str)
        offered.append(roll_id)
    assert offered == (ones if eligible else [])


def test_scanner() -> None:
    from copy import deepcopy

    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from tests.support.section04_fixtures import declare_shooting
    from warhammer40k_core.engine.gathered_dice_occurrence import unresolved_dice_occurrence
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.lifecycle_state_queries import active_attack_sequence_for_state
    from warhammer40k_core.engine.replay import ReplayArtifact
    from warhammer40k_core.engine.runtime_modifiers import (
        unified_attack_reroll_permission_contexts_for_unit,
    )

    game, bearer, shooter = _scanner_game()
    unit = "army-alpha:target"
    source = "40k-app:v1008:29cafbddb94aa0338316f795a68cf55c1a345cd5bd5a104666167632cd767148"
    profile = "hernkyn-pioneers:stock:magna-coil-autocannon:56"

    def grants(session: LocalGameSession, *, melee: bool = False) -> tuple[str, ...]:
        life = session.lifecycle
        assert life.state is not None
        assert life.config is not None
        gear_id = "hernkyn-pioneers:stock:" + ("plasma-knife" if melee else "magna-coil-autocannon")
        gear = next(w for w in life.config.army_catalog.wargear if w.wargear_id == gear_id)
        (weapon,) = gear.weapon_profiles
        contexts = unified_attack_reroll_permission_contexts_for_unit(
            state=life.state,
            player_id=A,
            attacking_unit_instance_id=unit,
            attacker_model_instance_id=shooter,
            target_unit_instance_id="army-beta:enemy",
            source_phase=BattlePhase.FIGHT if melee else BattlePhase.SHOOTING,
            attack_kind="melee" if melee else "ranged",
            roll_type="attack_sequence.hit",
            weapon_profile=weapon,
            registry=runtime_content_bundle(life).runtime_modifier_registry,
        )
        return tuple(c.permission.source_id for c in contexts)

    assert grants(game) == (f"catalog-ir:datasheet:{unit}:{source}:clause:001",)
    assert not grants(game, melee=True)
    lost = GameLifecycle.from_payload(deepcopy(game.lifecycle.to_payload()))
    assert lost.state is not None
    destroy_models_with_recorded_mortal_wounds(
        state=lost.state,
        decisions=lost.decision_controller,
        unit_instance_id=unit,
        model_instance_ids=(bearer,),
        application_id="scanner-loss",
        destroying_player_id=B,
    )
    assert not grants(LocalGameSession(GameLifecycle.from_payload(lost.to_payload())))
    if begin(game).decision_type == "start_mission_action":
        choose(game, begin(game), "continue_to_shooting")
    initial = deepcopy(game.lifecycle.to_payload())
    request = shooting_request(game, unit)
    rows = [
        r
        for r in weapon_rows(request)
        if r["model_instance_id"] != bearer and r["weapon_profile_id"] == profile
    ]
    assert len(rows) == 2
    declare_shooting(game, request, rows, ["army-beta:enemy"] * 2)
    pending = begin(game)
    assert pending.decision_type == "select_dice_reroll"
    game = LocalGameSession(GameLifecycle.from_payload(game.lifecycle.to_payload()))
    assert begin(game) == pending
    # The Hit request obtains the physical target from the gathered attack.
    assert game.lifecycle.state is not None
    sequence = active_attack_sequence_for_state(game.lifecycle.state)
    assert sequence is not None
    occurrence = unresolved_dice_occurrence(
        sequence=sequence, events=game.lifecycle.decision_controller.event_log.records
    )
    pool = occurrence.sequence.current_pool()
    assert pool.target_unit_instance_id == "army-beta:enemy"
    assert pool.attacker_model_instance_id in [r["model_instance_id"] for r in rows]
    finish_attacks(game)
    _assert_mandatory_ones(
        game, "attack_sequence.hit", profile, f"{source}:clause:001", eligible=True
    )
    artifact = ReplayArtifact.capture(
        artifact_id="scanner", initial_lifecycle_payload=initial, final_lifecycle=game.lifecycle
    )
    assert ReplayRunner.from_payload(artifact.to_payload()).run().reproduced_exactly


def test_hearthkyn_unit_grant_follows_attached_kahl_only() -> None:
    from copy import deepcopy

    from tests.support.section04_fixtures import declare_shooting
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.list_validation import AttachmentDeclaration
    from warhammer40k_core.engine.replay import ReplayArtifact
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    cfg = reactive_stock.config("farseekers", "panspectral")
    catalog, _, prices = reactive_stock.stock_control()
    roster = _priced_army(
        catalog,
        prices,
        (("hearthkyn-warriors", 90), ("kahl", 75)),
        "farseekers",
        "reconnaissance",
        A,
        "army-alpha",
        "target",
        "leagues-of-votann",
    )
    source = "40k-app:v1008:c92b33211e3020f7ad6511f8ac41d49ad5be5d09b1bb1b589d165b40f9d84910"
    profile = "kahl:stock:autoch-pattern-combi-bolter:26"
    positions = {
        "target": tuple(Pose.at(8.4 - i % 5 * 1.3, 2.4 + i // 5 * 1.3) for i in range(10)),
        "warlord": (Pose.at(10, 2.4),),
        "enemy": (Pose.at(20, 2.4),),
    }
    for attached, seed in ((True, 1), (False, 2)):
        own = (
            replace(roster, attachment_declarations=(AttachmentDeclaration("warlord", "target"),))
            if attached
            else roster
        )
        life, _ = fight_lifecycle(
            game_id=cfg.game_id,
            alpha_unit_ids=("target", "warlord"),
            enemy_unit_ids=("enemy",),
            origins={k: v[0] for k, v in positions.items()},
            poses_by_unit_key=positions,
            config=replace(
                cfg,
                private_rng_seed=fixture_private_rng_seed(seed),
                army_muster_requests=(own, cfg.army_muster_requests[1]),
            ),
            battle_phase=BattlePhase.SHOOTING,
            turn_player_id=A,
            prepare_formations=True,
        )
        assert life.state is not None
        assert all(a.roster_legality_report.is_legal for a in life.state.army_definitions)
        leader = "army-alpha:warlord"
        view = rules_unit_view_by_id(state=life.state, unit_instance_id=leader)
        assert len(view.alive_models()) == (11 if attached else 1)
        game = LocalGameSession(life)
        if begin(game).decision_type == "start_mission_action":
            choose(game, begin(game), "continue_to_shooting")
        initial = deepcopy(game.lifecycle.to_payload())
        request = shooting_request(game, view.unit_instance_id)
        (row,) = (r for r in weapon_rows(request) if r["weapon_profile_id"] == profile)
        model = row["model_instance_id"]
        assert isinstance(model, str)
        assert view.component_unit_id_for_model(model) == leader
        declare_shooting(game, request, [row], ["army-beta:enemy"])
        if attached:
            pending = begin(game)
            assert pending.decision_type == "select_dice_reroll"
            game = LocalGameSession(GameLifecycle.from_payload(game.lifecycle.to_payload()))
            assert begin(game) == pending
        finish_attacks(game)
        _assert_mandatory_ones(
            game,
            "attack_sequence.hit",
            profile,
            f"{source}:clause:001",
            eligible=attached,
            attacker=view.unit_instance_id,
        )
        artifact = ReplayArtifact.capture(
            artifact_id=f"hearthkyn-{seed}",
            initial_lifecycle_payload=initial,
            final_lifecycle=game.lifecycle,
        )
        assert ReplayRunner.from_payload(artifact.to_payload()).run().reproduced_exactly
