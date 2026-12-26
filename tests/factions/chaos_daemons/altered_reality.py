"""Controls for the December die replacement after expenditure."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_game import events, exact_restore
from tests.support.section02_consumers import payload_object
from tests.support.sorcerer_native import native_declaration, native_fire
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.enhancement_dice_overrides import (
    EnhancementDiceOverrideOccurrence,
    enhancement_dice_override_request,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.unit_factory import UnitInstance


def check_opposing_save(original: LocalGameSession, shooter: str, target: str, bearer: str) -> None:
    """Fork on the opposing turn before returning to the natural round-two control."""
    session = LocalGameSession.from_persistence_payload(original.to_persistence_payload())
    life = session.lifecycle
    assert life.state is not None
    assert (life.state.battle_round, life.state.active_player_id) == (1, "player-b")
    before = len(events(life, "attack_sequence_step"))
    native_declaration(session, shooter)
    seen = native_fire(
        session,
        profile_id="000001120:bolt-of-change:witchfire",
        target_id=target,
        result_id="opposing-fire",
    )
    assert "select_dice_result_override" not in seen
    saves = [
        payload_object(step["payload"])
        for e in events(life, "attack_sequence_step")[before:]
        if (step := payload_object(e.payload))["step"] == "save"
    ]
    assert any(s["allocated_model_id"] == bearer and s["unmodified_roll"] != 6 for s in saves), (
        saves
    )
    assert len(events(life, "dice_result_overridden")) == 1
    assert exact_restore(life).pending_decision_request() == life.pending_decision_request()
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="same-round-save"))
        .run()
        .reproduced_exactly
    )


def check_round_frequency(restored: GameLifecycle, unit_id: str, bearer: str) -> None:
    """Query eligibility on an isolated restored state, without advancing the live game."""
    state = restored.state
    assert state is not None
    assert state.active_player_id == "player-b"
    decisions = restored.decision_controller
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    occurrences: list[EnhancementDiceOverrideOccurrence] = []
    for kind, roll_type in (
        ("hit", "attack_sequence.hit"),
        ("wound", "attack_sequence.wound"),
        ("save", "attack_sequence.save.armour"),
        ("save", "attack_sequence.save.invulnerable"),
    ):
        state.active_player_id = "player-b" if kind == "save" else "player-a"
        spec = DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason="round-frequency",
            roll_type=roll_type,
            actor_id="player-a",
        )
        rolled = manager.roll_fixed(spec, (3,))
        occurrence = EnhancementDiceOverrideOccurrence(
            kind, "sequence-round", "attack-round", unit_id, bearer, rolled
        )
        assert (
            enhancement_dice_override_request(
                state=state, decisions=decisions, occurrence=occurrence
            )
            is None
        )
        occurrences.append(occurrence)
    state.battle_round += 1
    for occurrence in occurrences:
        state.active_player_id = "player-b" if occurrence.roll_type == "save" else "player-a"
        # Probe the ready bearer with the same roll spec on distinct fixed dice.
        # No decision or expenditure is allowed for an unchanged six.
        spec = occurrence.roll.original_result.spec
        six = manager.roll_fixed(spec, (6,))
        assert six.current_total == 6
        assert six.original_result.roll_id != occurrence.roll.original_result.roll_id
        before = (state.decision_request_count, len(decisions.records))
        assert (
            enhancement_dice_override_request(
                state=state, decisions=decisions, occurrence=replace(occurrence, roll=six)
            )
            is None
        )
        assert (state.decision_request_count, len(decisions.records)) == before
        offer = enhancement_dice_override_request(
            state=state, decisions=decisions, occurrence=occurrence
        )
        assert offer is not None
        assert offer.actor_id == "player-a"
        data = payload_object(offer.payload)
        assert data["roll_type"] == occurrence.roll_type
        assert data["roll_id"] == occurrence.roll.original_result.roll_id
        assert payload_object(data["roll_state"])["current_total"] == 3
        entitlement = payload_object(data["model_override"])
        assert entitlement["bearer_model_id"] == bearer
        assert entitlement["replacement_value"] == 6
        assert entitlement["battle_round"] == state.battle_round
        assert entitlement["turn_player_id"] == state.active_player_id


def check_shocked_bearer(life: GameLifecycle, leader: UnitInstance, target: str) -> None:
    from tests.factions.chaos_daemons.december_formation import formation_session
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import submit
    from tests.support.section11_fixtures import begin, choose
    from tests.support.sorcerer_native import native_choice
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.direct_mortal_wound_application import (
        apply_direct_mortal_wounds_to_unit,
    )
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )
    from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
    from warhammer40k_core.engine.rules_units import rules_unit_is_battle_shocked

    state = life.state
    assert state is not None
    (model,) = leader.own_models
    apply_direct_mortal_wounds_to_unit(
        state=state,
        decisions=life.decision_controller,
        application_id="prior-damage",
        source_rule_id="fixture:prior-damage",
        source_context={"source_kind": "fixture_preexisting_casualties"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id="player-b",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.COMMAND,
            source_step="fixture_preexisting_casualties",
        ),
        target_unit_instance_id=leader.unit_instance_id,
        mortal_wounds=model.current_wounds - 1,
    )
    session = formation_session(exact_restore(life))
    pick = begin(session)
    for _ in range(28):
        if pick.decision_type == "select_shooting_unit":
            break
        native_choice(session)
        pick = begin(session)
    assert pick.decision_type == "select_shooting_unit"
    assert leader.unit_instance_id in {o.option_id for o in pick.options}, (
        model.current_wounds,
        pick.options,
    )
    kind = choose(session, leader.unit_instance_id, result_id="shocked-shooter")
    assert kind.decision_type == "select_shooting_type"
    assert "normal" in {o.option_id for o in kind.options}
    choose(session, "normal", result_id="shocked-normal")
    current = session.lifecycle
    assert current.state is not None
    (resolution,) = events(current, "battle_shock_test_resolved")
    assert (
        payload_object(payload_object(resolution.payload)["battle_shock_result"])["passed"] is False
    )
    assert rules_unit_is_battle_shocked(
        state=current.state, unit_instance_id=leader.unit_instance_id
    )
    declaration = begin(session)
    (weapon,) = [
        w
        for w in weapon_rows(declaration)
        if w["weapon_profile_id"] == "000001464:arcane-fireball:1"
    ]
    result = submit(session, [weapon], [target], "normal")
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    pending = begin(session)
    for _ in range(9):
        if pending.decision_type != "use_stratagem":
            break
        native_choice(session)
        pending = begin(session)
    assert pending.decision_type == "select_dice_result_override"
    data = payload_object(pending.payload)
    assert data["model_id"] == model.model_instance_id
    assert data["roll_type"] == "hit"
    choose(session, "use", result_id="shocked-hit")
    (event,) = events(current, "dice_result_overridden")
    assert payload_object(event.payload)["roll_id"] == data["roll_id"]
    assert exact_restore(current).pending_decision_request() == begin(session)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="shocked-reality"))
        .run()
        .reproduced_exactly
    )
