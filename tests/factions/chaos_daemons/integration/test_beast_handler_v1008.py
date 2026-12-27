"""December Beast Handler charge rerolls and once-per-battle Heroic Intervention."""

from dataclasses import replace
from math import isclose
from typing import cast

import pytest

from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    formation_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import events, exact_restore
from tests.factions.chaos_daemons.slimux import slimux_config as _config
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.dice import RerollComponentSelectionPolicy
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.charge_declaration import ChargeRollResult, ChargeRollResultPayload
from warhammer40k_core.engine.charge_roll_permissions import charge_reroll_permission_for_unit
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose

_SOURCE = "40k-app:v1008:chaos-daemons:horticulous-slimux:000001466:beast-handler"


@pytest.mark.parametrize("attached", [False, True])
def test_beast_handler_only_rerolls_the_led_units_whole_charge(attached: bool) -> None:
    life, units = formation_scene(
        config=_config(attached=attached),
        origins={
            "horticulous-slimux": Pose.at(29.5, 55),
            "beasts-of-nurgle": Pose.at(33, 55),
            "belakor": Pose.at(40.5, 55),
        },
        battle_phase=BattlePhase.CHARGE,
        turn_player_id="player-a",
    )
    leader = units["horticulous-slimux"].unit_instance_id
    beast = units["beasts-of-nurgle"].unit_instance_id
    charger = f"attached-unit:{beast}"
    expected = f"{_SOURCE}:{leader}:{_SOURCE}:clause:001:conditional-rule:reroll"
    assert life.state is not None
    index = runtime_content_bundle(life).ability_indexes_by_player_id["player-a"]
    for unit_id in (charger,) if attached else (leader, beast):
        permission = charge_reroll_permission_for_unit(
            state=life.state,
            unit_instance_id=unit_id,
            player_id="player-a",
            ability_index=index,
        )
        if not attached:
            assert permission is None
            continue
        assert permission is not None
        assert permission.source_id == expected
        assert permission.component_selection_policy is RerollComponentSelectionPolicy.WHOLE_ROLL
    if not attached:
        return
    session = formation_session(life)
    assert begin(session).decision_type == "select_charging_unit"
    offer = choose(session, charger, result_id="beasts-charge")
    assert offer.decision_type == "select_dice_reroll"
    assert offer.actor_id == "player-a"
    assert tuple(option.option_id for option in offer.options) == ("decline", "reroll:0,1")
    assert isinstance(offer.payload, dict)
    assert isinstance(offer.payload["permission"], dict)
    assert offer.payload["permission"]["source_id"] == expected
    assert not events(life, "charge_roll_resolved")
    exact_restore(life)
    choose(session, "reroll:0,1", result_id="beast-handler")
    (event,) = events(life, "charge_roll_resolved")
    assert isinstance(event.payload, dict)
    result = ChargeRollResult.from_payload(
        cast(ChargeRollResultPayload, event.payload["roll_result"])
    )
    (reroll,) = result.roll_state.rerolls
    assert reroll.selected_indices == (0, 1)
    assert reroll.replacement_result.spec.expression.quantity == 2
    exact_restore(life)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="beast-handler")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


@pytest.mark.parametrize("order", ["discount-first", "discount-second", "ordinary-only"])
def test_beast_handler_intervention_optional_discount_and_phase_use(order: str) -> None:
    from tests.support.section15_fixtures import request, submit
    from warhammer40k_core.engine.command_points import CommandPointSourceKind

    life, units = formation_scene(
        config=_config(attached=False),
        origins={
            "horticulous-slimux": Pose.at(34.5, 57),
            "beasts-of-nurgle": Pose.at(34.5, 52),
            "belakor": Pose.at(40.5, 55),
        },
        battle_phase=BattlePhase.CHARGE,
        turn_player_id="player-b",
    )
    leader = units["horticulous-slimux"].unit_instance_id
    beast = units["beasts-of-nurgle"].unit_instance_id
    state = life.state
    assert state is not None
    state.gain_command_points(
        player_id="player-a",
        amount=4,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    session = formation_session(life)
    assert begin(session).decision_type == "select_charging_unit"
    current = choose(session, "complete_charge_phase", result_id="finish")
    targets: tuple[str, ...] = (beast, leader) if order == "discount-second" else (leader, beast)
    if order == "ordinary-only":
        targets = (leader,)
    for i, unit in enumerate(targets):
        assert current.decision_type == "submit_stratagem_target_proposal", current.decision_type
        assert current.actor_id == "player-a"
        before = state.command_point_total("player-a")
        current = request(
            submit(
                session,
                current,
                unit,
                effect={"mode": "into_the_fray"},
                player="player-a",
                result=f"heroic-{i}",
            )
        )
        discount = unit == leader and order != "ordinary-only"
        if unit == leader:
            assert current.decision_type == "select_stratagem_cost_modifier_option", (
                current.decision_type
            )
            assert isinstance(current.payload, dict)
            assert current.payload["source_rule_id"] == _SOURCE
            assert current.payload["target_unit_instance_id"] == leader
            options = tuple(o.option_id for o in current.options)
            assert options == (("use_discount",) if i else ("decline_discount", "use_discount"))
            exact_restore(life)
            current = choose(
                session, "use_discount" if discount else "decline_discount", result_id="pay"
            )
        assert current.decision_type == "select_charging_unit", current.decision_type
        uses = state.stratagem_use_records_for_player("player-a")
        assert len(uses) == i + 1
        use = uses[-1]
        assert use.stratagem_id == "heroic-intervention"
        assert use.target_binding.target_unit_instance_id == unit
        assert use.command_point_cost == 2 - int(discount)
        assert use.command_point_modifier_source_ids == ((_SOURCE,) if discount else ())
        assert before - state.command_point_total("player-a") == use.command_point_cost
        current = choose(session, unit, result_id=f"declare-{i}")
        if current.decision_type == "use_stratagem":
            assert any("command-reroll" in o.option_id for o in current.options)
            current = choose(session, "decline_stratagem_window", result_id=f"skip-{i}")
        if current.decision_type == "select_charge_targets":
            current = choose(session, "decline_charge_targets", result_id=f"stop-{i}")
    assert len(events(life, "interrupted_charge_completed")) == len(targets)
    assert len(events(life, "charge_phase_completed")) == 1
    exact_restore(life)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="heroic")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS
    if order != "discount-second":
        _next_intervention(session, leader, spent=order == "discount-first")


def _next_intervention(original: LocalGameSession, leader: str, *, spent: bool) -> None:
    from tests.support.section15_fixtures import request, submit
    from tests.support.sorcerer_native import native_choice

    saved = original.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    state = session.lifecycle.state
    assert state is not None
    assert state.battle_round == 2
    prior = state.stratagem_use_records_for_player("player-a")
    assert prior
    assert all(u.battle_round == 1 for u in prior)
    assert sum(_SOURCE in u.command_point_modifier_source_ids for u in prior) == int(spent)
    # Even coordinated state + emitted-use drift cannot erase the accepted
    # discount, or turn a paid Intervention into a spent discount.
    from copy import deepcopy

    from tests.support.section02_consumers import payload_object
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError

    changed = deepcopy(session.lifecycle.to_payload())
    assert changed["state"] is not None
    (use_row,) = (
        row for row in changed["state"]["stratagem_use_records"] if row["use_id"] == prior[0].use_id
    )
    (use_event,) = (
        payload_object(item["payload"])
        for item in changed["decisions"]["event_log"]
        if item["event_type"] == "stratagem_used"
        and payload_object(item["payload"])["use_id"] == prior[0].use_id
    )
    assert prior[0].stratagem_id == "heroic-intervention"
    assert prior[0].target_binding.target_unit_instance_id == leader
    assert use_event == use_row
    assert "command_point_modifier_source_ids" in use_row
    assert use_row["command_point_modifier_source_ids"] == ([_SOURCE] if spent else [])
    use_row["command_point_modifier_source_ids"] = [] if spent else [_SOURCE]
    use_event["command_point_modifier_source_ids"] = [] if spent else [_SOURCE]
    with pytest.raises(GameLifecycleError, match="Optional discount modifier source drift"):
        GameLifecycle.from_payload(changed)
    if spent:
        use_row["command_point_modifier_ids"] = []
        use_event["command_point_modifier_ids"] = []
        with pytest.raises(
            GameLifecycleError, match="Optional discount choice and applied modifier disagree"
        ):
            GameLifecycle.from_payload(changed)
    for _ in range(48):
        current = begin(session)
        if (
            state.battle_round == 2
            and current.actor_id == "player-b"
            and current.decision_type == "select_charging_unit"
        ):
            break
        assert current.decision_type in {
            "select_faction_rule_battle_round_option",
            "resolve_sequencing_order",
            "select_movement_unit",
            "select_movement_action",
            "select_shooting_unit",
            "select_charging_unit",
            "use_stratagem",
            "submit_stratagem_target_proposal",
        }, current.decision_type
        native_choice(session)
    else:
        pytest.fail("No second opponent Charge phase")
    assert state.active_player_id == "player-b"
    assert state.current_battle_phase is BattlePhase.CHARGE
    window = choose(session, "complete_charge_phase", result_id="finish-round-two-charge")
    assert window.decision_type == "submit_stratagem_target_proposal"
    assert window.actor_id == "player-a"
    before = state.command_point_total("player-a")
    assert before >= 2
    current = request(
        submit(
            session,
            window,
            leader,
            effect={"mode": "into_the_fray"},
            player="player-a",
            result="second-round-heroic",
        )
    )
    if not spent:
        assert current.decision_type == "select_stratagem_cost_modifier_option"
        assert isinstance(current.payload, dict)
        assert current.payload["source_rule_id"] == _SOURCE
        assert current.payload["target_unit_instance_id"] == leader
        assert tuple(o.option_id for o in current.options) == ("decline_discount", "use_discount")
        current = choose(session, "use_discount", result_id="pay-round-two")
    assert current.decision_type == "select_charging_unit", current.decision_type
    uses = state.stratagem_use_records_for_player("player-a")
    assert uses[:-1] == prior
    use = uses[-1]
    assert use.battle_round == 2
    assert use.stratagem_id == "heroic-intervention"
    assert use.target_binding.target_unit_instance_id == leader
    assert use.command_point_cost == (2 if spent else 1)
    assert use.command_point_modifier_source_ids == (() if spent else (_SOURCE,))
    assert before - state.command_point_total("player-a") == use.command_point_cost
    assert sum(_SOURCE in u.command_point_modifier_source_ids for u in uses) == 1
    exact_restore(session.lifecycle)
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="heroic-round-two")
    ).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


def test_grotesque_regeneration_heals_the_attached_beast_after_enemy_shooting() -> None:
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import submit
    from warhammer40k_core.engine.boundary_sequencing import boundary_context
    from warhammer40k_core.engine.damage_allocation import model_by_id
    from warhammer40k_core.engine.healing import HealingStepKind
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    life, units = formation_scene(
        config=replace(_config(attached=True), private_rng_seed="01" * 32),
        origins={
            "horticulous-slimux": Pose.at(29.5, 55),
            "beasts-of-nurgle": Pose.at(33, 55),
            "belakor": Pose.at(40.5, 55),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    state = life.state
    assert state is not None
    (leader,) = units["horticulous-slimux"].own_model_ids()
    (beast,) = units["beasts-of-nurgle"].own_model_ids()
    attached = "attached-unit:" + units["beasts-of-nurgle"].unit_instance_id
    assert model_by_id(state=state, model_instance_id=beast).current_wounds == 7
    leader_wounds = model_by_id(state=state, model_instance_id=leader).current_wounds
    window = boundary_context(state, TimingTriggerKind.END_PHASE).timing_window
    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    grant = choose(session, units["belakor"].unit_instance_id, result_id="select-attacker")
    assert grant.decision_type == "select_shooting_unit_grant"
    choose(session, "decline_shooting_unit_grant", result_id="decline-grant")
    declaration = choose(session, "normal", result_id="select-normal")
    (row,) = (
        item
        for item in weapon_rows(declaration)
        if item["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    )
    status = submit(session, [row], [attached], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    for index in range(16):
        pending = begin(session)
        if pending.decision_type not in {
            "select_damage_allocation_model",
            "select_mortal_wound_model",
        }:
            break
        assert pending.actor_id == "player-a"
        choose(session, beast, result_id=f"allocate-{index}")
    assert begin(session).decision_type == "select_charging_unit", begin(session).decision_type
    source = "40k-app:v1008:chaos-daemons:beasts-of-nurgle:000001134:grotesque-regeneration"
    (resolution,) = events(life, "healing_resolved")
    effect = payload_object(payload_object(resolution.payload)["effect"])
    assert effect["source_rule_id"] == source
    assert effect["target_unit_instance_id"] == attached
    steps = effect["resolved_steps"]
    assert isinstance(steps, list)
    assert steps
    for step in steps:
        assert payload_object(step)["model_instance_id"] == beast
        assert payload_object(step)["step_kind"] == HealingStepKind.HEAL_WOUND.value
    records = life.decision_controller.event_log.records
    end = next(
        event
        for event in records
        if event.event_type == "timing_window_resolved"
        and payload_object(event.payload)["timing_window"] == window.to_payload()
    )
    damage = [
        event
        for event in events(life, "attack_sequence_step")
        if (step_data := payload_object(event.payload))["step"] == "damage"
        and payload_object(step_data["payload"])["damage_application"] is not None
    ]
    assert damage
    lost = 0
    for event in damage:
        packet = payload_object(payload_object(event.payload)["payload"])
        assert packet["weapon_profile_id"] == row["weapon_profile_id"]
        application = payload_object(packet["damage_application"])
        assert application["model_instance_id"] == beast
        amount = application["wounds_lost"]
        assert isinstance(amount, int)
        lost += amount
    assert lost == 1
    (deferred,) = events(life, "devastating_wounds_mortal_wounds_applied")
    mortal = payload_object(deferred.payload)
    assert mortal["target_unit_instance_id"] == attached
    assert mortal["attacking_unit_instance_id"] == units["belakor"].unit_instance_id
    assert mortal["source_rule_id"] == "weapon-ability:devastating-wounds"
    applications = payload_object(mortal["mortal_wound_application"])["applications"]
    assert isinstance(applications, list)
    (applied,) = applications
    assert payload_object(applied)["model_instance_id"] == beast
    assert payload_object(applied)["wounds_lost"] == 1
    assert payload_object(applied)["final_wounds_remaining"] == 5
    assert effect["amount"] == len(steps) == 2
    assert [payload_object(step)["final_wounds_remaining"] for step in steps] == [6, 7]
    assert records.index(damage[-1]) < records.index(deferred)
    assert records.index(deferred) < records.index(resolution) < records.index(end)
    for current in (life, exact_restore(life)):
        assert current.state is not None
        assert model_by_id(state=current.state, model_instance_id=beast).current_wounds == 7
        assert (
            model_by_id(state=current.state, model_instance_id=leader).current_wounds
            == leader_wounds
        )
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="beast-regen"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize("budget", [1, 2])
def test_beast_handler_attached_intervention_spends_last_cp_and_rerolls_charge(budget: int) -> None:
    """The discount targets the group while the whole-roll permission retains its leader."""
    from tests.factions.chaos_daemons.slimux import submit_group_discount
    from tests.support.section15_fixtures import binding, request, submit
    from warhammer40k_core.adapters.access_control import ViewerContext
    from warhammer40k_core.engine.command_points import CommandPointSourceKind
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.stratagems import (
        StratagemTargetProposal,
        StratagemTargetProposalPayload,
    )

    life, units = formation_scene(
        config=_config(attached=True),
        origins={
            "horticulous-slimux": Pose.at(29.5, 55),
            "beasts-of-nurgle": Pose.at(33, 55),
            "belakor": Pose.at(40.5, 55),
        },
        battle_phase=BattlePhase.CHARGE,
        turn_player_id="player-b",
    )
    leader = units["horticulous-slimux"].unit_instance_id
    group = f"attached-unit:{units['beasts-of-nurgle'].unit_instance_id}"
    state = life.state
    assert state is not None
    state.gain_command_points(
        player_id="player-a",
        amount=budget,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    session = formation_session(life)
    assert begin(session).decision_type == "select_charging_unit"
    window = choose(session, "complete_charge_phase", result_id="end-opponent-charge")
    assert window.decision_type == "submit_stratagem_target_proposal"
    assert window.actor_id == "player-a"
    before = session.to_persistence_payload()
    for component in (leader, units["beasts-of-nurgle"].unit_instance_id):
        rejected = submit(
            session,
            window,
            component,
            effect={"mode": "into_the_fray"},
            player="player-a",
            result=f"alias-{component}",
        )
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        assert rejected.payload == {
            "invalid_reason": "insufficient_command_points"
            if budget == 1
            else "target_not_canonical_rules_unit"
        }
        assert session.to_persistence_payload() == before
    owner = ViewerContext.for_player("player-a")
    active = ViewerContext.for_player("player-b")
    view = session.view_for_context(viewer=owner)
    assert view["active_player_id"] == "player-b"
    pending = view["pending_decision"]
    assert pending is not None
    assert pending["actor_id"] == "player-a"
    assert pending["decision_type"] == "submit_stratagem_target_proposal"
    assert pending["request_id"] != window.request_id
    data = pending["payload"]
    assert isinstance(data, dict)
    proposal = StratagemTargetProposal.from_payload(
        cast(StratagemTargetProposalPayload, data["proposal_request"])
    )
    assert proposal.stratagem_id == "heroic-intervention"
    assert proposal.context.player_id == "player-a"
    assert proposal.context.active_player_id == "player-b"
    board = view["battlefield_view"]
    assert board is not None
    placed = {
        model["unit_instance_id"]: model["rules_unit_instance_id"]
        for model in board["authoritative"]["models_by_id"].values()
        if model["owner_player_id"] == "player-a" and model["state"] == "placed"
    }
    visible_group = placed[leader]
    assert visible_group is not None
    assert visible_group == group
    assert placed[units["beasts-of-nurgle"].unit_instance_id] == visible_group
    bound = proposal.with_binding(
        binding(visible_group, "player-a"), effect_selection={"mode": "into_the_fray"}
    )
    payload = validate_json_value({"proposal": bound.to_payload()})
    with pytest.raises(GameLifecycleError, match=r"^Viewer does not own the pending decision\.$"):
        session.submit_viewer_parameterized_payload(
            viewer=active,
            request_id=pending["request_id"],
            result_id="heroic-group",
            payload=payload,
        )
    assert session.to_persistence_payload() == before
    assert session.view_for_context(viewer=owner) == view
    discount = request(
        session.submit_viewer_parameterized_payload(
            viewer=owner,
            request_id=pending["request_id"],
            result_id="heroic-group",
            payload=payload,
        )
    )
    assert discount.decision_type == "select_stratagem_cost_modifier_option"
    assert discount.actor_id == "player-a"
    assert isinstance(discount.payload, dict)
    assert discount.payload["source_rule_id"] == _SOURCE
    assert discount.payload["target_unit_instance_id"] == group
    assert tuple(o.option_id for o in discount.options) == (
        ("use_discount",) if budget == 1 else ("decline_discount", "use_discount")
    )
    assert state.command_point_total("player-a") == budget
    assert not state.stratagem_use_records_for_player("player-a")
    exact_restore(life)
    interrupt = submit_group_discount(
        session, discount, option="use_discount" if budget == 1 else "decline_discount"
    )
    assert interrupt.decision_type == "select_charging_unit"
    assert interrupt.actor_id == "player-a"
    assert tuple(o.option_id for o in interrupt.options) == (group,)
    assert state.active_player_id == "player-b"
    assert state.effective_active_player_id() == "player-a"
    assert state.command_point_total("player-a") == 0
    (use,) = state.stratagem_use_records_for_player("player-a")
    assert use.stratagem_id == "heroic-intervention"
    assert use.target_binding.target_unit_instance_id == group
    assert use.command_point_cost == budget
    assert use.command_point_modifier_source_ids == ((_SOURCE,) if budget == 1 else ())
    assert use.command_point_transaction_id
    offer = choose(session, group, result_id="group-charge")
    assert offer.decision_type == "select_dice_reroll"
    assert offer.actor_id == "player-a"
    assert tuple(o.option_id for o in offer.options) == ("decline", "reroll:0,1")
    assert isinstance(offer.payload, dict)
    permission = offer.payload["permission"]
    assert isinstance(permission, dict)
    assert (
        permission["source_id"]
        == f"{_SOURCE}:{leader}:{_SOURCE}:clause:001:conditional-rule:reroll"
    )
    assert not events(life, "charge_roll_resolved")
    exact_restore(life)
    after = choose(session, "reroll:0,1", result_id="group-reroll")
    (event,) = events(life, "charge_roll_resolved")
    assert isinstance(event.payload, dict)
    roll = ChargeRollResult.from_payload(
        cast(ChargeRollResultPayload, event.payload["roll_result"])
    )
    assert roll.request.unit_instance_id == group
    assert roll.value <= 6
    (replacement,) = roll.roll_state.rerolls
    assert replacement.selected_indices == (0, 1)
    assert replacement.replacement_result.spec.expression.quantity == 2
    if after.decision_type == "select_charge_targets":
        choose(session, "decline_charge_targets", result_id="finish-group")
    assert state.stratagem_use_records_for_player("player-a") == (use,)
    assert len(events(life, "interrupted_charge_completed")) == 1
    assert len(events(life, "charge_phase_completed")) == 1
    exact_restore(life)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="group-heroic")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


def test_beast_handler_loses_only_leading_reroll_on_last_bodyguard_death() -> None:
    """Start with a wounded Beast. Witchfire kills it before Slimux intervenes."""
    from tests.fight_completion_helpers import submit_completion_request
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import submit as shoot
    from tests.support.section15_fixtures import request, submit
    from warhammer40k_core.engine.command_points import CommandPointSourceKind
    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplicationProgress,
        continue_mortal_wound_application,
        model_by_id,
    )
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    life, units = formation_scene(
        config=replace(_config(attached=True), private_rng_seed="01" * 32),
        origins={
            "horticulous-slimux": Pose.at(29.5, 55),
            "beasts-of-nurgle": Pose.at(33, 55),
            "belakor": Pose.at(38.5, 55),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    state = life.state
    assert state is not None
    (beast,) = units["beasts-of-nurgle"].own_model_ids()
    (bearer,) = units["horticulous-slimux"].own_model_ids()
    leader = units["horticulous-slimux"].unit_instance_id
    group = f"attached-unit:{units['beasts-of-nurgle'].unit_instance_id}"
    attacker = units["belakor"].unit_instance_id
    prior = continue_mortal_wound_application(
        state=state,
        decisions=life.decision_controller,
        request_id="fixture:prior-damage",
        progress=MortalWoundApplicationProgress.start(
            application_id="fixture:prior-damage",
            source_rule_id="fixture:prior-wounds",
            source_context={"source_kind": "fixture"},
            target_unit_instance_id=group,
            defender_player_id="player-a",
            mortal_wounds=6,
            spill_over=False,
            priority_model_ids=(beast,),
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id="player-b",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=BattlePhase.SHOOTING,
                source_step="fixture",
            ),
        ),
    )
    assert prior.request is None
    assert prior.application is not None
    assert model_by_id(state=state, model_instance_id=beast).current_wounds == 1
    assert not events(life, "model_destroyed")
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    permission = charge_reroll_permission_for_unit(
        state=state,
        unit_instance_id=group,
        player_id="player-a",
        ability_index=runtime_content_bundle(life).ability_indexes_by_player_id["player-a"],
    )
    assert permission is not None
    assert (
        permission.source_id == f"{_SOURCE}:{leader}:{_SOURCE}:clause:001:conditional-rule:reroll"
    )
    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    grant = choose(session, attacker, result_id="select-attacker")
    assert grant.decision_type == "select_shooting_unit_grant"
    choose(session, "decline_shooting_unit_grant", result_id="decline-grant")
    declaration = choose(session, "normal", result_id="select-normal")
    (row,) = (
        item
        for item in weapon_rows(declaration)
        if item["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    )
    result = shoot(session, [row], [group], "normal")
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    for index in range(24):
        pending = begin(session)
        if pending.decision_type == "select_charging_unit":
            assert pending.actor_id == "player-b"
            assert state.current_battle_phase is BattlePhase.CHARGE
            break
        assert state.current_battle_phase is BattlePhase.SHOOTING
        if pending.decision_type == "use_stratagem":
            choose(session, "decline_stratagem_window", result_id=f"decline-{index}")
        else:
            submit_completion_request(session)
    else:
        pytest.fail("Shooting did not yield to the opponent's Charge phase")
    (death,) = events(life, "model_destroyed")
    assert payload_object(death.payload)["model_instance_id"] == beast
    assert payload_object(death.payload)["source_rules_unit_instance_id"] == attacker
    assert not events(life, "healing_resolved")
    for snapshot in (life, exact_restore(life)):
        current = snapshot.state
        assert current is not None
        assert current.battlefield_state is not None
        assert beast in current.battlefield_state.removed_model_ids
        view = rules_unit_view_by_id(state=current, unit_instance_id=leader)
        assert view.unit_instance_id == group
        assert [c.unit.unit_instance_id for c in view.rules_present_components] == [leader]
        assert [model.model_instance_id for model in view.alive_models()] == [bearer]
        assert (
            charge_reroll_permission_for_unit(
                state=current,
                unit_instance_id=group,
                player_id="player-a",
                ability_index=runtime_content_bundle(snapshot).ability_indexes_by_player_id[
                    "player-a"
                ],
            )
            == permission
        )
    assert state.command_point_total("player-a") == 1
    window = choose(session, "complete_charge_phase", result_id="decline-enemy-charge")
    assert window.decision_type == "submit_stratagem_target_proposal"
    assert window.actor_id == "player-a"
    discount = request(
        submit(session, window, group, effect={"mode": "into_the_fray"}, player="player-a")
    )
    assert discount.decision_type == "select_stratagem_cost_modifier_option"
    assert payload_object(discount.payload)["source_rule_id"] == _SOURCE
    assert payload_object(discount.payload)["target_unit_instance_id"] == group
    assert [o.option_id for o in discount.options] == ["use_discount"]
    interrupt = choose(session, "use_discount", result_id="pay")
    assert interrupt.decision_type == "select_charging_unit"
    assert interrupt.actor_id == "player-a"
    assert [o.option_id for o in interrupt.options] == [group]
    (use,) = state.stratagem_use_records_for_player("player-a")
    assert use.stratagem_id == "heroic-intervention"
    assert use.target_binding.target_unit_instance_id == group
    assert use.command_point_cost == 1
    assert use.command_point_modifier_source_ids == (_SOURCE,)
    assert use.command_point_transaction_id
    assert state.command_point_total("player-a") == 0
    # Under 19.04 the original surviving Leader keeps its own grant.
    offer = choose(session, group, result_id="survivor-charge")
    assert offer.decision_type == "select_dice_reroll"
    assert offer.actor_id == "player-a"
    assert tuple(o.option_id for o in offer.options) == ("decline", "reroll:0,1")
    assert payload_object(offer.payload)["permission"] == permission.to_payload()
    assert not events(life, "charge_roll_resolved")
    exact_restore(life)
    after = choose(session, "decline", result_id="survivor-decline")
    assert after.decision_type != "select_dice_reroll"
    (event,) = events(life, "charge_roll_resolved")
    roll = ChargeRollResult.from_payload(
        cast(ChargeRollResultPayload, payload_object(event.payload)["roll_result"])
    )
    assert roll.request.unit_instance_id == group
    assert not roll.roll_state.rerolls
    if after.decision_type == "select_charge_targets":
        choose(session, "decline_charge_targets", result_id="finish-intervention")
    assert len(events(life, "interrupted_charge_completed")) == 1
    assert len(events(life, "charge_phase_completed")) == 1
    exact_restore(life)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="lost-bodyguard")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


def test_grotesque_regeneration_excludes_wounded_attached_leader_after_precision() -> None:
    """Branch from one Epic Challenge allocation. Only a surviving Beast is healed."""
    from tests.epic_challenge_helpers import epic_proposal, epic_request, submit_epic
    from tests.fight_completion_helpers import submit_completion_request
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section12_fixtures import melee_payload
    from warhammer40k_core.engine.boundary_sequencing import boundary_context
    from warhammer40k_core.engine.command_points import CommandPointSourceKind
    from warhammer40k_core.engine.damage_allocation import model_by_id
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    life, units = formation_scene(
        config=replace(_config(attached=True), private_rng_seed="02" * 32),
        origins={
            "horticulous-slimux": Pose.at(29.5, 55),
            "beasts-of-nurgle": Pose.at(33, 55),
            "belakor": Pose.at(25, 55),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    assert life.state is not None
    life.state.gain_command_points(
        player_id="player-b",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    (leader,) = units["horticulous-slimux"].own_model_ids()
    (beast,) = units["beasts-of-nurgle"].own_model_ids()
    (attacker,) = units["belakor"].own_model_ids()
    attached = "attached-unit:" + units["beasts-of-nurgle"].unit_instance_id
    window = boundary_context(life.state, TimingTriggerKind.END_PHASE).timing_window
    session = formation_session(life)
    offer = epic_request(session, player="player-b")
    submit_epic(session, offer, epic_proposal(offer, model_id=attacker))
    request = begin(session)
    assert request.decision_type == "submit_melee_declaration"
    assert request.actor_id == "player-b"
    sweep = "000001148:the-blade-of-shadows:sweep"
    (row,) = (
        item
        for item in weapon_rows(request)
        if item["model_instance_id"] == attacker and item["weapon_profile_id"] == sweep
    )
    assert row["engaged_target_unit_instance_ids"] == [attached]
    assert row["wargear_id"] == "000001148:the-blade-of-shadows"
    weapon = row["weapon_instance_id"]
    assert isinstance(weapon, str)
    assert weapon
    payload = payload_object(melee_payload(request, attack=False))
    assert payload["unit_instance_id"] == units["belakor"].unit_instance_id
    payload["declarations"] = [
        {
            "attacker_model_instance_id": attacker,
            "weapon_instance_id": weapon,
            "wargear_id": row["wargear_id"],
            "weapon_profile_id": sweep,
            "selected_weapon_ability_ids": [],
            "target_allocations": [{"target_unit_instance_id": attached}],
        }
    ]
    result = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="sweep", payload=payload
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    precision = begin(session)
    assert precision.decision_type == "select_precision_allocation"
    select = f"allocation-group:character:{leader}"
    saved = session.to_persistence_payload()
    for option, victim, initial in ((select, leader, 10), ("decline_precision", beast, 7)):
        branch = LocalGameSession.from_persistence_payload(saved)
        assert branch.to_persistence_payload() == saved
        assert begin(branch) == precision
        current = branch.lifecycle
        for index in range(40):
            pending = begin(branch)
            ends = [
                record
                for record in events(current, "timing_window_resolved")
                if payload_object(record.payload)["timing_window"] == window.to_payload()
            ]
            if ends:
                break
            if pending.decision_type == "select_precision_allocation":
                assert pending.actor_id == "player-b"
                assert {o.option_id for o in pending.options} == {select, "decline_precision"}
                context = payload_object(payload_object(pending.payload)["attack_context"])
                assert context["attacker_model_instance_id"] == attacker
                assert context["attacking_unit_instance_id"] == units["belakor"].unit_instance_id
                assert context["target_unit_instance_id"] == attached
                assert context["weapon_instance_id"] == weapon
                assert context["weapon_profile_id"] == sweep
                choose(branch, option, result_id=f"allocate-sweep-{index}")
            else:
                submit_completion_request(branch)
        else:
            pytest.fail("Did not resolve the original Fight end window")
        (end,) = ends
        records = current.decision_controller.event_log.records
        damage = [
            record
            for record in events(current, "attack_sequence_step")
            if (step := payload_object(record.payload))["step"] == "damage"
            and (packet := payload_object(step["payload"]))["weapon_profile_id"] == sweep
            and packet["damage_application"] is not None
        ]
        assert 0 < len(damage) < initial, (
            victim,
            [
                payload_object(record.payload)["payload"]
                for record in events(current, "attack_sequence_step")
                if payload_object(record.payload)["step"] == "damage"
            ],
        )
        for index, event in enumerate(damage, 1):
            hit = payload_object(payload_object(event.payload)["payload"])
            application = payload_object(hit["damage_application"])
            assert application["model_instance_id"] == victim
            assert application["wounds_lost"] == 1
            assert application["final_wounds_remaining"] == initial - index
        assert records.index(damage[-1]) < records.index(end)
        heals = events(current, "healing_resolved")
        if victim == leader:
            assert not heals
        else:
            (resolution,) = heals
            assert records.index(damage[-1]) < records.index(resolution) < records.index(end)
            effect = payload_object(payload_object(resolution.payload)["effect"])
            assert effect["source_rule_id"] == (
                "40k-app:v1008:chaos-daemons:beasts-of-nurgle:000001134:grotesque-regeneration"
            )
            assert effect["target_unit_instance_id"] == attached
            steps = effect["resolved_steps"]
            assert isinstance(steps, list)
            assert len(steps) == effect["amount"] == len(damage)
            assert all(payload_object(item)["model_instance_id"] == beast for item in steps)
        for snapshot in (current, exact_restore(current)):
            assert snapshot.state is not None
            slimux = model_by_id(state=snapshot.state, model_instance_id=leader)
            assert slimux.current_wounds == (10 - len(damage) if victim == leader else 10)
            assert model_by_id(state=snapshot.state, model_instance_id=beast).current_wounds == 7
        replay = ReplayRunner.from_payload(
            branch.replay_artifact(artifact_id=f"regen-{victim}")
        ).run()
        assert replay.reproduced_exactly
        assert (
            replay.reproduced_decision_count == branch.decision_record_count() - FORMATION_DECISIONS
        )


def test_slimux_primary_and_extra_attacks_keep_their_own_critical_effects() -> None:
    from tests.epic_challenge_helpers import submit_all_melee
    from tests.support.section02_consumers import payload_object, payload_text
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section12_fixtures import decline_moves, select_fight
    from warhammer40k_core.core.weapon_profiles import AbilityDescriptor
    from warhammer40k_core.engine.lethal_hits import (
        AUTO_WOUND_OPTION_ID,
        ROLL_TO_WOUND_OPTION_ID,
        SELECT_LETHAL_HIT_WOUND_DECISION_TYPE,
    )

    life, units = formation_scene(
        config=replace(_config(attached=False), private_rng_seed="04" * 32),
        origins={
            "horticulous-slimux": Pose.at(29.5, 55),
            "beasts-of-nurgle": Pose.at(36, 55),
            "belakor": Pose.at(25, 55),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    session = formation_session(life)
    assert decline_moves(session).decision_type == "select_fight_activation"
    leader = units["horticulous-slimux"]
    (bearer,) = leader.own_model_ids()
    target = units["belakor"].unit_instance_id
    (victim,) = units["belakor"].own_model_ids()
    declaration = select_fight(session, leader.unit_instance_id)
    if declaration.decision_type == "select_fight_unit_grant":
        declaration = choose(session, "decline_fight_unit_grant", result_id="no-grant")
    assert declaration.decision_type == "submit_melee_declaration"
    assert declaration.actor_id == "player-a"
    maw = "000001466:acidic-maw:1"
    shears = "000001466:lopping-shears:1"
    rows = weapon_rows(declaration)
    issued = {payload_text(r["weapon_profile_id"]): r for r in rows}
    assert len(rows) == len(issued) == 2
    assert set(issued) == {maw, shears}
    assert len({payload_text(r["weapon_instance_id"]) for r in rows}) == 2
    for key, attacks, skill, strength, ap, keywords, ability in (
        (
            maw,
            2,
            4,
            7,
            -4,
            ["Devastating Wounds", "Extra Attacks"],
            AbilityDescriptor.devastating_wounds(),
        ),
        (shears, 4, 3, 6, -2, ["Lethal Hits"], AbilityDescriptor.lethal_hits()),
    ):
        row = issued[key]
        assert row["model_instance_id"] == bearer
        assert row["engaged_target_unit_instance_ids"] == [target]
        assert row["is_extra_attacks"] is (key == maw)
        assert row["fixed_attacks"] == attacks
        profile = payload_object(row["weapon_profile"])
        assert profile["profile_id"] == key
        assert profile["source_ids"] == ["40k-app:v1008:chaos-daemons:horticulous-slimux"]
        assert profile["keywords"] == keywords
        assert profile["abilities"] == [ability.to_payload()]
        assert profile["damage_profile"] == {"fixed_damage": 3, "dice_expression": None}
        assert payload_object(profile["skill"])["final"] == skill
        assert payload_object(profile["strength"])["final"] == strength
        assert payload_object(profile["armor_penetration"])["final"] == ap
    submit_all_melee(session, declaration)
    (accepted,) = events(life, "melee_declaration_accepted")
    record = payload_object(accepted.payload)
    assert record["request_id"] == declaration.request_id
    declarations = payload_object(record["proposal"])["declarations"]
    assert isinstance(declarations, list)
    assert sorted(payload_text(payload_object(d)["weapon_profile_id"]) for d in declarations) == [
        maw,
        shears,
    ]
    for value in declarations:
        declared = payload_object(value)
        assert declared["attacker_model_instance_id"] == bearer
        weapon = issued[payload_text(declared["weapon_profile_id"])]
        assert declared["weapon_instance_id"] == weapon["weapon_instance_id"]
        assert declared["target_allocations"] == [{"target_unit_instance_id": target}]

    lethal: set[str] = set()
    for index in range(16):
        if events(life, "attack_sequence_completed"):
            break
        pending = begin(session)
        if pending.decision_type == SELECT_LETHAL_HIT_WOUND_DECISION_TYPE:
            assert pending.actor_id == "player-a"
            context = payload_object(pending.payload)
            assert context["sequence_id"] == record["attack_sequence_id"]
            assert context["weapon_profile_id"] == shears
            assert context["attacker_model_instance_id"] == bearer
            assert context["target_unit_instance_id"] == target
            assert {o.option_id for o in pending.options} == {
                AUTO_WOUND_OPTION_ID,
                ROLL_TO_WOUND_OPTION_ID,
            }
            attack = payload_text(context["attack_context_id"])
            assert attack not in lethal
            lethal.add(attack)
            option = AUTO_WOUND_OPTION_ID
        else:
            assert pending.decision_type in {
                "select_attack_weapon_group",
                "select_attack_allocation_order",
                "select_resolve_target_unit",
                "select_damage_allocation_model",
                "select_mortal_wound_model",
            }
            option = pending.options[0].option_id
        choose(session, option, result_id=f"paired-{index}")
    assert len(events(life, "attack_sequence_completed")) == 1
    steps = [payload_object(event.payload) for event in events(life, "attack_sequence_step")]
    assert all(s["sequence_id"] == record["attack_sequence_id"] for s in steps)
    hits = {
        payload_text(s["attack_context_id"]): payload_object(s["payload"])
        for s in steps
        if s["step"] == "hit"
    }
    wounds = {
        payload_text(s["attack_context_id"]): payload_object(s["payload"])
        for s in steps
        if s["step"] == "wound"
    }
    assert sum(h["weapon_profile_id"] == shears for h in hits.values()) == 4
    assert sum(h["weapon_profile_id"] == maw for h in hits.values()) == 2
    assert len(lethal) == 2
    assert lethal == {
        key for key, h in hits.items() if h["weapon_profile_id"] == shears and h["critical"]
    }
    assert lethal == {key for key, w in wounds.items() if w["skipped"]}
    for key in lethal:
        assert wounds[key]["successful"] is True
        assert wounds[key]["critical"] is False
        assert wounds[key]["unmodified_roll"] is None
    maw_hits = {key for key, h in hits.items() if h["weapon_profile_id"] == maw and h["critical"]}
    assert len(maw_hits) == 2
    assert {payload_text(wounds[key]["weapon_profile_id"]) for key in maw_hits} == {maw}
    assert [wounds[key]["unmodified_roll"] for key in sorted(maw_hits)] == [6, 2]
    (critical,) = [key for key in maw_hits if wounds[key]["critical"]]
    (deferred,) = events(life, "devastating_wounds_mortal_wounds_applied")
    packet = payload_object(deferred.payload)
    assert packet["source_rule_id"] == "weapon-ability:devastating-wounds"
    assert packet["attack_context_ids"] == [critical]
    assert packet["target_unit_instance_id"] == target
    applications = payload_object(packet["mortal_wound_application"])["applications"]
    assert isinstance(applications, list)
    assert len(applications) == 3
    for application in applications:
        damage = payload_object(application)
        assert damage["model_instance_id"] == victim
        assert damage["wounds_lost"] == 1
        assert damage["damage_kind"] == "mortal"
    exact_restore(life)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="slimux-paired")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


@pytest.mark.parametrize(
    ("x", "in_range"), [(20, True), (18, False)], ids=["leader-only", "outside"]
)
def test_shroud_of_flies_on_attached_slimux_against_psychic_ignores_cover(
    x: int, in_range: bool
) -> None:
    from tests.support.section02_consumers import payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import accepted_pools, submit
    from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
    from warhammer40k_core.engine.shooting_targets import BENEFIT_OF_COVER_RULE_ID
    from warhammer40k_core.engine.stealth import rules_unit_stealth_sources
    from warhammer40k_core.geometry.measurement import DistanceMeasurementContext

    life, units = formation_scene(
        config=replace(_config(attached=True, gnarlmaw=True), private_rng_seed="01" * 32),
        origins={
            "horticulous-slimux": Pose.at(29.5, 55),
            "beasts-of-nurgle": Pose.at(33, 55),
            "belakor": Pose.at(40.5, 55),
            "feculent-gnarlmaw": Pose.at(x, 55),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    leader = units["horticulous-slimux"]
    beast = units["beasts-of-nurgle"]
    fort = units["feculent-gnarlmaw"]
    attached = "attached-unit:" + beast.unit_instance_id
    assert life.state is not None
    (emitter,) = present_geometry_models_for_rules_unit(
        state=life.state, unit_instance_id=fort.unit_instance_id
    )
    assert (emitter.model_id,) == fort.own_model_ids()
    distances = {
        model.model_id: DistanceMeasurementContext.from_models(
            emitter, model
        ).closest_distance_inches()
        for model in present_geometry_models_for_rules_unit(
            state=life.state, unit_instance_id=attached
        )
    }
    (slimux_id,) = leader.own_model_ids()
    (beast_id,) = beast.own_model_ids()
    assert set(distances) == {slimux_id, beast_id}
    # All three footprints face along x. The owner-provided Gnarlmaw proxy
    # spans 120 mm along this axis, Slimux 105 mm and the Beast 60 mm.
    assert isclose(distances[slimux_id], 29.5 - x - (120 + 105) / 50.8, rel_tol=0, abs_tol=1e-9)
    assert isclose(distances[beast_id], 33 - x - (120 + 60) / 50.8, rel_tol=0, abs_tol=1e-9)
    assert (distances[slimux_id] <= 6) is in_range
    assert distances[beast_id] > 6
    inventory = rules_unit_stealth_sources(
        state=life.state,
        target_unit_instance_id=attached,
        runtime_modifier_registry=runtime_content_bundle(life).runtime_modifier_registry,
    )
    if in_range:
        source = "40k-app:v1008:chaos-daemons:feculent-gnarlmaw:000001470:shroud-of-flies-aura"
        sources = payload_object(inventory)["sources"]
        assert sources == [
            {
                "source_id": source,
                "binding_id": f"catalog-ir:datasheet:{fort.unit_instance_id}:{source}:"
                "clause:001:model-ability-grant",
                "model_ids": sorted((*leader.own_model_ids(), *beast.own_model_ids())),
            }
        ]
    else:
        assert inventory is None

    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    grant = choose(session, units["belakor"].unit_instance_id, result_id="select-attacker")
    assert grant.decision_type == "select_shooting_unit_grant"
    choose(session, "decline_shooting_unit_grant", result_id="decline-grant")
    declaration = choose(session, "normal", result_id="select-normal")
    (row,) = (
        item
        for item in weapon_rows(declaration)
        if item["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    )
    keywords = payload_object(row["weapon_profile"])["keywords"]
    assert isinstance(keywords, list)
    assert "Psychic" in keywords
    assert "Ignores Cover" in keywords
    status = submit(session, [row], [attached], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    (pool,) = accepted_pools(session)
    assert pool["target_unit_instance_id"] == attached

    # Core 24.18 leaves Stealth operative. The shooter may still ignore the
    # detrimental Psychic skill modifier separately for each attack.
    for index in range(9 if in_range else 0):
        request = begin(session)
        assert request.actor_id == "player-b"
        assert request.decision_type == "select_psychic_attack_modifier_ignores"
        assert {o.option_id for o in request.options} == {
            "ignore-detrimental-modifiers",
            "keep-all-modifiers",
        }
        context = payload_object(request.payload)
        assert context["target_unit_instance_id"] == attached
        assert context["attacker_model_instance_id"] == row["model_instance_id"]
        assert context["weapon_profile_id"] == row["weapon_profile_id"]
        assert context["skill_modifier"] == 1
        assert context["hit_roll_modifier"] == 0
        modifiers = context["modifiers"]
        assert isinstance(modifiers, list)
        (snapshot,) = modifiers
        entry = payload_object(snapshot)
        assert entry["kind"] == "skill"
        assert payload_object(entry["modifier"])["source_id"] == BENEFIT_OF_COVER_RULE_ID
        choose(session, "keep-all-modifiers", result_id=f"keep-{index}")
    assert begin(session).decision_type != "select_psychic_attack_modifier_ignores"
    hits = [
        payload_object(step["payload"])
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "hit"
    ]
    assert [hit["target_number"] for hit in hits] == [3 if in_range else 2] * 9
    exact_restore(life)
    artifact = session.replay_artifact(artifact_id="gnarlmaw-stealth")
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly


def test_rotigus_deluge_follows_the_enemy_attached_unit_out_of_range() -> None:
    from tests.factions.chaos_daemons.movement import move_formation
    from warhammer40k_core.core.attributes import Characteristic
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.engine.movement_budget_modifiers import (
        MovementBudgetModifierContext,
        model_movement_characteristic,
    )
    from warhammer40k_core.engine.primary_mission_objective_control_authority import (
        resolve_checkpoint_objective_control,
    )
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.tournament import current_tournament_muster
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

    base = _config(attached=True)
    ours, theirs = base.army_muster_requests
    assert theirs.warlord_selection is not None
    assert ours.force_disposition_id == "take-and-hold"
    assert base.army_catalog is not None
    # Shadow Legion excludes Rotigus. Use Daemonic Incursion on both sides.
    opponent = replace(
        theirs,
        points_source_package_id=None,
        unit_points=(),
        force_disposition_id=ours.force_disposition_id,
        detachment_selection=ours.detachment_selection,
        unit_selections=(
            UnitMusterSelection(
                unit_selection_id="rotigus",
                datasheet_id="000001465",
                model_profile_selections=(ModelProfileSelection("000001465:rotigus-epic-hero", 1),),
            ),
        ),
        warlord_selection=replace(
            theirs.warlord_selection,
            unit_selection_id="rotigus",
            model_profile_id="000001465:rotigus-epic-hero",
        ),
    )
    points = calculate_mfm_army_points(catalog=base.army_catalog, request=opponent)
    (line,) = points.unit_lines
    assert line.total_points == 270
    opponent = replace(
        opponent,
        points_source_package_id=ours.points_source_package_id,
        unit_points=points.roster_unit_point_values(),
    )
    layout = "take-and-hold-vs-take-and-hold-layout-1"
    mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
    config = replace(
        base,
        army_muster_requests=(ours, opponent),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=mash.mission_pack,
            mission_pool_entry_id="mission-" + layout,
            terrain_layout_id=layout,
            attacker_player_id=ours.player_id,
            attacker_force_disposition_id=ours.force_disposition_id,
            defender_player_id=opponent.player_id,
            defender_force_disposition_id=opponent.force_disposition_id,
        ),
    )
    life, units = formation_scene(
        config=config,
        origins={
            "rotigus": Pose.at(9, 3),
            "horticulous-slimux": Pose.at(18, 3),
            "beasts-of-nurgle": Pose.at(21.5, 3),
        },
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id=ours.player_id,
    )
    source = units["rotigus"]
    (aura,) = (
        a for a in source.datasheet_abilities if a.ability_id == "000001465:deluge-of-nurgle-aura"
    )
    assert aura.source_id == (
        "data-package:core-v2:monster-mash-reviewed-datasheets:2026-11-v995:"
        "Datasheets_abilities:000001465:7"
    )
    (card,) = (
        c
        for c in mfm_2026_12.source_audit().observations
        if c.source_id == "faction-app:chaos-daemons:datasheet:rotigus"
    )
    assert card.app_version == "1008"
    assert aura.effect_description == (
        'While an enemy unit is within 6" of this model, subtract 2 from the Move characteristic '
        "and subtract 1 from the Objective Control characteristic of models in that unit."
    )
    assert aura.effect_description in card.operative_text
    group = "attached-unit:" + units["beasts-of-nurgle"].unit_instance_id
    (leader,) = units["horticulous-slimux"].own_model_ids()
    (guard,) = units["beasts-of-nurgle"].own_model_ids()

    def check(current: GameLifecycle, *, active: bool) -> None:
        state = current.state
        assert state is not None
        (emitter,) = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=source.unit_instance_id
        )
        recipients = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=group
        )
        assert {model.model_id for model in recipients} == {leader, guard}
        in_range = {m.model_id for m in recipients if emitter.range_to(m) <= 6}
        assert in_range == ({leader} if active else set())
        registry = runtime_content_bundle(current).runtime_modifier_registry
        for uid, expected in (
            (source.unit_instance_id, {emitter.model_id: (7, 5)}),
            (group, {leader: (6, 2), guard: (6, 3)}),
        ):
            view = rules_unit_view_by_id(state=state, unit_instance_id=uid)
            assert view.unit_instance_id == uid
            assert {m.model_instance_id for m in view.alive_models()} == set(expected)
            penalty = int(active and uid == group)
            for model in view.alive_models():
                mid = model.model_instance_id
                move, oc = expected[mid]
                movement = model_movement_characteristic(model)
                assert movement.final == move
                assert model.characteristic(Characteristic.OBJECTIVE_CONTROL).final == oc
                assert (
                    registry.modified_movement_inches(
                        MovementBudgetModifierContext(state, uid, mid, movement)
                    )
                    == move - 2 * penalty
                )
                resolved = resolve_checkpoint_objective_control(
                    state=state,
                    unit_instance_id=uid,
                    model=model,
                    runtime_modifier_registry=registry,
                )
                assert resolved.final == oc - penalty

    session = formation_session(life)
    selection = begin(session)
    assert selection.actor_id == ours.player_id
    assert selection.decision_type == "select_movement_unit"
    assert group in {option.option_id for option in selection.options}
    check(session.lifecycle, active=True)
    check(exact_restore(session.lifecycle), active=True)
    action = choose(session, group, result_id="deluge-group")
    assert action.decision_type == "select_movement_action"
    proposal = choose(session, "normal_move", result_id="deluge-normal")
    assert proposal.decision_type == "submit_movement_proposal"
    status = move_formation(session, proposal, 2.0)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    check(session.lifecycle, active=False)
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    check(restored.lifecycle, active=False)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="deluge-exit")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert (
        replay.reproduced_decision_count == restored.decision_record_count() - FORMATION_DECISIONS
    )
    assert replay.reproduced_decision_count == 3


@pytest.mark.parametrize("inside", [True, False])
def test_seed_the_garden_grants_shadow_to_the_slimux_area_at_movement_end(inside: bool) -> None:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        army_rule,
    )
    from warhammer40k_core.engine.mission_terrain import (
        mission_logical_terrain_areas,
        model_intersects_logical_terrain_area,
    )
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )

    config = _config(attached=False)
    life, units = formation_scene(
        config=config,
        origins={
            "horticulous-slimux": Pose.at(34, 17.7 if inside else 16.4),
            "beasts-of-nurgle": Pose.at(39, 27.9),
            "belakor": Pose.at(40.5, 55),
        },
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    if inside:
        from tests.factions.chaos_daemons.december_game import assert_selected_datasheet_binding
        from warhammer40k_core.engine.faction_content.runtime_evidence import (
            RuntimeEvidenceProvider,
        )
        from warhammer40k_core.engine.timing_windows import TimingTriggerKind

        ability = "000001466:seed-the-garden-of-nurgle"
        source_id = "40k-app:v1008:chaos-daemons:horticulous-slimux:" + ability
        bundle = runtime_content_bundle(life)
        registry = bundle.turn_end_hook_registry
        (hook,) = (h for h in registry.bindings if h.hook_id == source_id + ":area")
        rest = tuple(h for h in registry.bindings if h != hook)
        assert_selected_datasheet_binding(
            config,
            bundle,
            datasheet_id="000001466",
            ability_id=ability,
            source=source_id,
            provider=RuntimeEvidenceProvider.TURN_END_HOOK,
            invalid=tuple(
                replace(
                    bundle,
                    turn_end_hook_registry=replace(registry, bindings=changed),
                    # Rebuild only this hook's derived event entry from the changed registry.
                    hook_bindings_by_event={
                        event: tuple(entry for entry in bindings if entry.binding != hook)
                        for event, bindings in bundle.hook_bindings_by_event.items()
                    },
                )
                for changed in (
                    rest,
                    (*rest, replace(hook, source_id=source_id + ":drift")),
                    (*rest, replace(hook, trigger_kind=TimingTriggerKind.END_TURN)),
                    (*rest, replace(hook, history_validator=None)),
                )
            ),
        )
    state = life.state
    assert state is not None
    assert state.mission_setup is not None
    source = units["horticulous-slimux"].unit_instance_id
    (slimux,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=source)
    inside_areas = [
        a
        for a in mission_logical_terrain_areas(state.mission_setup)
        if model_intersects_logical_terrain_area(slimux, area=a)
    ]
    other = units["beasts-of-nurgle"].unit_instance_id
    (beast,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=other)
    (area,) = [
        a
        for a in mission_logical_terrain_areas(state.mission_setup)
        if model_intersects_logical_terrain_area(beast, area=a)
    ]
    assert inside_areas == ([area] if inside else [])
    assert len(area.members) == 2
    assert not army_rule.unit_within_shadow_of_chaos(
        state=state, player_id="player-a", unit_instance_id=other
    )
    assert area.logical_terrain_area_id.endswith("contact-icon-06")
    assert not army_rule.unit_within_shadow_of_chaos(
        state=state, player_id="player-a", unit_instance_id=source
    )
    session = formation_session(life)
    request = begin(session)
    for i, unit in enumerate((source, units["beasts-of-nurgle"].unit_instance_id)):
        assert request.decision_type == "select_movement_unit", request
        action = choose(session, unit, result_id=f"pick-{i}")
        assert action.decision_type == "select_movement_action"
        request = choose(session, "remain_stationary", result_id=f"stay-{i}")
    assert state.current_battle_phase == BattlePhase.SHOOTING, request
    assert len(events(life, "arrival_terrain_area_established")) == int(inside)
    restored = exact_restore(life)
    assert restored.state is not None
    for check in (state, restored.state):
        for recipient in (source, other):
            assert (
                army_rule.unit_within_shadow_of_chaos(
                    state=check, player_id="player-a", unit_instance_id=recipient
                )
                is inside
            )
    result = ReplayRunner.from_payload(session.replay_artifact(artifact_id="garden")).run()
    assert result.reproduced_exactly
    assert result.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS
    from tests.factions.chaos_daemons.garden_authority import check_garden_history

    alternative = next(
        a.logical_terrain_area_id
        for a in mission_logical_terrain_areas(state.mission_setup)
        if a != area
    )
    check_garden_history(restored, other, inside, area.logical_terrain_area_id, alternative)

    if inside:
        from tests.factions.chaos_daemons.garden_authority import check_garden_departure

        check_garden_departure(
            session,
            request,
            source,
            other,
            units["belakor"].unit_instance_id,
            area.logical_terrain_area_id,
        )


@pytest.mark.parametrize("clear", [False, True])
def test_seed_the_garden_warp_rifts_requires_whole_footprint_at_arrival(clear: bool) -> None:
    from tests.factions.chaos_daemons.garden_authority import check_warp_rifts

    check_warp_rifts(_config(attached=False), clear=clear)
