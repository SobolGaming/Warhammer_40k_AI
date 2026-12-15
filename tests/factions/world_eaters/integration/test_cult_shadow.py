"""Native shooting and Fight reactions on the December Priority Assets battlefield."""

from dataclasses import replace

import pytest
from tests.charge_distance_helpers import select_targets
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    SETUP,
    assert_exact_replay,
    config_for_cult,
)
from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.phase13b_shooting_declaration_helpers import _proposal_from_request
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import StratagemDefinition as Card
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.core_stratagem_effects import effect_kind
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    rule,
)
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.melee_distance_effects import PHASE_MELEE_TARGETING_DISTANCE
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    ProposalKind,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)

TARGET = "cult-b:goremongers"
SHOOTER = "cult-a:kharn-the-betrayer"


def _shooting_config() -> GameConfig:
    config = config_for_cult()
    catalog = config.army_catalog
    assert catalog is not None
    base = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    (leader,) = (u for u in base.units if u.selection.unit_selection_id == "kharn-the-betrayer")
    (profile,) = leader.selection.model_profile_selections
    (guard,) = (
        u
        for u in config.army_muster_requests[0].unit_selections
        if u.unit_selection_id == "goremongers"
    )
    squad = PlayerArmyListUnit(selection=guard, declared_points=70)
    requests: list[ArmyMusterRequest] = []
    for side, units in (("a", (leader,)), ("b", (leader, squad))):
        army = replace(
            base,
            army_list_id=f"cult-shooting-{side}",
            units=units,
            declared_total_points=sum(u.declared_points for u in units),
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            detachment_selection=replace(
                base.detachment_selection, detachment_ids=(cult.DETACHMENT,)
            ),
            force_disposition_id="priority-assets",
            warlord_selection=WarlordSelection(
                profile.model_profile_id,
                1,
                leader.selection.unit_selection_id,
                "cult-shooting:warlord",
            ),
            provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_list=army,
                points_source_package=prices.source_package(),
                army_id=f"cult-{side}",
                player_id=f"player-{side}",
            )
        )
    return replace(config, army_muster_requests=tuple(requests))


def _deployment(index: int, player: str, model: str) -> Pose:
    if ":goremongers:" in model:
        # A clear lane beside the western edge, outside both deployment zones.
        return Pose.at(0.82 + 1.34 * (index % 2), 31.05 - 1.34 * (index // 2))
    return Pose.at(1.0, 41.2) if player == "player-a" else Pose.at(36, 5)


def _walk_into_charge_range(session: LocalGameSession, request: DecisionRequest) -> JsonValue:
    move = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert move.unit_instance_id == SHOOTER
    path = straight_line_witness_for_unit(session.lifecycle, unit_instance_id=SHOOTER, dy=-6.6)
    return validate_json_value(
        MovementProposalPayload(
            proposal_request_id=move.request_id,
            proposal_kind=move.proposal_kind,
            unit_instance_id=SHOOTER,
            movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
            movement_mode=MovementMode.NORMAL.value,
            witness=path,
            fall_back_mode=None,
        ).to_payload()
    )


def _charge(session: LocalGameSession, request: DecisionRequest, result_id: str) -> None:
    move = select_targets(session, request, (TARGET,), result_id="q7-target")
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    (model,) = state.battlefield_state.unit_placement_by_id(SHOOTER).model_placements
    # End on the Blood Herald's 32 mm base with Khârn's 40 mm base.
    contact = Pose.at(0.82, 31.05 + 36 / 25.4)
    proposal = ChargeMoveProposal(
        proposal_request_id=move.request_id,
        proposal_kind=ProposalKind.CHARGE_MOVE,
        unit_instance_id=SHOOTER,
        movement_phase_action="charge_move",
        movement_mode=MovementMode.CHARGE,
        charge_target_unit_instance_ids=(TARGET,),
        witness=PathWitness.for_paths(((model.model_instance_id, (model.pose, contact)),)),
    )
    status = session.submit_parameterized_payload(
        request_id=move.request_id,
        result_id=result_id,
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload


def _start_combat(session: LocalGameSession, *, charge: bool) -> None:
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    for index in range(28):
        request = pending_request(session)
        family = request.decision_type
        result_id = f"q7:{index}" if charge else f"shot:{request.request_id}"
        assert not state.stratagem_use_records
        assert all(cult.SHADOW.stratagem_id not in o.option_id for o in request.options)
        if family == "select_charge_targets":
            assert charge
            _charge(session, request, result_id)
            return
        if family == "submit_shooting_declaration":
            assert not charge
            proposal = _proposal_from_request(
                request=request,
                target_unit_id=TARGET,
                weapon_profile_id="000002622:plasma-pistol:standard",
            )
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=validate_json_value(proposal.to_payload()),
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            return
        if request.is_parameterized_submission_request():
            payload: JsonValue
            if family == "submit_deployment_placement":
                payload = deployment_placement_payload_for_request(
                    session.lifecycle, request=request, pose_factory=_deployment
                )
            elif family == "submit_movement_proposal":
                assert charge
                payload = _walk_into_charge_range(session, request)
            else:
                payload = choices.generate_payload(request=request)
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=result_id, payload=payload
            )
        else:
            if family in ("resolve_sequencing_order", "select_deployment_unit"):
                option = request.options[0].option_id
            elif state.stage is not GameLifecycleStage.BATTLE:
                option = SETUP[family]
            elif isinstance(request.payload, dict) and request.payload.get("hook_id") == rule.HOOK:
                option = f"{rule.HOOK}:decline"
            elif family == "select_movement_action" and charge:
                option = "normal_move"
            elif family == "select_triggered_movement":
                option = "decline_triggered_movement"
            elif family == "select_charging_unit":
                assert charge
                option = SHOOTER
            elif family == "select_shooting_unit" and not charge:
                option = SHOOTER
            elif family == "select_shooting_type":
                option = ShootingType.NORMAL.value
            else:
                option = choices.choose_option(request=request)
            status = session.submit_option(
                request_id=request.request_id, result_id=result_id, option_id=option
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    pytest.fail("The native combat declaration was never offered.")


def test_shadow_reacts_only_to_the_declared_target_and_expires_after_shooting() -> None:
    session = LocalGameSession()
    session.start(_shooting_config())
    _start_combat(session, charge=False)
    state = session.lifecycle.state
    assert state is not None
    request = pending_request(session)
    assert request.actor_id == "player-b"
    assert request.decision_type == "use_stratagem"
    (option,) = (o.option_id for o in request.options if cult.SHADOW.stratagem_id in o.option_id)
    assert option.endswith(TARGET)
    checkpoint = session.to_persistence_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        session.submit_option(
            request_id=request.request_id,
            result_id="shadow:invalid",
            option_id=option.replace(TARGET, "cult-b:kharn-the-betrayer"),
        )
    assert session.to_persistence_payload() == checkpoint
    before = state.command_point_total("player-b")
    result = session.submit_option(
        request_id=request.request_id, result_id="shadow:paid", option_id=option
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID
    assert state.command_point_total("player-b") == before - 1
    (use,) = state.stratagem_use_records
    assert use.source_id == cult.SHADOW.source_id
    assert use.targeted_unit_instance_ids == (TARGET,)
    assert use.effects_resolved
    assert use.command_point_transaction_id
    (effect,) = (e for e in state.persisting_effects if e.source_rule_id == use.source_id)
    assert effect.target_unit_instance_ids == (TARGET,)
    payload = effect.effect_payload
    assert isinstance(payload, dict)
    assert payload["threshold"] == payload["attack_threshold"] == 6
    assert payload["occasion_id"] == use.use_id
    for player in ("player-a", "player-b"):
        (record,) = session.view(viewer_player_id=player)["public_stratagem_use_records"]
        assert isinstance(record, dict)
        assert record["stratagem_id"] == cult.SHADOW.stratagem_id
        assert record["command_point_cost"] == 1
    for _ in range(24):
        next_request = pending_request(session)
        if next_request.decision_type == "select_charging_unit":
            break
        assert all(cult.SHADOW.stratagem_id not in o.option_id for o in next_request.options)
        submit_fixture_request(session, next_request)
    else:
        pytest.fail("Pistol resolution did not reach the Charge phase.")
    assert all(e.source_rule_id != use.source_id for e in state.persisting_effects)
    assert_exact_replay(session)


@pytest.fixture(scope="module")
def fight_window() -> JsonValue:
    session = LocalGameSession()
    session.start(_shooting_config())
    _start_combat(session, charge=True)
    state = session.lifecycle.state
    assert state is not None
    for _ in range(5):
        request = pending_request(session)
        assert state.current_battle_phase is BattlePhase.FIGHT
        if request.decision_type == "use_stratagem":
            assert request.actor_id == "player-b"
            assert state.command_point_total("player-b") == 1
            assert {o.option_id for o in request.options} == {
                "decline_stratagem_window",
                f"use-stratagem:{cult.HORDE.stratagem_id}:target:{TARGET}",
                f"use-stratagem:{cult.FAIL.stratagem_id}:target:{TARGET}",
            }
            return session.to_persistence_payload()
        assert request.decision_type == "submit_movement_proposal"
        submit_fixture_request(session, request)
    pytest.fail("The engaged Goremongers never received their Fight window.")


def _choose_fight_card(session: LocalGameSession, *, card: str | None) -> None:
    request = pending_request(session)
    assert request.decision_type == "use_stratagem"
    opt = "decline_stratagem_window"
    if card is not None:
        opt = f"use-stratagem:{card}:target:{TARGET}"
        before = session.to_persistence_payload()
        with pytest.raises(DecisionError, match="finite action space"):
            session.submit_option(
                request_id=request.request_id,
                result_id="fight:wrong-unit",
                option_id=opt.replace(TARGET, "cult-b:kharn-the-betrayer"),
            )
        assert session.to_persistence_payload() == before
    status = session.submit_option(
        request_id=request.request_id, result_id=f"fight:{request.request_id}", option_id=opt
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload


def test_fight_decline_preserves_cp_and_allows_later_shadow(fight_window: JsonValue) -> None:
    session = LocalGameSession.from_persistence_payload(fight_window)
    assert session.to_persistence_payload() == fight_window
    _choose_fight_card(session, card=None)
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-b") == 1
    assert not state.stratagem_use_records
    for _ in range(6):
        request = pending_request(session)
        if request.decision_type == "use_stratagem" and request.actor_id == "player-b":
            break
        submit_fixture_request(session, request)
    else:
        pytest.fail("No post-declaration reaction for the targeted Goremongers.")
    assert {o.option_id for o in request.options} == {
        "decline_stratagem_window",
        f"use-stratagem:{cult.SHADOW.stratagem_id}:target:{TARGET}",
    }
    _choose_fight_card(session, card=cult.SHADOW.stratagem_id)
    (use,) = state.stratagem_use_records
    assert use.source_id == cult.SHADOW.source_id
    assert use.phase is BattlePhase.FIGHT
    assert use.targeted_unit_instance_ids == (TARGET,)
    assert state.command_point_total("player-b") == 0
    assert_exact_replay(session)


@pytest.mark.parametrize("card", [cult.HORDE, cult.FAIL], ids=["horde", "fail"])
def test_fight_payment_survives_enemy_attacks_and_expires(
    fight_window: JsonValue, card: Card
) -> None:
    session = LocalGameSession.from_persistence_payload(fight_window)
    _choose_fight_card(session, card=card.stratagem_id)
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-b") == 0
    (use,) = state.stratagem_use_records
    assert use.source_id == card.source_id
    assert use.effects_resolved
    assert use.command_point_transaction_id
    assert use.command_point_cost == 1
    assert use.targeted_unit_instance_ids == (TARGET,)
    (effect,) = (e for e in state.persisting_effects if e.source_rule_id == card.source_id)
    assert effect_kind(effect) == (
        PHASE_MELEE_TARGETING_DISTANCE if card == cult.HORDE else card.source_id
    )
    armed = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(armed)
    assert session.to_persistence_payload() == armed
    state = session.lifecycle.state
    assert state is not None
    declarations: list[str] = []
    rerolls = 0
    for _ in range(100):
        request = pending_request(session)
        if state.current_battle_phase is not BattlePhase.FIGHT:
            break
        family = request.decision_type
        ids = tuple(o.option_id for o in request.options)
        assert all(card.stratagem_id not in key for key in ids)
        if family == "select_damage_allocation_model" and request.actor_id == "player-b":
            # Retain both a front-rank fighter and a third-rank model within 3 inches.
            option = next((key for key in reversed(ids) if not key.endswith(":004")), ids[-1])
        elif family == "use_stratagem":
            option = "decline_stratagem_window"
        elif family == "select_dice_reroll" and request.actor_id == "player-b":
            assert card == cult.FAIL
            assert ids == ("reroll:0",)
            assert isinstance(request.payload, dict)
            permission = request.payload["permission"]
            assert isinstance(permission, dict)
            assert permission["source_id"] == card.source_id
            assert request.payload["current_values"] == [1]
            option = ids[0]
            rerolls += 1
        else:
            if family == "submit_melee_declaration":
                proposal = MeleeDeclarationProposalRequest.from_decision_request(request)
                declarations.append(proposal.unit_instance_id)
                if proposal.unit_instance_id == TARGET:
                    third_rank = [
                        w
                        for w in proposal.available_weapons
                        if isinstance(w, dict)
                        and w["model_instance_id"] == f"{TARGET}:000004076:goremongers:004"
                    ]
                    assert third_rank
                    for weapon in third_rank:
                        assert weapon["engaged_target_unit_instance_ids"] == (
                            [SHOOTER] if card == cult.HORDE else []
                        )
            submit_fixture_request(session, request)
            continue
        status = session.submit_option(
            request_id=request.request_id,
            result_id=f"combat:{request.request_id}",
            option_id=option,
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    else:
        pytest.fail("The Fight phase did not complete.")
    assert declarations == [SHOOTER, TARGET]
    if card == cult.FAIL:
        assert rerolls > 0
    assert state.active_player_id == "player-b"
    assert all(e.source_rule_id != card.source_id for e in state.persisting_effects)
    assert_exact_replay(session)
