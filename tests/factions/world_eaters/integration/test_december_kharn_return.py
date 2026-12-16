"""December Vehicle Zerkers subsets. One attached Kharn and one lone casualty."""

from dataclasses import replace
from typing import cast

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import SETUP, assert_exact_replay
from tests.factions.world_eaters.vehicle_zerkers import config_for_vehicles
from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.phase13b_shooting_declaration_helpers import _proposal_from_request
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.destruction_provenance import (
    DestructionAttackKind,
    ModelDestructionAttribution,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LEADER = "vehicles-b:kharn-the-betrayer"
GUARD = "vehicles-a:khorne-berzerkers-1"
GUN = "vehicles-a:forgefiend-1"
CANNON = "000002638:ectoplasma-cannon:standard"


def _config() -> GameConfig:
    cfg = config_for_vehicles()
    assert cfg.army_catalog is not None
    base = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))
    requests: list[ArmyMusterRequest] = []
    for side, ids in (("a", ("forgefiend-1", "khorne-berzerkers-1")), ("b", ())):
        units = tuple(
            u for u in base.units if u.selection.unit_selection_id in ("kharn-the-betrayer", *ids)
        )
        leader = units[0].selection
        army = replace(
            base,
            army_list_id=f"frenzy-{side}",
            units=units,
            declared_total_points=sum(u.declared_points for u in units),
            attachment_declarations=base.attachment_declarations if side == "a" else (),
            dedicated_transport_manifests=(),
            enhancement_assignments=(),
            detachment_selection=replace(base.detachment_selection, enhancement_ids=()),
            force_disposition_id="purge-the-foe",
            warlord_selection=WarlordSelection(
                leader.model_profile_selections[0].model_profile_id,
                1,
                leader.unit_selection_id,
                "frenzy-warlord",
            ),
            provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=cfg.army_catalog,
                army_list=army,
                points_source_package=prices.source_package(),
                army_id=f"vehicles-{side}",
                player_id=f"player-{side}",
            )
        )
    layout = "purge-the-foe-vs-purge-the-foe-layout-3"
    return replace(
        cfg,
        private_rng_seed="02" * 32,
        army_muster_requests=tuple(requests),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=current_tournament_mission_pack(),
            mission_pool_entry_id="mission-" + layout,
            terrain_layout_id=layout,
            attacker_player_id="player-a",
            attacker_force_disposition_id="purge-the-foe",
            defender_player_id="player-b",
            defender_force_disposition_id="purge-the-foe",
        ),
    )


def _pose(index: int, player: str, model: str) -> Pose:
    if player == "player-b":
        return Pose.at(36.85, 58)
    if ":forgefiend-" in model:
        return Pose.at(11.5, 58)
    return Pose.at(1.25 + 1.5 * (index % 4), 56.1 + 1.5 * (index // 4))


def _volley(request: DecisionRequest) -> JsonValue:
    assert isinstance(request.payload, dict)
    params = request.payload["proposal_request"]
    assert isinstance(params, dict)
    weapons = params["available_weapons"]
    assert isinstance(weapons, list)
    proposal = _proposal_from_request(request=request, target_unit_id=LEADER)
    (first,) = proposal.declarations
    assert len(weapons) == 3
    assert all(isinstance(w, dict) and w["weapon_profile_id"] == CANNON for w in weapons)
    return validate_json_value(
        replace(
            proposal,
            declarations=tuple(
                replace(first, weapon_instance_id=cast(str, w["weapon_instance_id"]))
                for w in weapons
                if isinstance(w, dict)
            ),
        ).to_payload()
    )


def test_kharn_returns_after_ectoplasma_volley_and_replays() -> None:
    session = LocalGameSession()
    session.start(_config())
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    mover = ""
    original = None
    for i in range(64):
        request = pending_request(session)
        family = request.decision_type
        ids = [o.option_id for o in request.options]
        assert state.battle_round <= 1
        payload: JsonValue = None
        option = ""
        if family == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=_pose
            )
        elif family == "submit_stratagem_target_proposal":
            payload = choices.generate_payload(request=request)
        elif family in ("resolve_sequencing_order", "select_deployment_unit"):
            option = ids[0]
        elif state.stage is not GameLifecycleStage.BATTLE:
            option = SETUP[family]
        elif family == "select_movement_unit":
            mover = option = ids[0]
        elif family == "select_movement_action":
            option = "normal_move" if mover == GUN else "remain_stationary"
        elif family == "submit_movement_proposal":
            move = MovementProposalRequest.from_decision_request_payload(request.payload)
            path = straight_line_witness_for_unit(
                session.lifecycle, unit_instance_id=mover, dx=9.85
            )
            payload = validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=move.request_id,
                    proposal_kind=move.proposal_kind,
                    unit_instance_id=mover,
                    movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
                    witness=path,
                    movement_mode=MovementMode.NORMAL.value,
                    fall_back_mode=None,
                ).to_payload()
            )
        elif family == "select_shooting_type":
            option = "normal"
        elif family == "select_shooting_unit":
            option = GUN if GUN in ids else "complete_shooting_phase"
        elif family == "submit_shooting_declaration":
            assert state.battlefield_state is not None
            assert original is None
            original = state.battlefield_state.unit_placement_by_id(LEADER)
            (attachment,) = state.starting_attached_unit_records
            assert attachment.bodyguard_unit_instance_id == GUARD
            assert attachment.leader_unit_instance_ids == ("vehicles-a:kharn-the-betrayer",)
            payload = _volley(request)
        elif family == "submit_return_on_death_placement":
            assert original is not None
            break
        elif family == "select_dice_reroll":
            assert request.actor_id == "player-a"
            assert ids == ["decline", "reroll:0"]
            option = "reroll:0"
        else:
            option = choices.choose_option(request=request)
        if payload is None:
            status = session.submit_option(
                request_id=request.request_id, result_id=f"frenzy:{i}", option_id=option
            )
        else:
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=f"frenzy:{i}", payload=payload
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, str(status.payload)[-1000:]
    else:
        raise AssertionError("No phase-end return")
    assert request.actor_id == "player-b"
    assert state.current_battle_phase == BattlePhase.SHOOTING
    (casualty,) = original.model_placements
    assert state.battlefield_state is not None
    assert state.battlefield_state.model_placement_or_none(casualty.model_instance_id) is None
    (pending,) = state.pending_return_on_death
    assert pending.destroyed_model_instance_id == casualty.model_instance_id
    assert pending.source_ability_id == "000002622:berzerker-frenzy"
    assert pending.source_rule_id == "faction-app:world-eaters:datasheet:kharn-the-betrayer"
    assert not pending.resolved
    events = session.lifecycle.decision_controller.event_log.records
    (death,) = (e for e in events if e.event_type == "model_destroyed")
    assert isinstance(death.payload, dict)
    assert death.payload["model_instance_id"] == casualty.model_instance_id
    attribution = ModelDestructionAttribution.from_model_destroyed_payload(death.payload)
    assert attribution.destroying_player_id == "player-a"
    assert attribution.source_rules_unit_instance_id == GUN
    (gunner,) = state.army_definitions[0].source_unit_by_id(GUN).own_models
    assert attribution.source_model_instance_id == gunner.model_instance_id
    attack = attribution.destruction_provenance
    assert attack.attack_kind is DestructionAttackKind.RANGED
    assert attack.source_weapon_profile is not None
    # The grouped volley keeps the source profile on its synthetic attack carrier.
    assert f"weapon-profile:{CANNON}" in attack.source_weapon_profile.source_ids
    assert attack.attack_context_id is not None
    (capture,) = (e.payload for e in events if e.event_type == "return_on_death_pending_created")
    assert isinstance(capture, dict)
    assert capture["model_destroyed_event_id"] == death.event_id
    (roll,) = (e.payload for e in events if e.event_type == "return_on_death_roll_resolved")
    assert isinstance(roll, dict)
    assert roll["pending_id"] == pending.pending_id
    assert roll["success_threshold"] == 2
    assert roll["success"] is True
    checkpoint = session.to_persistence_payload()
    resumed = LocalGameSession.from_persistence_payload(checkpoint)
    assert resumed.to_persistence_payload() == checkpoint
    status = resumed.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=f"frenzy:{i}",
        payload=validate_json_value(
            {"submission_kind": family, "attempted_placement": original.to_payload()}
        ),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    after = resumed.lifecycle.state
    assert after is not None
    assert after.battlefield_state is not None
    assert after.battlefield_state.unit_placement_by_id(LEADER) == original
    assert after.army_definitions[1].source_unit_by_id(LEADER).own_models[0].current_wounds == 3
    assert after.pending_return_on_death_by_id(pending.pending_id).resolved
    (completed,) = (
        e.payload
        for e in resumed.lifecycle.decision_controller.event_log.records
        if e.event_type == "return_on_death_set_back_up_completed"
    )
    assert isinstance(completed, dict)
    assert completed["request_id"] == request.request_id
    assert completed["phase"] == "shooting"
    assert completed["unit_instance_id"] == LEADER
    assert_exact_replay(resumed)
