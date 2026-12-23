"""December foot Prince innate 2+ reaction and distinct paid Peerless grant."""

from dataclasses import replace

import pytest

from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.support.faction_batch01 import events
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.damage_allocation import (
    DECLINE_DESTRUCTION_REACTION_OPTION_ID,
)
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.destruction_reaction_kind import DestructionReactionKind
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.model_attack_history import model_has_attacked_this_phase
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    ec_additional_v1008 as additional,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)

A, B = "player-a", "player-b"
PRINCE, RIVAL = "army-alpha:prince", "army-beta:enemy"
SHEET = "000004086"
RULE = "gw-11e-emperors-children-daemon-prince-of-slaanesh-datasheet-2026-08:datasheet:000004086:5"


def _duel(seed: str, *, fought: bool, peerless: bool = False) -> tuple[LocalGameSession, str, str]:
    catalog, geometry = prices.roster_catalog("court-of-slaughter")
    disposition = "priority-assets" if peerless else "purge-the-foe"
    if peerless:
        catalog = additional.detachment_catalog(catalog)
    (observation,) = (
        item
        for item in prices.source_audit().observations
        if item.source_id == "faction-app:emperors-children:datasheet:daemon-prince-of-slaanesh"
    )
    assert observation.app_version == "1008"
    (ability,) = (
        a
        for a in catalog.datasheet_by_id(SHEET).abilities
        if a.ability_id == SHEET + ":ecstatic-death"
    )
    assert ability.source_id == (
        "data-package:core-v2:court-of-slaughter-anvanth-bridge:2026-08:Datasheets_abilities:000004086:5"
    )
    assert ability.effect_description == (
        "If this model is destroyed by a melee attack, if it has not fought this phase, roll one "
        "D6: on a 2+, do not remove it from play. This model can fight after the attacking unit "
        "has finished making its attacks, and is then removed from play."
    )
    assert ability.effect_description in observation.operative_text
    base = player_army_list_from_json_bytes(prices.roster_bytes("court-of-slaughter"))
    assert base.warlord_selection is not None
    requests: list[ArmyMusterRequest] = []
    for player, army, key in ((A, "army-alpha", "prince"), (B, "army-beta", "enemy")):
        # Lucius has native Fights First. In the mirror the active Prince fights first.
        lucius = player == B and not fought
        sheet, points = ("000004083", 130) if lucius else (SHEET, 165)
        (entry,) = (u for u in base.units if u.selection.datasheet_id == sheet)
        selection = replace(entry.selection, unit_selection_id=key)
        solo = replace(
            base,
            army_list_id="ecstatic-" + key,
            detachment_selection=replace(
                base.detachment_selection,
                detachment_ids=(additional.PEERLESS if peerless else "court-of-the-phoenician",),
                enhancement_ids=(),
            ),
            force_disposition_id=disposition,
            declared_total_points=points,
            units=(replace(entry, selection=selection, declared_points=points),),
            attachment_declarations=(),
            enhancement_assignments=(),
            warlord_selection=replace(
                base.warlord_selection,
                unit_selection_id=key,
                model_profile_id=selection.model_profile_selections[0].model_profile_id,
                source_id=f"player-army-list:ecstatic-{key}:warlord",
            ),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_list=solo,
                army_id=army,
                player_id=player,
                points_source_package=prices.source_package(),
            )
        )
    layout = f"{disposition}-vs-{disposition}-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id=disposition,
        defender_force_disposition_id=disposition,
    )
    config = GameConfig(
        game_id="december-ecstatic",
        private_rng_seed=seed * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="ec-v1008"
        ),
        mission_setup=replace(
            mission,
            battlefield_layout_id=None,
            terrain_layout_id="ecstatic-open",
            deployment_map_id="ecstatic-open",
            terrain_features=(),
            terrain_areas=(),
            objective_terrain_areas=(),
        ),
        army_catalog=catalog,
        model_geometries=geometry,
        army_muster_requests=tuple(requests),
        player_ids=(A, B),
        turn_order=(A, B),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
    )
    life, units = fight_lifecycle(
        game_id=config.game_id,
        alpha_unit_ids=("prince",),
        enemy_unit_ids=("enemy",),
        origins={"prince": Pose.at(10, 12), "enemy": Pose.at(12.8, 12)},
        config=config,
        battle_phase=BattlePhase.SHOOTING,
        record_deployment=True,
        turn_player_id=A,
    )
    state = life.state
    assert state is not None
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    (model,) = units["prince"].own_models
    bearer = model.model_instance_id
    # A constructed nonlethal wound boundary. All subsequent attacks and dice are native.
    decisions = life.decision_controller
    damage = apply_direct_mortal_wounds_to_unit(
        state=state,
        decisions=decisions,
        application_id="fixture:ecstatic-prior-wounds",
        source_rule_id="fixture:ecstatic-prior-wounds:source",
        source_context={"source_kind": "fixture_preexisting_damage"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=B,
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.SHOOTING,
            source_step="fixture_preexisting_damage",
        ),
        target_unit_instance_id=PRINCE,
        mortal_wounds=model.current_wounds - 1,
        dice_manager=DiceRollManager(state.private_rng_seed, event_log=decisions.event_log),
        defender_player_id=A,
    )
    assert sum(row.wounds_lost for row in damage.applications) == model.current_wounds - 1
    assert {row.model_instance_id for row in damage.applications} == {bearer}
    assert damage.applications[-1].final_wounds_remaining == 1
    assert not any(row.destroyed for row in damage.applications)
    if peerless:
        assert state.command_point_total(A) == 0
        state.gain_command_points(
            player_id=A,
            amount=2,
            source_id="fixture:ecstatic-starting-cp",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )
        assert state.command_point_total(A) == 2
    game = session_from_casualty_checkpoint(life)
    sources = state.destruction_reaction_sources_for_model(model_instance_id=bearer)
    assert len(sources) == 2
    assert {s.reaction_kind for s in sources} == {
        DestructionReactionKind.FIGHT_ON_DEATH,
        DestructionReactionKind.DEADLY_DEMISE,
    }
    (source,) = (s for s in sources if s.reaction_kind is DestructionReactionKind.FIGHT_ON_DEATH)
    assert source.source_rule_id == RULE
    assert source.optional
    descriptor = source.payload
    assert isinstance(descriptor, dict)
    assert descriptor["model_instance_id"] == bearer
    assert descriptor["unit_instance_id"] == PRINCE
    assert descriptor["requires_destroyed_by_melee_attack"] is True
    assert descriptor["requires_not_fought_this_phase"] is True
    assert descriptor["trigger_roll_threshold"] == 2
    assert descriptor["trigger_roll_type"] == "emperors_children_ecstatic_death"
    return game, bearer, source.source_id


def _restore(game: LocalGameSession) -> LocalGameSession:
    checkpoint = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    return restored


def _submit(game: LocalGameSession, request: DecisionRequest) -> None:
    kind = request.decision_type
    assert kind != "select_destruction_reaction"
    if kind == "select_shooting_unit":
        assert request.actor_id == A
        choice = (
            "complete_shooting_phase" if events(game, "shooting_declaration_accepted") else PRINCE
        )
    elif kind == "select_shooting_unit_grant":
        choice = "decline_shooting_unit_grant"
    elif kind == "select_shooting_type":
        assert [o.option_id for o in request.options] == ["close_quarters"]
        choice = "close_quarters"
    elif kind == "submit_shooting_declaration":
        rows = weapon_rows(request)
        assert [r["weapon_profile_id"] for r in rows] == [SHEET + ":infernal-cannon:standard"]
        status = submit(game, rows, [RIVAL], "close_quarters")
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
        return
    elif kind == "select_charging_unit":
        choice = "complete_charge_phase"
    elif kind == "select_fight_activation":
        (offered,) = request.options
        choice = offered.option_id
    elif kind == "use_stratagem":
        choice = "decline_stratagem_window"
    else:
        submit_fixture_request(game, request)
        return
    assert choice in {o.option_id for o in request.options}, (
        kind,
        choice,
        request.options,
    )
    status = game.submit_option(
        request_id=request.request_id,
        option_id=choice,
        result_id=request.request_id + ":ecstatic",
    )
    assert status.status_kind not in (
        LifecycleStatusKind.INVALID,
        LifecycleStatusKind.UNSUPPORTED,
    )


@pytest.mark.parametrize(
    ("seed", "outcome"),
    [("04", "retain"), ("0d", "fail"), ("01", "fought"), ("01", "decline-purchase")],
)
def test_foot_prince_ecstatic_death_after_real_attacks(seed: str, outcome: str) -> None:
    fought = outcome == "fought"
    peerless = outcome == "decline-purchase"
    retain = outcome == "retain" or peerless
    card = additional.DEATH_ECSTASY
    offer = f"use-stratagem:{card.key}:target:{PRINCE}"
    declined = False
    game, bearer, source_id = _duel(seed, fought=fought, peerless=peerless)
    assert game.decision_record_count() == 0
    state = game.lifecycle.state
    assert state is not None
    enemy = state.army_definition_for_player(B)
    assert enemy is not None
    (rival_id,) = enemy.source_unit_by_id(RIVAL).own_model_ids()
    used = False
    for _ in range(96):
        request = pending_request(game)
        state = game.lifecycle.state
        assert state is not None
        assert state.battlefield_state is not None
        rival_finished = any(
            event["attacking_unit_instance_id"] == RIVAL
            for event in events(game, "attack_sequence_completed")
        )
        if bearer in state.battlefield_state.removed_model_ids and rival_finished:
            break
        if rival_finished and not used:
            assert events(game, "fight_on_death_retention_trigger_resolved"), "No lethal attack"
        assert state.battle_round == 1
        assert state.active_player_id == A
        kind = request.decision_type
        if offer in {o.option_id for o in request.options}:
            assert peerless
            assert not declined
            assert kind == "use_stratagem"
            assert request.actor_id == A
            assert state.current_battle_phase is BattlePhase.FIGHT
            assert state.command_point_total(A) == card.command_point_cost == 2
            assert not events(game, "fight_on_death_retention_trigger_resolved")
            game = _restore(game)
            assert game.lifecycle.pending_decision_request() == request
            # Use the same result ID convention as the paid test.
            assert "decline_stratagem_window" in {o.option_id for o in request.options}
            status = game.submit_option(
                request_id=request.request_id,
                option_id="decline_stratagem_window",
                result_id=request.request_id + ":paid",
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            declined = True
            continue
        if kind == "select_destruction_reaction":
            assert declined is peerless
            if peerless:
                assert state.command_point_total(A) == 2
                assert not state.stratagem_use_records
            assert request.actor_id == A
            assert not used
            assert retain
            assert {o.option_id for o in request.options} == {
                DECLINE_DESTRUCTION_REACTION_OPTION_ID,
                source_id,
            }
            assert state.battlefield_state.model_placement_or_none(bearer) is not None
            assert not events(game, "fight_on_death_retention_selected")
            game = _restore(game)
            assert game.lifecycle.pending_decision_request() == request
            choice = source_id
            used = True
            status = game.submit_option(
                request_id=request.request_id,
                option_id=choice,
                result_id=request.request_id + ":ecstatic",
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            continue
        if kind == "select_fight_activation":
            (option,) = request.options
            if used:
                assert rival_finished
                assert request.actor_id == A
                assert PRINCE in option.option_id
        _submit(game, request)
    else:
        pytest.fail("The Prince was not removed after the genuine melee sequence")

    assert declined is peerless
    if peerless:
        assert not events(game, "command_points_spent")
        assert not events(game, "stratagem_used")
    records = game.lifecycle.decision_controller.event_log.records
    (trigger,) = (
        event
        for event in events(game, "fight_on_death_retention_trigger_resolved")
        if event["model_instance_id"] == bearer
    )
    assert trigger["target_unit_instance_id"] == PRINCE
    provenance = trigger["destruction_provenance"]
    assert isinstance(provenance, dict)
    assert provenance["destruction_source_kind"] == "attack"
    assert provenance["attack_kind"] == "melee"
    source = trigger["source"]
    assert isinstance(source, dict)
    assert source["source_id"] == source_id
    assert source["source_rule_id"] == RULE
    assert trigger["applicable"] is (not fought)
    assert trigger["triggered"] is used is retain
    roll = trigger["trigger_roll"]
    if fought:
        assert roll is None
    else:
        assert isinstance(roll, dict)
        total = roll["current_total"]
        assert type(total) is int
        if peerless:
            assert 2 <= total <= 6
        else:
            assert total == (2 if retain else 1)
        original = roll["original_result"]
        assert isinstance(original, dict)
        spec = original["spec"]
        assert isinstance(spec, dict)
        assert spec["roll_type"] == "emperors_children_ecstatic_death"
    (index,) = (
        i
        for i, event in enumerate(records)
        if event.event_type == "fight_on_death_retention_trigger_resolved"
        and event.payload == trigger
    )
    for phase, expected in (("shooting", True), ("fight", fought)):
        assert (
            model_has_attacked_this_phase(
                event_records=records[:index],
                model_instance_id=bearer,
                battle_round=1,
                active_player_id=A,
                phase=phase,
                attack_phase=phase,
            )
            is expected
        )
    (rival_end,) = (
        i
        for i, e in enumerate(records)
        if e.event_type == "attack_sequence_completed"
        and isinstance(e.payload, dict)
        and e.payload["attacking_unit_instance_id"] == RIVAL
    )
    assert index < rival_end
    assert model_has_attacked_this_phase(
        event_records=records,
        model_instance_id=rival_id,
        battle_round=1,
        active_player_id=A,
        phase="fight",
        attack_phase="fight",
    )
    if retain:
        (selection,) = events(game, "fight_on_death_retention_selected")
        assert selection["selected_source_id"] == source_id
        assert selection["model_instance_id"] == bearer
        assert selection["cause_id"] == trigger["cause_id"]
        (activation, completion) = (
            (i, e.event_type)
            for i, e in enumerate(records)
            if e.event_type in {"fight_activation_selected", "unit_has_fought"}
            and isinstance(e.payload, dict)
            and isinstance(pick := e.payload["activation_selection"], dict)
            and pick["player_id"] == A
            and pick["unit_instance_id"] == PRINCE
        )
        assert activation[1] == "fight_activation_selected"
        assert completion[1] == "unit_has_fought"
        (cleanup,) = (
            i
            for i, e in enumerate(records)
            if e.event_type == "fight_on_death_destruction_completed"
        )
        assert rival_end < activation[0] < completion[0] < cleanup
        assert model_has_attacked_this_phase(
            event_records=records[activation[0] : completion[0]],
            model_instance_id=bearer,
            battle_round=1,
            active_player_id=A,
            phase="fight",
            attack_phase="fight",
        )
        (removed,) = events(game, "fight_on_death_destruction_completed")
        assert removed["model_instance_id"] == bearer
        assert removed["cause_id"] == trigger["cause_id"]
        assert removed["reason"] == "unit_fight_completed"
    else:
        assert not events(game, "fight_on_death_retention_selected")
    restored = _restore(game)
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="ecstatic-" + outcome)
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == restored.decision_record_count() > 0
    assert replay.final_event_log_hash == replay_event_log_hash(game.lifecycle)


@pytest.mark.parametrize(
    ("seed", "expected_roll", "reaction"),
    [
        pytest.param("01", None, "fought", id="paid-after-fighting"),
        pytest.param("07", 1, "paid", id="07-True"),
        pytest.param("04", 2, "decline", id="04-False"),
        pytest.param("04", 2, "innate", id="both-choose-innate"),
        pytest.param("04", 2, "paid", id="both-choose-paid"),
    ],
)
def test_paid_retention_and_innate_trigger_are_independent(
    seed: str, expected_roll: int | None, reaction: str
) -> None:
    fought = reaction == "fought"
    accept = reaction in {"innate", "paid"}
    innate_eligible = expected_roll is not None and expected_roll >= 2
    card = additional.DEATH_ECSTASY
    assert card.source_id == "40k-app-v1008:emperors-children:peerless-bladesmen:death-ecstasy"
    assert card.command_point_cost == 2
    game, bearer, innate = _duel(seed, fought=fought, peerless=True)
    paid = f"use-stratagem:{card.key}:target:{PRINCE}"
    bought = False
    answered = False
    chosen: str | None = None
    cause_id: str | None = None
    for _ in range(96):
        request = pending_request(game)
        state = game.lifecycle.state
        assert state is not None
        assert state.battlefield_state is not None
        if bearer in state.battlefield_state.removed_model_ids and any(
            event["attacking_unit_instance_id"] == RIVAL
            for event in events(game, "attack_sequence_completed")
        ):
            break
        assert state.battle_round == 1
        assert state.active_player_id == A
        options = {option.option_id for option in request.options}
        if paid in options:
            assert not bought
            assert request.actor_id == A
            assert request.decision_type == "use_stratagem"
            assert state.current_battle_phase is BattlePhase.FIGHT
            assert state.command_point_total(A) == 2
            assert not events(game, "fight_on_death_retention_trigger_resolved")
            assert (
                model_has_attacked_this_phase(
                    event_records=game.lifecycle.decision_controller.event_log.records,
                    model_instance_id=bearer,
                    battle_round=1,
                    active_player_id=A,
                    phase="fight",
                    attack_phase="fight",
                )
                is fought
            )
            choice = paid
            bought = True
        elif request.decision_type == "select_destruction_reaction":
            assert not fought
            assert bought
            assert not answered
            assert request.actor_id == A
            assert bearer not in state.battlefield_state.removed_model_ids
            assert state.command_point_total(A) == 0
            triggers = events(game, "fight_on_death_retention_trigger_resolved")
            assert len(triggers) == 2
            assert all(t["model_instance_id"] == bearer for t in triggers)
            seen: set[str] = set()
            raw_cause = triggers[0]["cause_id"]
            assert isinstance(raw_cause, str)
            cause_id = raw_cause
            assert cause_id == triggers[1]["cause_id"]
            paid_source = None
            offered = {DECLINE_DESTRUCTION_REACTION_OPTION_ID}
            for trigger in triggers:
                src = trigger["source"]
                assert isinstance(src, dict)
                source = src["source_id"]
                assert isinstance(source, str)
                assert source not in seen
                seen.add(source)
                assert trigger["applicable"] is True
                roll = trigger["trigger_roll"]
                if source == innate:
                    assert src["source_rule_id"] == RULE
                    assert isinstance(roll, dict)
                    assert roll["current_total"] == expected_roll
                    assert trigger["triggered"] is innate_eligible
                else:
                    assert src["source_rule_id"] == card.source_id
                    assert roll is None
                    assert trigger["triggered"] is True
                    (effect,) = (
                        effect
                        for effect in state.persisting_effects
                        if effect.source_rule_id == card.source_id
                    )
                    assert effect.owner_player_id == A
                    assert source == f"{effect.effect_id}:{bearer}:retained-attack"
                    paid_source = source
                if trigger["triggered"]:
                    offered.add(source)
            assert paid_source is not None
            assert seen == {innate, paid_source}
            assert options == offered
            assert (innate in options) is innate_eligible
            chosen = {"innate": innate, "paid": paid_source, "decline": None}[reaction]
            choice = DECLINE_DESTRUCTION_REACTION_OPTION_ID if chosen is None else chosen
            assert choice in options
            answered = True
        else:
            _submit(game, request)
            continue
        game = _restore(game)
        assert game.lifecycle.pending_decision_request() == request
        status = game.submit_option(
            request_id=request.request_id,
            option_id=choice,
            result_id=request.request_id + ":paid",
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
    else:
        pytest.fail("Paid reaction never reached removal after rival attacks")
    assert bought
    (spend,) = events(game, "command_points_spent")
    (use,) = events(game, "stratagem_used")
    assert spend["player_id"] == use["player_id"] == A
    assert use["stratagem_id"] == card.key
    assert use["source_id"] == card.source_id
    assert spend["source_id"] == use["use_id"]
    assert spend["status"] == "applied"
    assert spend["requested_amount"] == spend["applied_amount"] == 2
    if fought:
        assert not answered
        assert not events(game, "fight_on_death_retention_selected")
        triggers = events(game, "fight_on_death_retention_trigger_resolved")
        assert len(triggers) == 2
        assert triggers[0]["cause_id"] == triggers[1]["cause_id"]
        rules: set[str] = set()
        for trigger in triggers:
            assert trigger["model_instance_id"] == bearer
            assert trigger["target_unit_instance_id"] == PRINCE
            provenance = trigger["destruction_provenance"]
            assert isinstance(provenance, dict)
            assert provenance["attack_kind"] == "melee"
            src = trigger["source"]
            assert isinstance(src, dict)
            rule = src["source_rule_id"]
            assert isinstance(rule, str)
            rules.add(rule)
            if rule == RULE:
                assert src["source_id"] == innate
            else:
                assert rule == card.source_id
                descriptor = src["payload"]
                assert isinstance(descriptor, dict)
                assert descriptor["model_instance_id"] == bearer
                assert descriptor["requires_not_shot_or_fought_this_phase"] is True
            assert trigger["applicable"] is False
            assert trigger["trigger_roll"] is None
            assert trigger["triggered"] is False
        assert rules == {RULE, card.source_id}
    else:
        assert answered
        (selected,) = events(game, "fight_on_death_retention_selected")
        assert selected["model_instance_id"] == bearer
        assert selected["stage"] == ("waiting_for_unit_attack" if accept else "declined")
        assert selected["selected_source_id"] == chosen
        assert selected["selected_action"] == ("fight" if accept else None)
        assert selected["cause_id"] == cause_id
    records = game.lifecycle.decision_controller.event_log.records
    (end,) = (
        i
        for i, e in enumerate(records)
        if e.event_type == "attack_sequence_completed"
        and isinstance(e.payload, dict)
        and e.payload["attacking_unit_instance_id"] == RIVAL
    )
    assert (
        model_has_attacked_this_phase(
            event_records=records[end + 1 :],
            model_instance_id=bearer,
            battle_round=1,
            active_player_id=A,
            phase="fight",
            attack_phase="fight",
        )
        is accept
    )
    fight_events = [
        (i, e.event_type)
        for i, e in enumerate(records)
        if e.event_type in {"fight_activation_selected", "unit_has_fought"}
        and isinstance(e.payload, dict)
        and isinstance(selection := e.payload["activation_selection"], dict)
        and selection["unit_instance_id"] == PRINCE
    ]
    if fought:
        (activation, completion) = fight_events
        assert activation[1] == "fight_activation_selected"
        assert completion[1] == "unit_has_fought"
        (debit,) = (i for i, e in enumerate(records) if e.event_type == "command_points_spent")
        assert activation[0] < completion[0] < debit < end
        assert not events(game, "fight_on_death_destruction_completed")
    elif accept:
        (activation, completion) = fight_events
        assert activation[1] == "fight_activation_selected"
        assert completion[1] == "unit_has_fought"
        (removal,) = (
            i
            for i, event in enumerate(records)
            if event.event_type == "fight_on_death_destruction_completed"
        )
        assert end < activation[0] < completion[0] < removal
        (cleanup,) = events(game, "fight_on_death_destruction_completed")
        assert cleanup["cause_id"] == cause_id
        assert cleanup["reason"] == "unit_fight_completed"
    else:
        assert not fight_events
        assert not events(game, "fight_on_death_destruction_completed")
    restored = _restore(game)
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id=f"paid-ecstatic-{seed}-{reaction}")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == restored.decision_record_count() > 0
    assert replay.final_event_log_hash == replay_event_log_hash(game.lifecycle)
