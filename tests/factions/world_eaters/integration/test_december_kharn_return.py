"""December Vehicle Zerkers subsets for Khârn as leader and lone casualty."""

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


def _config(*, melee: bool = False) -> GameConfig:
    cfg = config_for_vehicles()
    assert cfg.army_catalog is not None
    base = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))
    requests: list[ArmyMusterRequest] = []
    sides = (
        (("a", ("kharn-the-betrayer", "khorne-berzerkers-1")), ("b", ("angron",)))
        if melee
        else (
            ("a", ("kharn-the-betrayer", "forgefiend-1", "khorne-berzerkers-1")),
            ("b", ("kharn-the-betrayer",)),
        )
    )
    for side, ids in sides:
        units = tuple(u for u in base.units if u.selection.unit_selection_id in ids)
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
                army_id=("army-alpha" if side == "a" else "army-beta")
                if melee
                else f"vehicles-{side}",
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


def test_legendary_killer_requires_melee_rerolls_for_the_bodyguard() -> None:
    from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase15c_fight_order_helpers import fight_lifecycle
    from tests.support.faction_batch01 import events

    from warhammer40k_core.core.dice import DiceRollState, DiceRollStatePayload
    from warhammer40k_core.engine.faction_content.common import payload_object

    (card,) = (
        c
        for c in prices.source_audit().observations
        if c.source_id == "faction-app:world-eaters:datasheet:kharn-the-betrayer"
    )
    assert card.app_version == "1008"
    assert card.capture_sha256 == "d18f07cc1f557829ae418d29c5090caa527ed59b3c2aa9accf42fc573a78f2f2"
    assert (
        "Legendary Killer\n\nWhile this model is leading a unit, each time a model in that unit "
        "makes a melee attack, re-roll a Hit roll of 1 and re-roll a Wound roll of 1."
    ) in card.operative_text
    # The December catalog retains the reviewed earlier RuleIR source attribution.
    source_id = "40k.app:995:world-eaters:kharn-the-betrayer:legendary-killer"
    cfg = _config(melee=True)
    mission = cfg.mission_setup
    assert mission is not None
    cfg = replace(
        cfg,
        mission_setup=replace(
            mission,
            battlefield_layout_id=None,
            terrain_layout_id="kharn-open",
            deployment_map_id="kharn-open",
            terrain_features=(),
            terrain_areas=(),
            objective_terrain_areas=(),
        ),
    )
    leader = "kharn-the-betrayer"
    squad = "khorne-berzerkers-1"
    life, units = fight_lifecycle(
        config=cfg,
        game_id=cfg.game_id,
        alpha_unit_ids=(leader, squad),
        enemy_unit_ids=("angron",),
        origins={},
        poses_by_unit_key={
            "angron": (Pose.at(10, 12),),
            leader: (Pose.at(11.1, 15),),
            squad: tuple(Pose.at(x, 12 + 1.5 * i) for x in (12.8, 14.3) for i in range(-2, 3)),
        },
        turn_player_id="player-a",
        record_deployment=True,
    )
    assert life.state is not None
    assert all(a.roster_legality_report.is_legal for a in life.state.army_definitions)
    (ability,) = (
        a for a in units[leader].datasheet_abilities if a.ability_id == "000002622:legendary-killer"
    )
    assert ability.source_id == source_id
    # Rule 19.04 retains this grant when the last Bodyguard is removed.
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle

    from warhammer40k_core.core.range_profiles import RangeProfileKind
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext

    survivor = GameLifecycle.from_payload(life.to_payload())
    assert survivor.state is not None
    group = "attached-unit:" + units[squad].unit_instance_id
    for index, model in enumerate(units[squad].own_model_ids()):
        destroy_models_with_recorded_mortal_wounds(
            state=survivor.state,
            decisions=survivor.decision_controller,
            unit_instance_id=group,
            model_instance_ids=(model,),
            application_id=f"guard-loss-{index}",
            destroying_player_id="player-b",
        )
    restored = GameLifecycle.from_payload(survivor.to_payload())
    assert restored.state is not None
    registry = runtime_content_bundle(restored).runtime_modifier_registry
    (bearer,) = units[leader].own_models
    assert cfg.army_catalog is not None
    melee = next(
        profile
        for item in cfg.army_catalog.wargear
        if item.wargear_id in bearer.wargear_ids
        for profile in item.weapon_profiles
        if profile.range_profile.kind is RangeProfileKind.MELEE
    )
    for step in ("hit", "wound"):
        roll_type = f"attack_sequence.{step}"
        check = AttackRerollPermissionContext(
            state=restored.state,
            player_id="player-a",
            attacking_unit_instance_id=group,
            attacker_model_instance_id=bearer.model_instance_id,
            target_unit_instance_id=units["angron"].unit_instance_id,
            source_phase=BattlePhase.FIGHT,
            roll_type=roll_type,
            timing_window=roll_type,
            weapon_profile=melee,
        )
        (grant,) = registry.attack_reroll_permission_contexts(check)
        assert not registry.attack_reroll_permission_contexts(
            replace(check, attacker_model_instance_id=units[squad].own_model_ids()[0])
        )
        assert grant.permission.mandatory
        assert grant.source_payload["source_rule_id"] == source_id
        assert grant.source_payload[f"conditional_{step}_reroll"] == {
            "reroll_unmodified_values": [1]
        }

    for checkpoint, prefix in ((restored, "000002622:"), (life, "000002627:")):
        game = session_from_casualty_checkpoint(checkpoint)
        accepted: dict[str, str] = {}
        for _ in range(40):
            request = pending_request(game)
            assert not events(game, "attack_sequence_completed")
            if request.decision_type != "select_dice_reroll":
                submit_gameplay_request(game, request)
                continue
            assert request.actor_id == "player-a"
            assert [o.option_id for o in request.options] == ["reroll:0"]
            payload = payload_object(request.payload)
            assert payload["current_values"] == [1]
            assert payload_object(payload["permission"])["mandatory"] is True
            roll = payload["roll_type"]
            assert isinstance(roll, str)
            assert roll in ("attack_sequence.hit", "attack_sequence.wound")
            context = payload_object(payload["attack_context"])
            assert context["phase"] == "fight"
            assert context["unit_instance_id"] == "attached-unit:" + units[squad].unit_instance_id
            weapon = context["weapon_profile_id"]
            assert isinstance(weapon, str)
            assert weapon.startswith(prefix), weapon
            source = payload_object(context["source_payload"])
            assert source["source_rule_id"] == source_id
            assert source["source_unit_instance_id"] == units[leader].unit_instance_id
            assert source[f"conditional_{roll.split('.')[1]}_reroll"] == {
                "reroll_unmodified_values": [1]
            }
            if not accepted:
                game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
                assert pending_request(game) == request
            result = game.submit_option(
                request_id=request.request_id,
                option_id="reroll:0",
                result_id="required:" + request.request_id,
            )
            assert result.status_kind is not LifecycleStatusKind.INVALID, result.to_payload()
            accepted[request.request_id] = roll
            if len(set(accepted.values())) == 2:
                break
        assert set(accepted.values()) == {"attack_sequence.hit", "attack_sequence.wound"}
        for row in events(game, "dice_reroll_resolved"):
            dice = DiceRollState.from_payload(cast(DiceRollStatePayload, row))
            (reroll,) = dice.rerolls
            assert accepted.pop(reroll.request_id) == dice.original_result.spec.roll_type
            assert dice.original_result.values == (1,)
            assert reroll.selected_indices == (0,)
            assert dice.current_values == reroll.replacement_result.values
        assert not accepted
        assert_exact_replay(game)
