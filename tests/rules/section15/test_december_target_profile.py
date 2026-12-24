"""December defence on components and strict, independently priced Marine rosters."""

from dataclasses import replace

import pytest

from tests.phase15c_fight_order_helpers import fight_lifecycle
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
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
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
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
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
    units: list[PlayerArmyListUnit] = []
    for i, (sheet, cost) in enumerate(stock):
        composition = catalog.datasheet_by_id(sheet).composition
        selection = UnitMusterSelection(
            "warlord" if i else unit,
            sheet,
            tuple(
                ModelProfileSelection(row.model_profile_id, row.min_models) for row in composition
            ),
        )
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
    base, _, package = stock_control()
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
