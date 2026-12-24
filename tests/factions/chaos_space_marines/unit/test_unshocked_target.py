"""Paid Shooting and Fight reroll checks with recorded prior casualties.

December v1008 batch07[33] 99-114 and [37] 88-103 agree with the June 21
activation descriptors. Each requires a Battle-shocked or Below Half-strength
enemy. These analytical Phase 9 models are not a stock roster.
"""

from dataclasses import replace

import pytest

from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.phase13b_shooting_declaration_helpers import _compact_intercessor_catalog
from tests.phase15c_fight_order_helpers import fight_config, fight_lifecycle
from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.section04_fixtures import body, choose, pending, weapon_rows
from tests.support.section12_fixtures import (
    begin,
    declare,
    decline_moves,
    events,
    finite_default,
    select_fight,
    submit_move,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.engine.battle_shock_state import apply_direct_battle_shock_state
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_space_marines import (
    army_rule,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    unified_attack_reroll_permission_contexts_for_unit,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_state import BelowHalfStrengthContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_detachments_2026_27,
)

A = "player-a"
SHOOTER = "army-alpha:shooter"
ENEMIES = ("full", "half", "below")


def _session(detachment_id: str, *, melee_target: str | None = None) -> LocalGameSession:
    (row,) = (
        r for r in faction_detachments_2026_27.detachment_rows() if r.detachment_id == detachment_id
    )
    assert row.faction_id == "chaos-space-marines"
    assert row.force_disposition_id == "disruption"
    assert row.detachment_point_cost == 2
    faction = FactionDefinition(
        faction_id=row.faction_id,
        name="Chaos Space Marines",
        faction_keywords=("HERETIC ASTARTES",),
        source_ids=(army_rule.SOURCE_RULE_ID,),
    )
    base = _compact_intercessor_catalog(ArmyCatalog.phase9a_canonical_content_pack())
    sheet = "core-intercessor-like-infantry"
    profile = "core-intercessor-like"
    # The compact enemy infantry has only a rifle. Use a canonical blade for the Fight actor.
    actor_profile = profile if melee_target is None else "core-character-leader"
    shooter = replace(
        base.datasheet_by_id(sheet if melee_target is None else actor_profile),
        datasheet_id="component:csm-infantry",
        name="Heretic Astartes infantry control",
        keywords=DatasheetKeywordSet(
            keywords=("INFANTRY",), faction_keywords=("HERETIC ASTARTES",)
        ),
        abilities=(),
        attachment_eligibilities=(),
        source_ids=("fixture:csm-infantry",),
    )
    detachment = DetachmentDefinition(
        canonical_detachment_id=detachment_id,
        detachment_id=detachment_id,
        name=row.name,
        faction_id=row.faction_id,
        detachment_point_cost=row.detachment_point_cost,
        unit_datasheet_ids=(shooter.datasheet_id,),
        force_disposition_ids=(row.force_disposition_id,),
        source_ids=row.source_ids,
    )
    catalog = replace(
        base,
        datasheets=(*base.datasheets, shooter),
        factions=(*base.factions, faction),
        detachments=(*base.detachments, detachment),
    )
    config = fight_config(
        game_id=f"unshocked-{detachment_id}"
        if melee_target is None
        else f"opponent-fight-{detachment_id}",
        alpha_unit_ids=("shooter",),
        enemy_unit_ids=ENEMIES,
        datasheet_id=sheet,
        model_profile_id=profile,
        model_count=1,
        alpha_unit_specs={"shooter": (shooter.datasheet_id, actor_profile, 1)},
        enemy_unit_specs={key: (sheet, profile, count) for count, key in enumerate(ENEMIES, 1)},
        catalog=catalog,
        alpha_faction_id=row.faction_id,
        alpha_detachment_ids=(detachment_id,),
    )
    mission = config.mission_setup
    assert mission is not None
    matched = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-purge-the-foe-vs-disruption-layout-1",
        attacker_player_id="player-b",
        attacker_force_disposition_id="purge-the-foe",
        defender_player_id=A,
        defender_force_disposition_id=row.force_disposition_id,
    )
    alpha, beta = config.army_muster_requests
    config = replace(
        config,
        army_muster_requests=(replace(alpha, force_disposition_id=row.force_disposition_id), beta),
        mission_setup=replace(
            mission,
            mission_pack_id=matched.mission_pack_id,
            source_id=matched.source_id,
            source_version=matched.source_version,
            mission_pool_entry_id=matched.mission_pool_entry_id,
            primary_mission_assignments=matched.primary_mission_assignments,
        ),
    )
    origins = {
        "shooter": Pose.at(10, 15),
        "full": Pose.at(19, 9),
        "half": Pose.at(19, 15),
        "below": Pose.at(19, 21),
    }
    if melee_target is not None:
        origins[melee_target] = Pose.at(12, 15)
    life, units = fight_lifecycle(
        config=config,
        game_id=config.game_id,
        battle_phase=BattlePhase.SHOOTING if melee_target is None else BattlePhase.FIGHT,
        turn_player_id=A if melee_target is None else "player-b",
        alpha_unit_ids=("shooter",),
        enemy_unit_ids=ENEMIES,
        origins=origins,
    )
    assert life.state is not None
    grant_cp(life.state, player_id=A, amount=1)
    for key in ("half", "below"):
        unit = units[key]
        destroy_models_with_recorded_mortal_wounds(
            state=life.state,
            decisions=life.decision_controller,
            unit_instance_id=unit.unit_instance_id,
            model_instance_ids=unit.own_model_ids()[1:],
            application_id=f"prior-loss-{key}",
            destroying_player_id=A,
        )
    return session_from_casualty_checkpoint(life)


@pytest.mark.parametrize(
    ("detachment", "card"),
    [("dread-talons", "000008973004"), ("nightmare-hunt", "000010642003")],
)
def test_reroll_permission_requires_strictly_below_half_without_battle_shock(
    detachment: str, card: str
) -> None:
    session = _session(detachment)
    row = f"stratagem:chaos-space-marines:{detachment}:{card}"
    source = f"gw-11e-phase17e-exact-faction-subrules-2026-27:{row}"
    option = f"use-stratagem:{card}:target:{SHOOTER}"
    for _ in range(6):
        request = begin(session)
        assert request.decision_type == "use_stratagem"
        assert request.actor_id == A, request
        if option in {o.option_id for o in request.options}:
            choose(session, request, option)
            break
        choose(session, request, "decline_stratagem_window")
    else:
        pytest.fail("Missing pre-selection Shooting offer")
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.SHOOTING
    assert state.command_point_total(A) == 0
    (use,) = state.stratagem_use_records
    assert use.stratagem_id == card
    assert use.source_id == source
    assert use.player_id == use.active_player_id == A
    assert use.command_point_cost == 1
    assert use.command_point_transaction_id
    assert use.targeted_unit_instance_ids == (SHOOTER,)
    assert use.effects_resolved
    effects = tuple(
        e for e in state.persisting_effects_for_unit(SHOOTER) if e.source_rule_id == source
    )
    boundary = EffectExpirationBoundary.phase_end(
        battle_round=state.battle_round, player_id=A, phase=BattlePhase.SHOOTING
    )
    assert effects
    assert all(e.owner_player_id == A and e.expires_at(boundary) for e in effects)
    shooter = rules_unit_view_by_id(state=state, unit_instance_id=SHOOTER)
    assert shooter.owner_player_id == A
    (model,) = shooter.alive_models()
    bundle = runtime_content_bundle(restored.lifecycle)
    definitions = [
        r.definition
        for r in bundle.stratagem_indexes_by_player_id[A].all_records()
        if r.definition.stratagem_id == card
    ]
    phases = [BattlePhase.SHOOTING]
    if detachment == "nightmare-hunt":
        phases.append(BattlePhase.FIGHT)
    assert sorted(d.timing.phase.value for d in definitions if d.timing.phase) == sorted(
        p.value for p in phases
    )
    assert len(definitions) == len(phases)
    for definition in definitions:
        assert definition.source_id == source
        assert definition.timing.trigger_kind is TimingTriggerKind.DURING_PHASE
        shooting = definition.timing.phase is BattlePhase.SHOOTING
        spec = definition.target_spec
        assert spec.target_policy_id == (
            "not_selected_to_shoot_unit" if shooting else "not_selected_to_fight_unit"
        )
        assert spec.required_faction_keywords == ("HERETIC ASTARTES",)
        assert spec.required_keywords == ("INFANTRY",)
        assert isinstance(definition.effect_payload, dict)
        assert definition.effect_payload["requires_own_turn"] is shooting
    observed: dict[str, list[str]] = {}
    payloads: list[dict[str, JsonValue]] = []
    expected = ["attack_sequence.hit"]
    if detachment == "dread-talons":
        expected.append("attack_sequence.wound")

    def permissions(current: GameState, target: str) -> list[str]:
        rolls: list[str] = []
        for roll in ("attack_sequence.hit", "attack_sequence.wound"):
            contexts = unified_attack_reroll_permission_contexts_for_unit(
                state=current,
                player_id=A,
                attacking_unit_instance_id=SHOOTER,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id=target,
                source_phase=BattlePhase.SHOOTING,
                attack_kind="ranged",
                roll_type=roll,
                registry=bundle.runtime_modifier_registry,
            )
            for ctx in contexts:
                payload = ctx.source_payload
                if payload.get("source_id") != source:
                    continue
                assert payload["target_unit_instance_id"] == target
                assert ctx.permission.owning_player_id == A
                assert ctx.permission.eligible_roll_type == roll
                # Deferred conditional candidates need the actual roll consumer.
                assert "conditional_hit_reroll" not in payload, payload
                assert "conditional_wound_reroll" not in payload, payload
                payloads.append(payload)
                rolls.append(roll)
        return rolls

    for starting, key in enumerate(ENEMIES, 1):
        target = f"army-beta:{key}"
        enemy = rules_unit_view_by_id(state=state, unit_instance_id=target)
        assert enemy.owner_player_id == "player-b"
        assert enemy.unit_instance_id == target
        strength = BelowHalfStrengthContext.from_rules_unit(
            rules_unit=enemy,
            starting_strength=state.starting_strength_record_for_unit(target),
            current_model_ids=tuple(m.model_instance_id for m in enemy.alive_models()),
        )
        assert strength.starting_model_count == starting
        assert strength.current_model_count == 1
        assert strength.is_below_starting_strength is (key != "full")
        assert strength.is_at_half_strength is (key == "half")
        assert strength.is_below_half_strength is (key == "below")
        assert target not in state.battle_shocked_unit_ids
        observed[key] = permissions(state, target)
    # Independent status-only fork. No Battle-shock test or dice outcome is simulated.
    branch = restored.fork()
    shocked = branch.lifecycle.state
    assert shocked is not None
    for key in ENEMIES:
        target = f"army-beta:{key}"
        apply_direct_battle_shock_state(
            state=shocked,
            player_id="player-b",
            unit_instance_id=target,
            source_result_id=f"fixture:prior-shock:{key}",
            battle_round=shocked.battle_round,
        )
        assert target in shocked.battle_shocked_unit_ids
        assert permissions(shocked, target) == expected
        assert permissions(state, target) == observed[key]
    assert restored.to_persistence_payload() == saved
    selection = begin(restored)
    assert selection.decision_type == "select_shooting_unit"
    assert selection.actor_id == A
    choose(restored, selection, "complete_shooting_phase")
    final = restored.lifecycle.state
    assert final is not None
    assert final.current_battle_phase is BattlePhase.CHARGE
    assert not any(e.source_rule_id == source for e in final.persisting_effects_for_unit(SHOOTER))
    artifact = restored.replay_artifact(artifact_id="unshocked")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == replay_event_log_hash(restored.lifecycle)
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) > 0
    prefix = artifact["initial_lifecycle"]["decisions"]["records"]
    assert prefix
    assert len(prefix) + replay.reproduced_decision_count == restored.decision_record_count()
    assert observed == {"full": [], "half": [], "below": expected}, payloads


@pytest.mark.parametrize("target", ["below", "half"])
def test_prey_on_the_weak_in_opponents_fight(target: str) -> None:
    card = "000010642003"
    row = f"stratagem:chaos-space-marines:nightmare-hunt:{card}"
    source = f"gw-11e-phase17e-exact-faction-subrules-2026-27:{row}"
    session = _session("nightmare-hunt", melee_target=target)
    offer = decline_moves(session)
    assert offer.decision_type == "use_stratagem", offer
    assert offer.actor_id == A
    option = f"use-stratagem:{card}:target:{SHOOTER}"
    assert [o.option_id for o in offer.options if card in o.option_id] == [option]
    state = session.lifecycle.state
    assert state is not None
    assert state.active_player_id == "player-b"
    assert state.current_battle_phase is BattlePhase.FIGHT
    assert state.command_point_total(A) == 1
    assert state.fight_phase_state is not None
    assert not state.fight_phase_state.fight_order_state.selected_to_fight_unit_ids
    enemy_id = f"army-beta:{target}"
    enemy = rules_unit_view_by_id(state=state, unit_instance_id=enemy_id)
    strength = BelowHalfStrengthContext.from_rules_unit(
        rules_unit=enemy,
        starting_strength=state.starting_strength_record_for_unit(enemy_id),
        current_model_ids=tuple(m.model_instance_id for m in enemy.alive_models()),
    )
    assert strength.current_model_count == 1
    assert strength.starting_model_count == (3 if target == "below" else 2)
    assert strength.is_below_half_strength is (target == "below")
    assert enemy_id not in state.battle_shocked_unit_ids
    choose(session, offer, option)
    assert state.command_point_total(A) == 0
    (use,) = state.stratagem_use_records
    assert use.source_id == source
    assert use.player_id == A
    assert use.active_player_id == "player-b"
    assert use.targeted_unit_instance_ids == (SHOOTER,)
    assert use.command_point_cost == 1
    assert use.command_point_transaction_id
    assert use.effects_resolved
    (effect,) = (
        e for e in state.persisting_effects_for_unit(SHOOTER) if e.source_rule_id == source
    )
    assert effect.owner_player_id == A
    assert effect.expires_at(
        EffectExpirationBoundary.phase_end(
            battle_round=1, player_id="player-b", phase=BattlePhase.FIGHT
        )
    )
    # Paying for the reaction does not transfer the active player's first activation.
    assert begin(session).actor_id == "player-b"
    select_fight(session, enemy_id)
    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    state = session.lifecycle.state
    assert state is not None
    rolls: list[str] = []
    declared: list[str] = []
    for _ in range(80):
        session.advance_until_decision_or_terminal()
        if state.current_battle_phase is not BattlePhase.FIGHT:
            break
        request = pending(session)
        assert not any(card in o.option_id for o in request.options)
        if request.decision_type == "select_dice_reroll":
            assert target == "below"
            assert request.actor_id == A
            data = body(request)
            assert data["source_rule_id"] == f"{source}:phase17s:{row}:effect:001:reroll_permission"
            assert data["roll_type"] == "attack_sequence.hit"
            assert [o.option_id for o in request.options] == ["decline", "reroll:0"]
            roll = data["roll_id"]
            assert isinstance(roll, str)
            assert roll not in rolls
            rolls.append(roll)
            choose(session, request, "reroll:0" if len(rolls) == 1 else "decline")
        elif request.decision_type == "submit_movement_proposal":
            assert submit_move(session).status_kind is not LifecycleStatusKind.INVALID
        elif request.decision_type == "select_fight_activation":
            assert request.actor_id == A
            select_fight(session, SHOOTER)
        elif request.decision_type == "submit_melee_declaration":
            assert request.actor_id == A
            declared.append(request.actor_id)
            current = rules_unit_view_by_id(state=state, unit_instance_id=enemy_id)
            assert strength == BelowHalfStrengthContext.from_rules_unit(
                rules_unit=current,
                starting_strength=state.starting_strength_record_for_unit(enemy_id),
                current_model_ids=tuple(m.model_instance_id for m in current.alive_models()),
            )
            assert enemy_id not in state.battle_shocked_unit_ids
            assert [
                w["engaged_target_unit_instance_ids"]
                for w in weapon_rows(request)
                if w["engaged_target_unit_instance_ids"]
            ] == [[enemy_id]]
            assert declare(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        elif request.decision_type == "use_stratagem":
            choose(session, request, "decline_stratagem_window")
        else:
            finite_default(session)
    else:
        pytest.fail("Fight did not complete")
    assert declared == [A]
    assert [
        e["attacking_unit_instance_id"]
        for e in events(session, "attack_sequence_completed")
        if e["attacker_player_id"] == A
    ] == [SHOOTER]
    assert bool(rolls) is (target == "below")
    assert [e["roll_id"] for e in events(session, "dice_reroll_declined")] == rolls[1:]
    resolved = events(session, "dice_reroll_resolved")
    if rolls:
        (result,) = resolved
        original = result["original_result"]
        assert isinstance(original, dict)
        assert original["roll_id"] == rolls[0]
    else:
        assert not resolved
    assert not any(e.source_rule_id == source for e in state.persisting_effects_for_unit(SHOOTER))
    artifact = session.replay_artifact(artifact_id=f"prey-{target}")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == replay_event_log_hash(session.lifecycle)
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) > 0
    prefix = artifact["initial_lifecycle"]["decisions"]["records"]
    assert prefix
    assert len(prefix) + replay.reproduced_decision_count == session.decision_record_count()
