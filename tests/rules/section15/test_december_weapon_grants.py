"""B329 selected-unit windows, native declarations and source identity."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.faction_batch01 import Scene, events
from tests.support.faction_batch01_fight import fight_to_end
from tests.support.section04_fixtures import choose, finish_attacks, weapon_rows
from tests.support.section09_fixtures import propose as advance
from tests.support.section10_fixtures import assert_valid, submit
from tests.support.section11_fixtures import propose, targets, witness
from tests.support.section12_fixtures import begin, decline_moves, select_fight
from tests.support.selected_target_defence import A, B
from tests.support.weapon_grant_stock import STOCK, session, stock_control
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
)
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.weapon_grants_v1008 import (
    contributions_for_catalog,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_weapon_ability_granted_profile
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.rule_ir import parameter_payload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.weapon_grants_v1008 import (
    WeaponGrant,
    grants,
)

UNIT = "army-alpha:target"
ENEMY = "army-beta:enemy"
CASES = [
    pytest.param(p, BattlePhase(tag), id=f"{p.detachment}-{tag}")
    for p in grants()
    for tag in p.phases
]


def _advance(game: LocalGameSession) -> None:
    state = game.lifecycle.state
    assert state is not None
    choose(game, begin(game), UNIT)
    choose(game, begin(game), "advance")
    unit = rules_unit_view_by_id(state=state, unit_instance_id=UNIT).components[0].unit
    assert_valid(advance(game, begin(game), unit, (Pose.at(11, 2.4),)))
    choose(game, begin(game), "army-alpha:warlord")
    choose(game, begin(game), "remain_stationary")


def _charge(game: LocalGameSession) -> None:
    state = game.lifecycle.state
    assert state is not None
    choose(game, begin(game), UNIT)
    choose(game, begin(game), "decline_stratagem_window")
    targets(game, (ENEMY,))
    assert_valid(propose(game, UNIT, (ENEMY,), witness(state, UNIT, 5.8)))


def _select(
    game: LocalGameSession, p: WeaponGrant, phase: BattlePhase, unit: str = UNIT
) -> DecisionRequest:
    r = decline_moves(game)
    if r.decision_type == "use_stratagem":
        assert not any(p.card.stratagem_id in o.option_id for o in r.options)
        choose(game, r, "decline_stratagem_window")
        r = begin(game)
    if r.decision_type == "start_mission_action":
        choose(game, r, "continue_to_shooting")
        r = begin(game)
    if phase is BattlePhase.FIGHT:
        select_fight(game, unit)
        window = begin(game)
        if window.decision_type == "submit_stratagem_target_proposal":
            assert_valid(
                game.submit_parameterized_payload(
                    request_id=window.request_id,
                    result_id="decline-epic",
                    payload=stratagem_decline_payload(),
                )
            )
    else:
        assert r.decision_type == "select_shooting_unit", r.decision_type
        choose(game, r, unit)
    return decline_moves(game)


def _profiles(game: LocalGameSession, p: WeaponGrant, phase: BattlePhase) -> None:
    state = game.lifecycle.state
    assert state is not None
    (effect,) = [
        e
        for e in state.persisting_effects_for_unit(UNIT)
        if isinstance(e.effect_payload, dict)
        and e.effect_payload.get("source_id") == p.card.source_id
    ]
    assert effect.expiration == EffectExpiration.end_phase(battle_round=1, phase=phase, player_id=A)
    registry = runtime_content_bundle(game.lifecycle).runtime_modifier_registry
    model = rules_unit_view_by_id(state=state, unit_instance_id=UNIT).alive_models()[0]
    catalog, _, _ = stock_control()
    sheet = catalog.datasheet_by_id(STOCK[p.detachment][0][0])
    stock = {wid for slot in sheet.wargear_options for wid in slot.default_wargear_ids}
    changed = 0
    for gear in catalog.wargear:
        if gear.wargear_id not in stock:
            continue
        for profile in gear.weapon_profiles:
            context = WeaponProfileModifierContext(
                state, phase, UNIT, model.model_instance_id, ENEMY, profile
            )
            actual = registry.modified_weapon_profile(context)
            if (phase is BattlePhase.FIGHT) != (
                profile.range_profile.kind is RangeProfileKind.MELEE
            ):
                assert actual == profile
                continue
            changed += 1
            assert p.keyword in actual.keywords
            if p.keyword is WeaponKeyword.SUSTAINED_HITS:
                assert AbilityDescriptor.sustained_hits(1) in actual.abilities
            assert (
                sum(s.source_id.startswith(p.card.source_id) for s in actual.ability_sources) == 1
            )
            assert (
                registry.modified_weapon_profile(replace(context, weapon_profile=actual)) == actual
            )
    assert changed


@pytest.mark.parametrize(("p", "phase"), CASES)
def test_stock_grant(p: WeaponGrant, phase: BattlePhase) -> None:
    assault = p.keyword is WeaponKeyword.ASSAULT
    start = BattlePhase.MOVEMENT if assault else BattlePhase.CHARGE if p.charged else phase
    game = session(p.detachment, start)
    if assault:
        _advance(game)
    if p.charged:
        _charge(game)
    request = _select(game, p, phase)
    option = f"use-stratagem:{p.card.stratagem_id}:target:{UNIT}"
    assert request.actor_id == A
    assert [o.option_id for o in request.options if p.card.stratagem_id in o.option_id] == [option]
    saved = game.to_persistence_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        game.submit_option(
            request_id=request.request_id,
            result_id="wrong-target",
            option_id=option.replace(UNIT, ENEMY),
        )
    assert game.to_persistence_payload() == saved
    declined = LocalGameSession.from_persistence_payload(saved)
    choose(declined, begin(declined), "decline_stratagem_window")
    assert not events(declined, "command_points_spent")
    if assault:
        assert events(declined, "shooting_selection_ended_without_attacks")
        assert UNIT not in {o.option_id for o in begin(declined).options}
        assert (
            ReplayRunner.from_payload(declined.replay_artifact(artifact_id="declined"))
            .run()
            .reproduced_exactly
        )
    game = LocalGameSession.from_persistence_payload(saved)
    assert begin(game) == request
    choose(game, request, option)
    (spend,) = events(game, "command_points_spent")
    assert spend["applied_amount"] == 1
    (used,) = events(game, "stratagem_used")
    assert used["source_id"] == p.card.source_id
    game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
    _profiles(game, p, phase)
    if phase is BattlePhase.SHOOTING:
        mode = "assault" if assault else "normal"
        choose(game, begin(game), mode)
        request = begin(game)
        assert_valid(submit(game, [weapon_rows(request)[0]], [ENEMY], mode))
    else:
        assert decline_moves(game).decision_type == "submit_melee_declaration"
        state = game.lifecycle.state
        assert state is not None
        units = {
            unit.unit_instance_id: unit for army in state.army_definitions for unit in army.units
        }
        fight_to_end(Scene(game, state, units))
        assert state.current_battle_phase is not BattlePhase.FIGHT
    finish_attacks(game)
    state = game.lifecycle.state
    assert state is not None
    if phase is BattlePhase.SHOOTING and state.current_battle_phase is phase:
        r = begin(game)
        if r.decision_type == "select_shooting_unit":
            choose(game, r, "complete_shooting_phase")
    assert state.current_battle_phase is not phase
    assert not any(
        isinstance(e.effect_payload, dict) and e.effect_payload.get("source_id") == p.card.source_id
        for e in state.persisting_effects
    )
    assert events(game, "attack_sequence_step")
    assert len(events(game, "command_points_spent")) == 1
    assert (
        ReplayRunner.from_payload(game.replay_artifact(artifact_id=p.detachment))
        .run()
        .reproduced_exactly
    )


def test_source_inventory() -> None:
    root = Path("data/source_audits/december_v1008")
    holds = json.loads((root / "holds.json").read_bytes())
    expected = {k: v for k, v in holds.items() if v["rank"] == 3}
    cards = grants()
    assert len(cards) == len(expected) == 11
    assert len({p.owner for p in cards}) == 8
    assert len({p.card.stratagem_id for p in cards}) == 11
    assert sum(len(p.views) for p in cards) == 34
    assert sum(len(p.card.timing_tags) for p in cards) == 14
    for p in cards:
        row = expected[p.key]
        assert row["owner"] == f"{p.owner}/detachments/{p.detachment}"
        assert row["source"]["sha256"] == p.sha256
        assert row["page_sha256"] == p.page_sha256
        assert p.card.command_point_cost == 1
        assert p.name == row["card"].splitlines()[0]


def test_catalog_routing_and_timing() -> None:
    base, _, _ = stock_control()
    occurrences = json.loads(
        Path("data/source_audits/december_v1008/occurrences.json").read_bytes()
    )
    routes = json.loads(Path("data/source_audits/december_v1008/routes.json").read_bytes())
    for p in grants():
        owner = next(d for d in base.detachments if d.detachment_id == p.detachment)
        assert not contributions_for_catalog(base, ())
        for view, key, batch, _, index, start, end in p.captures:
            route = routes[f"{view}/detachments/{p.detachment}"]
            assert (route["batch_filename"], route["card_index"]) == (batch, index)
            assert (occurrences[key]["start_node"], occurrences[key]["end_node_exclusive"]) == (
                start,
                end,
            )
            faction = replace(
                base.faction_by_id(p.owner),
                faction_id=view,
                name=view,
                source_ids=(f"faction-app:{view}",),
            )
            det = replace(owner, faction_id=view, detachment_id=f"{view}:{p.detachment}")
            catalog = replace(
                base,
                factions=(faction, *(f for f in base.factions if f.faction_id != view)),
                detachments=(det,),
                stratagems=(p.card,),
            )
            (binding,) = contributions_for_catalog(catalog, (det.detachment_id,))
            assert len(binding.stratagem_records) == len(p.phases)
            for record in binding.stratagem_records:
                definition = record.definition
                assert record.detachment_id == det.detachment_id
                assert definition.source_id == p.card.source_id
                assert definition.stratagem_id == p.card.stratagem_id
                phase = definition.timing.phase
                assert phase is not None
                assert phase.value in p.phases
                assert isinstance(definition.effect_payload, dict)
                assert definition.effect_payload["requires_own_turn"] is (
                    phase is BattlePhase.SHOOTING
                )
                assert definition.timing.trigger_kind is (
                    TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_SHOOT
                    if phase is BattlePhase.SHOOTING
                    else TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT
                )
        drift = replace(owner, source_ids=("wrong:parent",))
        with pytest.raises(GameLifecycleError, match="source binding drifted"):
            contributions_for_catalog(replace(base, detachments=(drift,)), (drift.detachment_id,))


@pytest.mark.parametrize(
    ("det", "phase", "unit", "cp"),
    [
        ("immaterial-interdiction", BattlePhase.FIGHT, UNIT, 1),
        ("gravis-linebreaker-force", BattlePhase.SHOOTING, UNIT, 0),
        ("farseekers", BattlePhase.SHOOTING, "army-alpha:warlord", 1),
        ("argent-assault", BattlePhase.SHOOTING, UNIT, 1),
        ("shoota-boyz", BattlePhase.FIGHT, UNIT, 1),
    ],
)
def test_ineligible_selection(det: str, phase: BattlePhase, unit: str, cp: int) -> None:
    game = session(det, phase, cp=cp)
    p = next(p for p in grants() if p.detachment == det)
    r = _select(game, p, phase, unit)
    assert r.decision_type in {"submit_melee_declaration", "select_shooting_type"}
    assert not events(game, "command_points_spent")
    assert not events(game, "stratagem_used")


def test_unaffordable_assault_does_not_unlock_selection() -> None:
    game = session("grav-assault-force", BattlePhase.MOVEMENT, cp=0)
    _advance(game)
    r = begin(game)
    if r.decision_type == "start_mission_action":
        choose(game, r, "continue_to_shooting")
        r = begin(game)
    assert r.decision_type == "select_shooting_unit"
    assert UNIT not in {o.option_id for o in r.options}
    assert not events(game, "command_points_spent")


def test_granted_and_printed_abilities_share_one_descriptor() -> None:
    catalog, _, _ = stock_control()
    for detachment, phase in (
        ("gravis-linebreaker-force", "shooting"),
        ("medusas-wrath", "fight"),
        ("argent-assault", "fight"),
        ("grav-assault-force", "shooting"),
    ):
        card = next(p for p in grants() if p.detachment == detachment)
        profile = next(
            w
            for gear in catalog.wargear
            for w in gear.weapon_profiles
            if card.keyword in w.keywords
            and (w.range_profile.kind is RangeProfileKind.MELEE) == (phase == "fight")
        )
        rule = card.rule(phase)
        granted = rule_ir_weapon_ability_granted_profile(
            parameters=parameter_payload(rule.clauses[0].effects[0].parameters),
            profile=profile,
            source_id=rule.source_id,
            source_instance_id=rule.rule_id,
        )
        if card.keyword is WeaponKeyword.LETHAL_HITS:
            # Big Shoota's printed Lethal Hits excludes Monsters and Vehicles.
            # A second unconditional source must preserve that distinct gate.
            assert {a.ability_id for a in granted.abilities} == {
                "lethal-hits:non-monster/vehicle",
                "lethal-hits",
                "rapid-fire:2",
            }
        else:
            assert granted.abilities == profile.abilities
        assert granted.keywords.count(card.keyword) == 1
        assert sum(s.source_id == rule.source_id for s in granted.ability_sources) == 1


def test_fight_grant_on_opposing_turn() -> None:
    det = "gravis-siege-force"
    p = next(p for p in grants() if p.detachment == det)
    game = session(det, BattlePhase.FIGHT, turn_player_id=B)
    state = game.lifecycle.state
    assert state is not None
    units = {u.unit_instance_id: u for army in state.army_definitions for u in army.units}
    offers: list[tuple[LocalGameSession, str]] = []

    def observe(scene: Scene, request: DecisionRequest) -> None:
        if request.decision_type == "use_stratagem":
            for o in request.options:
                if p.card.stratagem_id in o.option_id:
                    assert request.actor_id == A
                    offers.append(
                        (
                            LocalGameSession.from_persistence_payload(
                                scene.session.to_persistence_payload()
                            ),
                            o.option_id,
                        )
                    )

    fight_to_end(Scene(game, state, units), checkpoint=observe)
    assert not events(game, "command_points_spent")
    (offer,) = offers
    game, option = offer
    assert option == f"use-stratagem:{p.card.stratagem_id}:target:{UNIT}"
    choose(game, begin(game), option)
    state = game.lifecycle.state
    assert state is not None
    units = {u.unit_instance_id: u for army in state.army_definitions for u in army.units}
    fight_to_end(Scene(game, state, units))
    (used,) = events(game, "stratagem_used")
    assert used["source_id"] == p.card.source_id
    (spend,) = events(game, "command_points_spent")
    assert spend["applied_amount"] == 1
    assert not any(
        isinstance(e.effect_payload, dict) and e.effect_payload.get("source_id") == p.card.source_id
        for e in state.persisting_effects
    )
    assert state.current_battle_phase is not BattlePhase.FIGHT
    assert (
        ReplayRunner.from_payload(game.replay_artifact(artifact_id="other-turn"))
        .run()
        .reproduced_exactly
    )
