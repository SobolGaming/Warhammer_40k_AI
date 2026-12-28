"""Ordinary December Butchers. One charge, one Fight offer, two authoritative outcomes."""

from dataclasses import replace

import pytest
from tests.charge_distance_helpers import select_targets
from tests.factions.world_eaters.cult_of_blood_battle_smoke import SETUP, assert_exact_replay
from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.psychic_modifier_helpers import pending_request
from tests.support.faction_batch01 import events
from tests.support.reserve_offer_authority import assert_reserve_offer_bound
from tests.support.section04_fixtures import declare_shooting, weapon_rows

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import CharacteristicValue
from warhammer40k_core.core.ruleset_descriptor import MovementMode, RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword
from warhammer40k_core.engine.army_mustering import EnhancementAssignment, WarlordSelection
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.attack_sequence_state import AttackSequence
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.effects import EffectExpirationKind
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import army_rule
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.list_validation import DetachmentSelection, UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.movement_proposals import ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.physical_engagement import current_rules_unit_is_physically_engaged
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.reserves import ReserveKind, ReserveOrigin, ReserveStatus
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules import core_deep_strike_successor as strike
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_butchers_v1008 as source,
)

A = "player-a"
B = "player-b"
HOOK = "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p3:adamantine-avalanche"
FRONT = "army-alpha:terminators"

UID = "000002629"
DET = "butchers-of-khorne"


CARD = "focused-ferocity"
REF = "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p3:focused-ferocity"
FOE = "army-beta:enemy"
PAY = "use-stratagem:" + CARD + ":target:" + FRONT
PASS = "decline_stratagem_window"


def configuration(*, contest: bool = False, veterans: bool = False) -> GameConfig:
    cat, geo = prices.roster_catalog("berzerkers", detachment_id=DET)
    (entry,) = (d for d in cat.detachments if d.detachment_id == DET)
    assert entry.rule_source_ids == (HOOK,)
    assert source.CARD in entry.source_ids
    _, card = source.source_audit().observations
    assert card.source_id == source.CARD
    assert card.app_version == "1008"
    assert (
        "At the start of the Fight phase, if a friendly TERMINATOR SQUAD unit is engaged, "
        "make a Blessings of Khorne roll and use the results to activate one Blessing of Khorne. "
        "Until the end of the phase, that Blessing of Khorne is active for friendly TERMINATOR "
        "SQUAD units in addition to any other Blessings of Khorne that are currently active."
    ) in card.operative_text
    base = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    units = {u.selection.unit_selection_id: u for u in base.units}
    lord = units["angron"]
    front = PlayerArmyListUnit(
        UnitMusterSelection(
            "terminators",
            UID,
            (
                ModelProfileSelection(UID + ":terminator-champion", 1),
                ModelProfileSelection(UID + ":chaos-terminators", 4),
            ),
        ),
        175,
    )
    a = replace(
        base,
        army_list_id="avalanche-ordinary-a",
        units=(lord, front),
        declared_total_points=525,
        detachment_selection=DetachmentSelection("world-eaters", (DET,)),
        force_disposition_id="take-and-hold",
        enhancement_assignments=(),
        attachment_declarations=(),
        dedicated_transport_manifests=(),
        provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
    )
    other = replace(lord, selection=replace(lord.selection, unit_selection_id="other"))
    forge = units["forgefiend-1"]
    enemy = replace(forge, selection=replace(forge.selection, unit_selection_id="enemy"))
    b = replace(
        a,
        army_list_id="avalanche-ordinary-b",
        units=(other, enemy),
        declared_total_points=505,
        warlord_selection=WarlordSelection(
            other.selection.model_profile_selections[0].model_profile_id,
            1,
            "other",
            "ordinary-avalanche:warlord",
        ),
    )
    if contest:
        upgrade = "sanctified-in-slaughter"
        source_id = (
            f"gw-11e-mfm-2026-12:faction:world-eaters:detachment:{DET}:enhancement:{upgrade}"
        )
        assigned = EnhancementAssignment(
            UID + ":terminator-champion", 1, upgrade, "terminators", source_id
        )
        a = replace(
            a,
            units=(lord, replace(front, declared_points=190)),
            declared_total_points=540,
            detachment_selection=DetachmentSelection("world-eaters", (DET,), (upgrade,)),
            enhancement_assignments=(assigned,),
        )
        mirror = replace(front, selection=replace(front.selection, unit_selection_id="enemy"))
        b = replace(b, units=(other, mirror), declared_total_points=525)
    elif veterans:
        upgrade = "gore-stained-veterans"
        source_id = (
            f"gw-11e-mfm-2026-12:faction:world-eaters:detachment:{DET}:enhancement:{upgrade}"
        )
        assigned = EnhancementAssignment(
            UID + ":terminator-champion", 1, upgrade, "enemy", source_id
        )
        mirror = replace(
            front,
            selection=replace(front.selection, unit_selection_id="enemy"),
            declared_points=195,
        )
        b = replace(
            b,
            units=(other, mirror),
            declared_total_points=545,
            detachment_selection=DetachmentSelection("world-eaters", (DET,), (upgrade,)),
            enhancement_assignments=(assigned,),
        )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=cat, army_list=roster, army_id=aid, player_id=pid
        )
        for roster, aid, pid in ((a, "army-alpha", A), (b, "army-beta", B))
    )
    layout = "take-and-hold-vs-take-and-hold-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        defender_player_id="player-b",
        attacker_force_disposition_id="take-and-hold",
        defender_force_disposition_id="take-and-hold",
    )
    # The shared Fight fixture is an open board, with its own geometry and no tournament terrain.
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="butchers-open",
        deployment_map_id="butchers-open",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    return GameConfig(
        game_id="butchers-fight-start",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        mission_setup=mission,
        army_catalog=cat,
        model_geometries=geo,
        army_muster_requests=requests,
        player_ids=("player-a", "player-b"),
        turn_order=(B, A),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
    )


def state_of(game: LocalGameSession) -> GameState:
    state = game.lifecycle.state
    assert state is not None
    return state


def living_squad(game: LocalGameSession) -> set[str]:
    owner = state_of(game).army_definition_for_player(A)
    assert owner is not None
    return {m.model_instance_id for m in owner.unit_by_id(FRONT).own_models if m.is_alive}


def opening(config: GameConfig, *, control: bool = False) -> LocalGameSession:
    _, card = source.source_audit().observations
    assert (
        "FOCUSED FEROCITY\nFIGHT PHASE\nTARGET\n\nThat TERMINATOR SQUAD unit.\n\n"
        "WHEN\n\nFight phase, when a friendly TERMINATOR SQUAD unit is selected to fight."
        "\n\nEFFECT\n\nYour unit\u2019s melee attacks have +1 A.\n\n1\n"
    ) in card.operative_text
    (grant,) = (c for c in config.army_catalog.stratagems if c.stratagem_id == CARD)
    assert grant.command_point_cost == 1
    assert grant.source_id == REF
    # In the separate ineligible Fight checkpoint only Angron is engaged.
    lc, _ = fight_lifecycle(
        game_id=config.game_id,
        alpha_unit_ids=("angron", "terminators"),
        enemy_unit_ids=("enemy", "other"),
        origins={},
        poses_by_unit_key={
            "angron": (Pose.at(5.5, 10) if control else Pose.at(4, 33),),
            "enemy": (Pose.at(10 if control else 7.95, 10),),
            "terminators": tuple(Pose.at(20 if control else 13.3, y) for y in (10, 12, 14, 16, 18)),
            "other": (Pose.at(38, 10),),
        },
        config=config,
        battle_phase=BattlePhase.FIGHT if control else BattlePhase.COMMAND,
        record_deployment=True,
        turn_player_id=B,
    )
    assert lc.state is not None
    assert all(a.roster_legality_report.is_legal for a in lc.state.army_definitions)
    assert not current_rules_unit_is_physically_engaged(state=lc.state, unit_instance_id=FRONT)
    assert lc.state.command_point_total(A) == 0
    assert (
        current_rules_unit_is_physically_engaged(
            state=lc.state, unit_instance_id="army-alpha:angron"
        )
        is control
    )
    return session_from_casualty_checkpoint(lc)


def choose(g: LocalGameSession, q: DecisionRequest, option: str) -> None:
    assert option in {x.option_id for x in q.options}
    st = g.submit_option(
        request_id=q.request_id, result_id=q.request_id + ":we-choice", option_id=option
    )
    assert st.status_kind is not LifecycleStatusKind.INVALID, st.message


def charge(g: LocalGameSession, q: DecisionRequest) -> None:
    requested = select_targets(g, q, (FRONT,), result_id="native-target")
    assert requested.decision_type == "submit_movement_proposal"
    board = state_of(g).battlefield_state
    assert board is not None
    (model,) = board.unit_placement_by_id(FOE).model_placements
    contact = Pose.at(13.3 - 80 / 25.4 - 1e-12, 10)
    proposal = ChargeMoveProposal(
        proposal_request_id=requested.request_id,
        proposal_kind=ProposalKind.CHARGE_MOVE,
        unit_instance_id=FOE,
        movement_phase_action="charge_move",
        movement_mode=MovementMode.CHARGE,
        charge_target_unit_instance_ids=(FRONT,),
        witness=PathWitness.for_paths(((model.model_instance_id, (model.pose, contact)),)),
    )
    r = g.submit_parameterized_payload(
        request_id=requested.request_id,
        result_id="charge-contact",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert r.status_kind is not LifecycleStatusKind.INVALID, r.message
    assert current_rules_unit_is_physically_engaged(state=state_of(g), unit_instance_id=FRONT)


def drive(g: LocalGameSession, *, shooting: bool = False) -> DecisionRequest:
    for _ in range(42):
        q = pending_request(g)
        opts = [x.option_id for x in q.options]
        if shooting and q.decision_type == "select_shooting_unit":
            return q
        if q.decision_type == "resolve_sequencing_order":
            choose(g, q, opts[0])
        elif "driven-by-ultimate-rage-aura" in opts:
            choose(g, q, "driven-by-ultimate-rage-aura")
        elif (
            q.decision_type == "select_faction_rule_battle_round_option"
            and "world_eaters:blessings:none" in opts
        ):
            choose(
                g,
                q,
                "world_eaters:blessings:" + ("none" if q.actor_id == B else "unbridled_bloodlust"),
            )
        elif q.decision_type == "select_charge_targets":
            charge(g, q)
        elif FOE in opts and state_of(g).current_battle_phase == BattlePhase.CHARGE:
            choose(g, q, FOE)
        elif PAY in opts or (
            isinstance(q.payload, dict) and q.payload.get("source_rule_id") == HOOK
        ):
            return q
        elif PASS in opts:
            choose(g, q, PASS)
        elif done := next(
            (
                x
                for x in opts
                if x
                in ("complete_movement_phase", "complete_shooting_phase", "complete_charge_phase")
            ),
            None,
        ):
            choose(g, q, done)
        elif (
            q.decision_type
            in (
                "select_movement_unit",
                "select_movement_action",
                "submit_stratagem_target_proposal",
            )
            or state_of(g).current_battle_phase == BattlePhase.FIGHT
        ):
            submit_gameplay_request(g, q)
        else:
            raise AssertionError(q.decision_type)
    raise AssertionError()


def active(game: LocalGameSession, unit: str) -> set[str]:
    return {
        x.value for x in army_rule.active_blessings_for_unit(state_of(game), unit_instance_id=unit)
    }


def stack(game: LocalGameSession, q: DecisionRequest) -> str:
    assert isinstance(q.payload, dict)
    assert q.payload["source_rule_id"] == HOOK
    assert q.actor_id == A
    assert q.payload["active_player_id"] == B
    assert q.payload["target_unit_instance_ids"] == [FRONT]
    assert len(living_squad(game)) == 5
    assert current_rules_unit_is_physically_engaged(state=state_of(game), unit_instance_id=FRONT)
    (rolled,) = events(game, "charge_roll_resolved")
    assert rolled["unit_instance_id"] == FOE
    assert rolled["maximum_distance_inches"] == 7
    assert len(events(game, "charge_move_completed")) == 1
    assert active(game, FRONT) == {"unbridled_bloodlust"}
    (receipt,) = events(game, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)
    assert receipt["source_rule_id"] == HOOK
    assert receipt["player_id"] == A
    assert receipt["bloodshed_points_spent"] == 0
    roll_id = receipt["roll_id"]
    assert isinstance(roll_id, str)
    roll = latest_roll_state(decisions=game.lifecycle.decision_controller, roll_id=roll_id)
    assert roll.current_values == (5, 2, 2, 4, 5, 5, 4, 1)
    assert roll.original_result.spec.expression.sides == 6
    # The triple five admits all recipes. The already active round choice is excluded.
    choices = {
        "martial_excellence",
        "rage_fuelled_invigoration",
        "total_carnage",
        "warp_blades",
        "decapitating_strikes",
    }
    assert {x.option_id for x in q.options} == {"world_eaters:blessings:" + key for key in choices}
    choose(game, q, "world_eaters:blessings:martial_excellence")
    assert active(game, FRONT) == {"unbridled_bloodlust", "martial_excellence"}
    assert active(game, "army-alpha:angron") == {"unbridled_bloodlust"}
    assert active(game, FOE) == set()
    (selection,) = events(game, army_rule.PHASE_BLESSING_SELECTED_EVENT)
    assert selection["roll_id"] == roll_id
    assert selection["selected_blessing_ids"] == ["martial_excellence"]
    payload = selection["persisting_effect"]
    assert isinstance(payload, dict)
    (effect,) = (
        x for x in state_of(game).persisting_effects if x.effect_id == payload["effect_id"]
    )
    assert effect.owner_player_id == A
    assert effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
    assert effect.expiration.player_id == B
    return effect.effect_id


def expiry(game: LocalGameSession, effect_id: str) -> None:
    for _ in range(16):
        req = pending_request(game)
        state = state_of(game)
        if state.current_battle_phase != BattlePhase.FIGHT:
            break
        assert any(x.effect_id == effect_id for x in state.persisting_effects)
        assert isinstance(req.payload, dict)
        assert req.payload.get("hook_id") != HOOK
        if PASS in {o.option_id for o in req.options}:
            choose(game, req, PASS)
        else:
            submit_gameplay_request(game, req)
    else:
        raise AssertionError("Expected end of Fight after the second activation")
    assert state.active_player_id == A
    assert state.battle_round == 1
    assert all(x.effect_id != effect_id for x in state.persisting_effects)
    assert active(game, FRONT) == {"unbridled_bloodlust"}
    assert len(events(game, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)) == 1
    assert len(events(game, army_rule.PHASE_BLESSING_SELECTED_EVENT)) == 1
    (end,) = (x for x in events(game, "battle_phase_completed") if x["completed_phase"] == "fight")
    assert end["next_phase"] == "command"
    assert end["active_player_id"] == A


def finish(game: LocalGameSession) -> AttackSequence:
    for _ in range(100):
        rs = events(game, "attack_sequence_completion_state_recorded")
        if len(rs) == 2:
            sequence_id = rs[-1]["sequence_id"]
            assert isinstance(sequence_id, str)
            seq = completed_attack_sequence(
                event_records=game.lifecycle.decision_controller.event_log.records,
                sequence_id=sequence_id,
            )
            assert seq.attacking_unit_instance_id == FRONT
            assert seq.source_phase == BattlePhase.FIGHT
            assert seq.attack_pools
            return seq
        assert len(rs) == 1
        req = pending_request(game)
        assert state_of(game).current_battle_phase == BattlePhase.FIGHT
        if PASS in {x.option_id for x in req.options}:
            choose(game, req, PASS)
        else:
            submit_gameplay_request(game, req)
    raise AssertionError()


def authority(game: LocalGameSession, *, paid: bool) -> None:
    sheet, _ = source.source_audit().observations
    assert sheet.app_version == "1008"
    assert "Accursed weapon\n4\n3+\n5\n-2\n1\n" in sheet.operative_text
    gains = [t for t in events(game, "command_points_gained") if t["player_id"] == A]
    assert [(t["source_kind"], t["applied_amount"]) for t in gains] == [
        ("other", 1),
        ("command_phase_start", 1),
    ]
    spends = events(game, "command_points_spent")
    assert len(spends) == int(paid)
    if paid:
        (spend,) = spends
        (use,) = state_of(game).stratagem_use_records
        assert spend["player_id"] == A
        assert spend["applied_amount"] == 1
        assert spend["source_id"] == use.use_id
        transaction = spend["transaction"]
        assert isinstance(transaction, dict)
        assert transaction["transaction_id"] == use.command_point_transaction_id


def verify(game: LocalGameSession, seq: AttackSequence, *, paid: bool) -> tuple[str, ...]:
    authority(game, paid=paid)
    uses = state_of(game).stratagem_use_records
    assert len(uses) == int(paid)
    if paid:
        (use,) = uses
        assert use.stratagem_id == CARD
        assert use.source_id == REF
        assert use.effects_resolved
        assert use.command_point_cost == 1
        assert use.command_point_transaction_id
        assert use.player_id == A
        assert use.active_player_id == B
        assert use.phase == BattlePhase.FIGHT
        assert use.targeted_unit_instance_ids == use.affected_unit_instance_ids == (FRONT,)
    assert len(seq.attack_pools) == 2
    for pool in seq.attack_pools:
        assert pool.target_unit_instance_id == FOE
        assert pool.weapon_profile_id == "000002629:accursed-weapon:standard"
        attacks = pool.weapon_profile.attack_profile
        assert attacks.source_fixed_value == (4 if paid else None)
        assert attacks.fixed_attacks == pool.attacks == 4 + int(paid)
        if paid:
            (modifier,) = attacks.modifiers
            assert modifier.operand == 1
            assert modifier.source_id == REF + ":focused-ferocity:modify_characteristic"
        else:
            assert not attacks.modifiers
        assert pool.weapon_profile.abilities.count(AbilityDescriptor.sustained_hits(1)) == 1
        assert pool.weapon_profile.keywords.count(WeaponKeyword.SUSTAINED_HITS) == 1
    attackers = tuple(x.attacker_model_instance_id for x in seq.attack_pools)
    assert len(set(attackers)) == 2
    hits = [
        r
        for r in events(game, "attack_sequence_step")
        if r["step"] == "hit" and r["sequence_id"] == seq.sequence_id
    ]
    assert len(hits) == (10 if paid else 8)
    return attackers


def test_butchers_avalanche_and_focused_ferocity() -> None:
    config = configuration()
    control = opening(config, control=True)
    request = pending_request(control)
    assert isinstance(request.payload, dict)
    assert request.payload.get("hook_id") != HOOK
    assert request.decision_type in {"select_fight_activation", "submit_movement_proposal"}
    assert not events(control, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)
    assert not events(control, army_rule.PHASE_BLESSING_SELECTED_EVENT)
    assert not active(control, FRONT)
    assert_exact_replay(control)

    scene = opening(config)
    effect_id = stack(scene, drive(scene))
    offer = drive(scene)
    assert offer.decision_type == "use_stratagem"
    assert offer.actor_id == A
    assert PAY in {x.option_id for x in offer.options}
    assert state_of(scene).command_point_total(A) == 2
    eligible = living_squad(scene)
    checkpoint = scene.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    print("offer", checkpoint["event_log_hash"])
    attackers: list[tuple[str, ...]] = []
    for paid in (True, False):
        game = LocalGameSession.from_persistence_payload(checkpoint)
        assert pending_request(game) == offer
        assert living_squad(game) == eligible
        choose(game, offer, PAY if paid else PASS)
        assert state_of(game).command_point_total(A) == 2 - int(paid)
        seq = finish(game)
        models = verify(game, seq, paid=paid)
        assert set(models) <= eligible
        attackers.append(models)
        outcome = game.to_persistence_payload()
        assert isinstance(outcome, dict)
        print("paid" if paid else "declined", outcome["event_log_hash"])
        if paid:
            expiry(game, effect_id)
        assert_exact_replay(game)
    assert attackers[0] == attackers[1]


def test_december_terminators_declare_deep_strike_once() -> None:
    sheet, _ = source.source_audit().observations
    assert sheet.source_id == source.SHEET
    assert sheet.app_version == "1008"
    assert "CORE ABILITIES\nDEEP STRIKE\nFACTION ABILITIES" in sheet.operative_text
    game = LocalGameSession()
    game.start(configuration())
    for _ in range(6):
        request = pending_request(game)
        if request.decision_type == "select_reserve_declaration" and request.actor_id == A:
            break
        choose(game, request, SETUP[request.decision_type])
    else:
        raise AssertionError("Missing squad owner's reserve declaration")
    state = state_of(game)
    owner = state.army_definition_for_player(A)
    opponent = state.army_definition_for_player(B)
    assert owner is not None
    assert opponent is not None
    squad = owner.unit_by_id(FRONT)
    assert len(living_squad(game)) == 5
    assert unit_has_deep_strike(squad)
    assert not unit_has_deep_strike(opponent.unit_by_id(FOE))
    (grant,) = (d for d in squad.datasheet_abilities if d.ability_id == strike.ABILITY_ID)
    assert grant.source_id == strike.SOURCE_ID
    assert grant.effect_description == strike.CURRENT_TEXT
    option = "declare_deep_strike:" + FRONT
    proposal = request.option_by_id(option).payload
    assert isinstance(proposal, dict)
    assert proposal["player_id"] == A
    assert proposal["unit_instance_id"] == FRONT
    sources = proposal["source_ids"]
    assert isinstance(sources, list)
    assert sheet.source_id in sources
    assert "v1008:sha256:" + sheet.capture_sha256 in sources
    assert_reserve_offer_bound(game, option)
    assert state.reserve_state_for_unit(FRONT) is None

    def reject(req: DecisionRequest, selection: str) -> None:
        before = game.to_persistence_payload()
        with pytest.raises(DecisionError, match="finite action space"):
            game.submit_option(
                request_id=req.request_id, option_id=selection, result_id="illegal-reserve"
            )
        assert pending_request(game) == req
        assert game.to_persistence_payload() == before

    reject(request, "declare_deep_strike:army-beta:other")
    choose(game, request, option)
    reserve = state_of(game).reserve_state_for_unit(FRONT)
    assert reserve is not None
    assert reserve.player_id == A
    assert reserve.reserve_kind is ReserveKind.DEEP_STRIKE
    assert reserve.reserve_origin is ReserveOrigin.DECLARE_BATTLE_FORMATIONS
    assert reserve.status is ReserveStatus.IN_RESERVES
    assert reserve.source_rule_ids == ("deep_strike",)
    assert reserve.points_contribution == 0
    (record,) = events(game, "reserve_unit_declared")
    assert record["source_decision_request_id"] == request.request_id
    assert record["component_unit_instance_ids"] == [FRONT]
    assert record["reserve_state"] == reserve.to_payload()
    follow_up = pending_request(game)
    assert follow_up.actor_id == A
    assert follow_up.decision_type == "select_reserve_declaration"
    reject(follow_up, option)
    assert_exact_replay(game)


def test_december_sanctified_in_slaughter_objective() -> None:
    squad, card = source.source_audit().observations
    assert squad.app_version == "1008"
    assert card.app_version == "1008"
    assert (
        squad.capture_sha256 == "15eef2aec189856742aa250f88a402e4762138836799b07955cd9f9be3faf4e6"
    )
    assert card.capture_sha256 == "ae70c738671dbd0be4ccbc22eb9354423d9d552b9852499ea3f34586593e1329"
    assert squad.operative_text.count('7"\n6\n2+\n3\n6+\n1\n') == 2
    assert (
        "SANCTIFIED IN SLAUGHTER (UPGRADE)\n15 pts\n\nTERMINATOR SQUAD unit only. "
        "This unit has +1 OC."
    ) in card.operative_text
    config = configuration(contest=True)
    mission = config.mission_setup
    assert mission is not None
    marker = min(
        mission.objective_markers,
        key=lambda m: (
            (m.x_inches - mission.battlefield_width_inches / 2) ** 2
            + (m.y_inches - mission.battlefield_depth_inches / 2) ** 2
        ),
    )

    def line(sign: int) -> tuple[Pose, ...]:
        return tuple(
            Pose.at(marker.x_inches + sign * dx, marker.y_inches + dy)
            for dx, dy in ((1.65, 0), (1.65, -1.75), (1.65, 1.75), (3.15, -0.875), (3.15, 0.875))
        )

    lc, _ = fight_lifecycle(
        game_id=config.game_id,
        alpha_unit_ids=("angron", "terminators"),
        enemy_unit_ids=("enemy", "other"),
        origins={},
        poses_by_unit_key={
            "angron": (Pose.at(4, 6),),
            "terminators": line(-1),
            "enemy": line(1),
            "other": (Pose.at(38, 10),),
        },
        config=config,
        battle_phase=BattlePhase.SHOOTING,
        record_deployment=True,
        turn_player_id=B,
    )
    game = session_from_casualty_checkpoint(lc)
    state = state_of(game)
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    before = len(state.objective_control_records)
    for _ in range(6):
        q = pending_request(game)
        if len(state_of(game).objective_control_records) > before:
            break
        opts = [x.option_id for x in q.options]
        print(q.decision_type, opts[:8])
        if PASS in opts:
            choose(game, q, PASS)
        else:
            choose(game, q, "complete_shooting_phase")
    record = state_of(game).objective_control_records[before]
    print(record.phase, record.timing, marker.objective_marker_id)
    assert record.phase == "shooting"
    assert record.active_player_id == B
    result = record.result_by_objective_id(marker.objective_marker_id)
    print(result.controlled_by_player_id, result.scores, len(result.contributors))
    assert result.controlled_by_player_id == A
    assert {v.player_id: v.score for v in result.scores} == {A: 10, B: 5}
    for player, unit_id, expected in ((A, FRONT, 2), (B, FOE, 1)):
        army = state_of(game).army_definition_for_player(player)
        assert army is not None
        unit = army.source_unit_by_id(unit_id)
        assert unit.datasheet_id == UID
        assert len(unit.own_models) == 5
        contributions = [c for c in result.contributors if c.player_id == player]
        assert len(contributions) == 5
        assert {c.model_instance_id for c in contributions} == {
            m.model_instance_id for m in unit.own_models
        }
        assert {c.unit_instance_id for c in contributions} == {unit_id}
        assert {c.effective_objective_control for c in contributions} == {expected}
        assert not any(c.battle_shocked for c in contributions)
    assert_exact_replay(game)
    checkpoint = game.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    print("Sanctified", record.record_id, checkpoint["event_log_hash"])


def test_december_veterans_committed_weapon_skill() -> None:
    squad, card = source.source_audit().observations
    assert squad.app_version == card.app_version == "1008"
    assert "Accursed weapon\n4\n3+\n5\n-2\n1\n" in squad.operative_text
    assert (
        "GORE-STAINED VETERANS (UPGRADE)\n20 pts\n\nTERMINATOR SQUAD unit only. "
        "This unit\u2019s melee attacks have +1 WS."
    ) in card.operative_text
    config = configuration(veterans=True)
    lc, _ = fight_lifecycle(
        game_id=config.game_id,
        alpha_unit_ids=("angron", "terminators"),
        enemy_unit_ids=("enemy", "other"),
        origins={},
        poses_by_unit_key={
            "angron": (Pose.at(4, 6),),
            "terminators": tuple(
                Pose.at(x, y) for x, y in ((17, 15), (17, 17), (15, 14), (15, 16), (15, 18))
            ),
            "enemy": tuple(
                Pose.at(x, y)
                for x, y in ((18.8, 15), (18.8, 17), (20.8, 14), (20.8, 16), (20.8, 18))
            ),
            "other": (Pose.at(38, 10),),
        },
        config=config,
        battle_phase=BattlePhase.FIGHT,
        record_deployment=True,
        turn_player_id=B,
    )
    game = session_from_casualty_checkpoint(lc)
    st = state_of(game)
    assert all(a.roster_legality_report.is_legal for a in st.army_definitions)
    reg = _runtime_content_bundle(lc).runtime_modifier_registry
    profile_id = UID + ":accursed-weapon:standard"
    lineage = "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p3:gore-stained-veterans"
    for player, attacker, target in ((A, FRONT, FOE), (B, FOE, FRONT)):
        side = st.army_definition_for_player(player)
        assert side is not None
        unit = side.source_unit_by_id(attacker)
        assert len(unit.own_models) == 5
        for model in unit.own_models:
            assert model.is_alive
            weapons = equipped_weapon_profile_instances_for_model(
                model=model, army_catalog=config.army_catalog
            )
            assert len(weapons) == 2
            for w in weapons:
                phase = (
                    BattlePhase.FIGHT
                    if w.weapon_profile.profile_id == profile_id
                    else BattlePhase.SHOOTING
                )
                effect = reg.modified_weapon_profile(
                    WeaponProfileModifierContext(
                        state=st,
                        source_phase=phase,
                        attacking_unit_instance_id=attacker,
                        attacker_model_instance_id=model.model_instance_id,
                        target_unit_instance_id=target,
                        weapon_profile=w.weapon_profile,
                    )
                )
                assert isinstance(effect.skill, CharacteristicValue)
                if player == B and phase == BattlePhase.FIGHT:
                    assert effect.skill.final == 2
                else:
                    assert effect.skill == w.weapon_profile.skill
                    assert not effect.skill_modifiers

    for _ in range(25):
        if events(game, "attack_sequence_completion_state_recorded"):
            break
        q = pending_request(game)
        if events(game, "attack_sequence_completion_state_recorded"):
            break
        opts = [x.option_id for x in q.options]
        print(q.decision_type, opts[:4])
        if PASS in opts:
            choose(game, q, PASS)
        elif "world_eaters:blessings:unbridled_bloodlust" in opts:
            choose(game, q, "world_eaters:blessings:unbridled_bloodlust")
        elif q.decision_type == "resolve_sequencing_order":
            choose(game, q, opts[0])
        else:
            submit_gameplay_request(game, q)
    (receipt,) = events(game, "attack_sequence_completion_state_recorded")
    seq_id = receipt["sequence_id"]
    assert isinstance(seq_id, str)
    seq = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records, sequence_id=seq_id
    )
    print(
        "commit",
        seq.attacking_unit_instance_id,
        [
            (p.attacker_model_instance_id, p.attacks, p.weapon_profile.skill.final)
            for p in seq.attack_pools
        ],
    )
    assert seq.attacking_unit_instance_id == FOE
    assert seq.source_phase == BattlePhase.FIGHT
    assert len({p.attacker_model_instance_id for p in seq.attack_pools}) >= 2
    for pool in seq.attack_pools:
        assert pool.target_unit_instance_id == FRONT
        assert pool.weapon_profile_id == profile_id
        assert pool.attacks == 4
        assert isinstance(pool.weapon_profile.skill, CharacteristicValue)
        assert pool.weapon_profile.skill.final == 2
        (modifier,) = pool.weapon_profile.skill_modifiers
        assert modifier.source_id == lineage
        assert modifier.modifier_id == lineage + ":weapon-profile"
        assert modifier.operand == -1
    hits = [
        r["payload"]
        for r in events(game, "attack_sequence_step")
        if r["step"] == "hit" and r["sequence_id"] == seq_id
    ]
    assert len(hits) == len(seq.attack_pools) * 4
    for hit in hits:
        assert isinstance(hit, dict)
        assert hit["target_number"] == 2
    assert_exact_replay(game)
    snap = game.to_persistence_payload()
    assert isinstance(snap, dict)
    print("Veterans", len(hits), snap["event_log_hash"])


def test_december_trophy_wounds_vehicle() -> None:
    _, card = source.source_audit().observations
    assert card.app_version == "1008"
    assert (
        "A TROPHY FOR THE THRONE\nFIGHT PHASE\nTARGET\n\nThat TERMINATOR SQUAD unit.\n\n"
        "WHEN\n\nFight phase, when a friendly TERMINATOR SQUAD unit is selected to fight."
        "\n\nEFFECT\n\nYour unit\u2019s attacks that target a MONSTER/VEHICLE unit "
        "have +1 to wound rolls.\n\n1"
    ) in card.operative_text
    game = opening(configuration())
    stack(game, drive(game))
    offer = drive(game)
    strat = "a-trophy-for-the-throne"
    src = "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p3:" + strat
    option = f"use-stratagem:{strat}:target:{FRONT}"
    assert offer.actor_id == A
    assert offer.decision_type == "use_stratagem"
    assert [o.option_id for o in offer.options if strat in o.option_id] == [option]
    assert state_of(game).command_point_total(A) == 2
    eligible = living_squad(game)
    enemy = state_of(game).army_definition_for_player(B)
    assert enemy is not None
    assert "VEHICLE" in enemy.source_unit_by_id(FOE).keywords
    choose(game, offer, option)
    assert state_of(game).command_point_total(A) == 1
    seq = finish(game)
    (use,) = state_of(game).stratagem_use_records
    assert use.stratagem_id == strat
    assert use.source_id == src
    assert use.player_id == A
    assert use.active_player_id == B
    assert use.command_point_cost == 1
    assert use.command_point_transaction_id
    assert use.targeted_unit_instance_ids == use.affected_unit_instance_ids == (FRONT,)
    assert use.effects_resolved
    assert len(seq.attack_pools) == 2
    for pool in seq.attack_pools:
        assert pool.attacker_model_instance_id in eligible
        assert pool.target_unit_instance_id == FOE
        assert pool.weapon_profile_id == UID + ":accursed-weapon:standard"
        assert pool.attacks == 4
    wounds = [
        r["payload"]
        for r in events(game, "attack_sequence_step")
        if r["step"] == "wound" and r["sequence_id"] == seq.sequence_id
    ]
    assert wounds
    for w in wounds:
        assert isinstance(w, dict)
        assert w["modifier"] == w["capped_modifier"] == 1
        raw = w["unmodified_roll"]
        assert isinstance(raw, int)
        assert w["final_roll"] == raw + 1
    print("Trophy", len(wounds), seq.sequence_id)
    assert_exact_replay(game)
    snap = game.to_persistence_payload()
    assert isinstance(snap, dict)
    print("Trophy hash", snap["event_log_hash"])


def test_december_wrath_against_forgefiend() -> None:
    _, card = source.source_audit().observations
    assert card.app_version == "1008"
    assert (
        "WRATH BEYOND REASON\nSHOOTING PHASE\nTARGET\n\nThat TERMINATOR SQUAD unit.\n\n"
        "WHEN\n\nYour opponent\u2019s Shooting Phase, when an enemy unit targets a friendly "
        "TERMINATOR SQUAD unit."
        "\n\nEFFECT\n\nRanged attacks that target your unit have -1 D until that enemy "
        "unit has attacked.\n\n2"
    ) in card.operative_text
    config = configuration()
    game = opening(config)
    request = drive(game, shooting=True)
    assert request.actor_id == B
    choose(game, request, FOE)
    choose(game, pending_request(game), "normal")
    declaration = pending_request(game)
    rows = [
        r
        for r in weapon_rows(declaration)
        if r["weapon_profile_id"] == "000002638:hades-autocannon:standard"
    ]
    assert len(rows) == 2
    assert rows[0]["weapon_instance_id"] != rows[1]["weapon_instance_id"]
    (profile,) = (
        p
        for w in config.army_catalog.wargear
        for p in w.weapon_profiles
        if p.profile_id == rows[0]["weapon_profile_id"]
    )
    base = profile.damage_profile.fixed_damage
    assert base is not None
    assert base > 1
    declare_shooting(game, declaration, rows[:1], [FRONT])
    offer = pending_request(game)
    card_id = "wrath-beyond-reason"
    rule = "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p3:" + card_id
    option = f"use-stratagem:{card_id}:target:{FRONT}"
    assert offer.actor_id == A
    assert [o.option_id for o in offer.options if card_id in o.option_id] == [option]
    assert state_of(game).command_point_total(A) == 2
    choose(game, offer, option)
    assert state_of(game).command_point_total(A) == 0
    assert any(e.source_rule_id == rule for e in state_of(game).persisting_effects)
    for _ in range(80):
        q = pending_request(game)
        if events(game, "attack_sequence_completion_state_recorded"):
            break
        opts = {o.option_id for o in q.options}
        decline = next(
            (x for x in (PASS, "decline", "keep", "keep_all_modifiers") if x in opts), None
        )
        if decline is not None:
            choose(game, q, decline)
        else:
            submit_gameplay_request(game, q)
    (receipt,) = events(game, "attack_sequence_completion_state_recorded")
    (use,) = state_of(game).stratagem_use_records
    assert use.player_id == A
    assert use.active_player_id == B
    assert use.source_id == rule
    assert use.command_point_cost == 2
    assert use.command_point_transaction_id
    assert use.targeted_unit_instance_ids == (FRONT,)
    damage: list[int] = []
    for step in events(game, "attack_sequence_step"):
        if step["step"] != "damage":
            continue
        assert step["sequence_id"] == receipt["sequence_id"]
        body = step["payload"]
        assert isinstance(body, dict)
        hit = body["damage_application"]
        if hit is None:
            continue
        assert isinstance(hit, dict)
        assert hit["target_unit_instance_id"] == FRONT
        amount = hit["requested_damage"]
        assert type(amount) is int
        damage.append(amount)
    print("Wrath", base, damage)
    assert damage
    assert all(x == base - 1 for x in damage)
    assert all(e.source_rule_id != rule for e in state_of(game).persisting_effects)
    assert_exact_replay(game)
    snap = game.to_persistence_payload()
    assert isinstance(snap, dict)
    print("Wrath hash", snap["event_log_hash"])
