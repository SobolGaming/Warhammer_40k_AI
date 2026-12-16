"""Maulerfiend charge and melee thresholds under the December Vehicle Zerkers catalog."""

from dataclasses import replace
from math import inf, nextafter
from typing import cast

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
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.core.weapon_profiles import AbilityKind
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    rule,
)
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    ProposalKind,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleStage,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.wargear_selections import WargearBearerAssignment, WargearSelection
from warhammer40k_core.engine.weapon_abilities import weapon_ability_int_value
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload, parameter_payload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)

TARGET = "cult-a:angron"
MAULER = "cult-b:maulerfiend-1"
SOURCE = "faction-app:world-eaters:datasheet:maulerfiend"
JULY = "gw-11e-world-eaters-maulerfiend-datasheet-2026-07:datasheet:000002639"
CUTTER = "000002639:magma-cutter"
FISTS = "000002639:maulerfiend-fists:standard"
LASHERS = "000002639:lasher-tendrils:standard"
INFANTRY = "cult-a:khorne-berzerkers-1"
TALONS = "talons-of-butchery"


def test_maulerfiend_compiled_rules_against_december_card() -> None:
    (card,) = (o for o in prices.vehicle_audit().observations if o.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "be1b7c6e0b043d62691d0bb53908525110df10c3013af9016adb2e4ff1fe090f"
    catalog, _ = prices.roster_catalog("vehicle-zerkers")
    sheet = catalog.datasheet_by_id("000002639")
    for suffix, ordinal in (("the-scent-of-blood", 3), ("savage-exaltation", 4)):
        (ability,) = (a for a in sheet.abilities if a.ability_id == f"000002639:{suffix}")
        assert ability.source_id == SOURCE
        description = ability.effect_description
        assert description
        assert f"{ability.name}\n\n{description}\n" in card.operative_text
        ir = RuleIR.from_payload(cast(RuleIRPayload, ability.rule_ir_payload))
        assert ir.source_id == f"{JULY}:{ordinal}"
        charge = ordinal == 3
        if charge:
            # July retained list markers and different case and half-strength punctuation.
            assert (
                ir.normalized_text.replace(" - ", " ")
                .replace("Half-strength", "Half strength")
                .casefold()
                == " ".join(description.split()).casefold()
            )
        else:
            assert ir.normalized_text == description
        assert len(ir.clauses) == 2
        for priority, (clause, threshold) in enumerate(
            zip(ir.clauses, ("starting", "half"), strict=True), 1
        ):
            assert clause.unsupported_reason is None
            assert clause.target is not None
            assert clause.target.kind == ("this_unit" if charge else "this_model")
            (condition,) = clause.conditions
            (effect,) = clause.effects
            assert condition.kind == "target_constraint"
            assert effect.kind == "modify_dice_roll"
            gate = {
                "target_allegiance": "enemy",
                "target_constraint": f"target_unit_below_{threshold}_strength",
            }
            if charge:
                assert parameter_payload(condition.parameters) == {
                    **gate,
                    "gate_subject": "nearby_unit",
                    "distance_inches": 9,
                    "relationship": "any_unit_within_distance_of_this_unit",
                }
                assert parameter_payload(effect.parameters) == {
                    "delta": priority,
                    "roll_type": "charge",
                    "modifier_priority": priority,
                    "modifier_exclusive_group": "scent-of-blood-charge-modifier",
                }
            else:
                roll = "hit" if priority == 1 else "wound"
                assert clause.trigger is not None
                assert clause.trigger.kind == "dice_roll"
                assert parameter_payload(clause.trigger.parameters) == {"roll_type": roll}
                assert parameter_payload(condition.parameters) == {
                    **gate,
                    "gate_subject": "attack_target",
                    "relationship": "this_model_makes_attack",
                }
                assert parameter_payload(effect.parameters) == {
                    "delta": 1,
                    "roll_type": roll,
                    "weapon_scope": "melee",
                }


def _config(seed: str, *, talons: bool = False) -> GameConfig:
    cfg = config_for_cult(titanic=True)
    assert cfg.army_catalog is not None
    base = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))
    swap = WargearSelection(
        option_id="000002639:magma-cutters:option-1",
        model_profile_id="000002639:maulerfiend",
        wargear_ids=(CUTTER,),
        bearer_assignments=(WargearBearerAssignment(CUTTER, 1, 1),),
    )
    requests: list[ArmyMusterRequest] = []
    defenders = ("kharn-the-betrayer", "khorne-berzerkers-1") if talons else ("angron",)
    disposition = "purge-the-foe" if talons else "priority-assets"
    for side, ids in (("a", defenders), ("b", ("kharn-the-betrayer", "maulerfiend-1"))):
        units = tuple(
            replace(
                u, selection=replace(u.selection, wargear_selections=(swap,)), declared_points=140
            )
            if not talons and u.selection.datasheet_id == "000002639"
            else u
            for u in base.units
            if u.selection.unit_selection_id in ids
        )
        (leader,) = (u for u in units if u.selection.unit_selection_id == ids[0])
        upgrades = tuple(
            x
            for x in base.enhancement_assignments
            if talons and side == "b" and x.enhancement_id == TALONS
        )
        army = replace(
            base,
            army_list_id=f"cult-mauler-{side}",
            units=units,
            declared_total_points=sum(u.declared_points for u in units),
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            enhancement_assignments=upgrades,
            detachment_selection=replace(
                base.detachment_selection,
                detachment_ids=base.detachment_selection.detachment_ids
                if talons
                else (cult.DETACHMENT,),
                enhancement_ids=tuple(x.enhancement_id for x in upgrades),
            ),
            force_disposition_id=disposition,
            warlord_selection=WarlordSelection(
                leader.selection.model_profile_selections[0].model_profile_id,
                1,
                ids[0],
                "cult-warlord",
            ),
            provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=cfg.army_catalog,
                army_list=army,
                points_source_package=prices.source_package(),
                army_id=f"cult-{side}",
                player_id=f"player-{side}",
            )
        )
    layout = f"{disposition}-vs-{disposition}-layout-3"
    return replace(
        cfg,
        private_rng_seed=seed * 32,
        army_muster_requests=tuple(requests),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=current_tournament_mission_pack(),
            mission_pool_entry_id=f"mission-{layout}",
            terrain_layout_id=layout,
            attacker_player_id="player-a",
            attacker_force_disposition_id=disposition,
            defender_player_id="player-b",
            defender_force_disposition_id=disposition,
        ),
    )


def _melee_payload(request: DecisionRequest) -> JsonValue:
    m = MeleeDeclarationProposalRequest.from_decision_request(request)
    assert m.unit_instance_id == MAULER
    assert all(isinstance(w, dict) and w["weapon_profile_id"] == FISTS for w in m.available_weapons)
    (weapon,) = (
        w for w in m.available_weapons if isinstance(w, dict) and w["weapon_profile_id"] == FISTS
    )
    return validate_json_value(
        {
            "proposal_request_id": m.request_id,
            "proposal_kind": m.proposal_kind,
            "player_id": m.actor_id,
            "battle_round": m.battle_round,
            "unit_instance_id": m.unit_instance_id,
            "source_decision_request_id": m.source_decision_request_id,
            "source_decision_result_id": m.source_decision_result_id,
            "declarations": [
                {
                    "attacker_model_instance_id": weapon["model_instance_id"],
                    "weapon_instance_id": weapon["weapon_instance_id"],
                    "wargear_id": weapon["wargear_id"],
                    "weapon_profile_id": weapon["weapon_profile_id"],
                    "target_allocations": [{"target_unit_instance_id": TARGET}],
                }
            ],
        }
    )


def _shooting_payload(request: DecisionRequest) -> JsonValue:
    proposal = _proposal_from_request(
        request=request, target_unit_id=TARGET, weapon_profile_id=f"{CUTTER}:standard"
    )
    assert isinstance(request.payload, dict)
    params = request.payload["proposal_request"]
    assert isinstance(params, dict)
    weapons = params["available_weapons"]
    assert isinstance(weapons, list)
    cutters = tuple(
        w["weapon_instance_id"]
        for w in weapons
        if isinstance(w, dict) and w["weapon_profile_id"] == f"{CUTTER}:standard"
    )
    assert len(cutters) == 2
    assert cutters[0] != cutters[1]
    (declaration,) = proposal.declarations
    return validate_json_value(
        replace(
            proposal,
            declarations=tuple(
                replace(declaration, weapon_instance_id=cast(str, instance)) for instance in cutters
            ),
        ).to_payload()
    )


def _deployment(i: int, player: str, model: str) -> Pose:
    if player == "player-a":
        if model.startswith(INFANTRY + ":"):
            return Pose.at(13.0 - 1.5 * (i % 5), 58 - 1.5 * (i // 5))
        return Pose.at(12, 58) if model.startswith(TARGET + ":") else Pose.at(2.5, 3)
    if ":maulerfiend-" in model:
        return Pose.at(38.55, 58)
    return Pose.at(41.5, 3)


def _attack(
    session: LocalGameSession,
    seed: str,
    wounds: int | None,
    *,
    remaining: int | None = None,
    gap: float | None = None,
    talons: bool = False,
) -> None:
    target = INFANTRY if talons else TARGET
    session.start(_config(seed, talons=talons))
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    mover = ""
    shot = False
    advance = -11.8
    if gap is not None:
        end_x = 20 + 110 / 25.4 + gap
        # The first representable endpoint measures one ULP short at nine inches.
        # Advance the endpoint one float and verify exact equality after movement.
        advance = (nextafter(end_x, inf) if gap == 9 else end_x) - 38.55
    for i in range(120):
        if gap is not None and any(
            e.event_type == "charge_roll_resolved"
            for e in session.lifecycle.decision_controller.event_log.records
        ):
            return
        if state.current_battle_phase == BattlePhase.FIGHT and any(
            event.event_type == "attack_sequence_completion_state_recorded"
            and isinstance(event.payload, dict)
            and event.payload["source_phase"] == "fight"
            and event.payload["attacking_unit_instance_id"] == MAULER
            for event in session.lifecycle.decision_controller.event_log.records
        ):
            return
        request = pending_request(session)
        family = request.decision_type
        ids = [o.option_id for o in request.options]
        assert state.battle_round <= 1
        assert not state.stratagem_use_records
        payload: JsonValue = None
        option = ""
        if family == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=_deployment
            )
        elif family == "submit_stratagem_target_proposal":
            payload = choices.generate_payload(request=request)
        elif family in ("resolve_sequencing_order", "select_deployment_unit"):
            option = ids[0]
        elif state.stage is not GameLifecycleStage.BATTLE:
            option = SETUP[family]
        elif isinstance(request.payload, dict) and request.payload.get("hook_id") == rule.HOOK:
            option = f"{rule.HOOK}:decline"
        elif talons and family == "select_faction_rule_fight_phase_start_option":
            # Decline Rampaging Terrors before testing the two melee profiles.
            option = choices.choose_option(request=request)
        elif family == "select_movement_unit":
            option = ids[0]
            mover = option
        elif family == "select_movement_action":
            option = "normal_move" if mover in (MAULER, target) else "remain_stationary"
        elif (
            family == "submit_movement_proposal"
            and state.current_battle_phase == BattlePhase.MOVEMENT
        ):
            move = MovementProposalRequest.from_decision_request_payload(request.payload)
            assert move.unit_instance_id == mover
            path = straight_line_witness_for_unit(
                session.lifecycle,
                unit_instance_id=mover,
                dx={target: 6.0 if talons else 8.0, MAULER: advance}[mover],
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

        elif family == "select_shooting_unit" and MAULER in ids and not shot and not talons:
            option = MAULER if remaining is None else "complete_shooting_phase"
            shot = remaining is None
        elif family == "submit_shooting_declaration":
            payload = _shooting_payload(request)
        elif family == "select_charging_unit":
            if remaining is not None and MAULER in ids:
                assert wounds is not None
                # Isolate roll thresholds without depending on random cutter damage.
                for army, uid, hp in (
                    (state.army_definitions[0], target, wounds),
                    (state.army_definitions[1], MAULER, remaining),
                ):
                    (recipient,) = army.source_unit_by_id(uid).own_models
                    apply_direct_mortal_wounds_to_unit(
                        state=state,
                        decisions=session.lifecycle.decision_controller,
                        application_id=f"fixture:prior-damage:{uid}",
                        source_rule_id="fixture:prior-damage",
                        source_context={"source_kind": "fixture_preexisting_casualties"},
                        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                            state=state,
                            destroying_player_id="player-b" if uid == target else "player-a",
                            source_rules_unit_instance_id=None,
                            source_model_instance_id=None,
                            destruction_source_kind=DestructionSourceKind.ABILITY,
                            action_phase=BattlePhase.CHARGE,
                            source_step="fixture_preexisting_casualties",
                        ),
                        target_unit_instance_id=uid,
                        mortal_wounds=recipient.initial_wounds - hp,
                    )
                    assert (
                        state.army_definitions[0 if uid == target else 1]
                        .source_unit_by_id(uid)
                        .own_models[0]
                        .current_wounds
                        == hp
                    )
            option = MAULER if MAULER in ids else "complete_charge_phase"
        elif family == "select_charge_targets":
            assert talons or shot or remaining is not None
            assert request.actor_id == "player-b"
            enemy = state.army_definitions[0].source_unit_by_id(target)
            if talons:
                assert len(enemy.alive_own_models()) == 10
            else:
                assert enemy.own_models[0].wounds_remaining == wounds
            assert "decline_charge_targets" in ids
            (choice,) = (o for o in request.options if o.option_id != "decline_charge_targets")
            assert isinstance(choice.payload, dict)
            assert choice.payload["target_ids"] == [target]
            with pytest.raises(DecisionError, match="finite action space"):
                session.submit_option(
                    request_id=request.request_id,
                    result_id="invalid-target",
                    option_id="charge-targets:0001",
                )
            request = select_targets(session, request, (target,), result_id="cult-target")
            assert state.battlefield_state is not None
            (model,) = state.battlefield_state.unit_placement_by_id(MAULER).model_placements
            # Contact along the modeled major axis, allowing for floating-point rounding.
            contact = Pose.at((19 + 76 / 25.4 if talons else 20 + 110 / 25.4) + 1e-12, 58)
            payload = validate_json_value(
                ChargeMoveProposal(
                    proposal_request_id=request.request_id,
                    proposal_kind=ProposalKind.CHARGE_MOVE,
                    unit_instance_id=MAULER,
                    movement_phase_action="charge_move",
                    movement_mode=MovementMode.CHARGE,
                    charge_target_unit_instance_ids=(target,),
                    witness=PathWitness.for_paths(
                        ((model.model_instance_id, (model.pose, contact)),)
                    ),
                ).to_payload()
            )

        elif family == "use_stratagem":
            option = "decline_stratagem_window"
        elif family == "submit_melee_declaration":
            assert request.actor_id == "player-b"
            enemy = state.army_definitions[0].source_unit_by_id(target)
            if talons:
                assert len(enemy.alive_own_models()) == 10
                submit_fixture_request(session, request)
                continue
            assert enemy.own_models[0].wounds_remaining == wounds
            payload = _melee_payload(request)
        elif (
            state.current_battle_phase in (BattlePhase.FIGHT, BattlePhase.SHOOTING)
            and family != "select_shooting_unit"
        ):
            submit_fixture_request(session, request)
            continue
        else:
            option = choices.choose_option(request=request)
        if payload is not None:
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=f"cult:{i}", payload=payload
            )
        else:
            status = session.submit_option(
                request_id=request.request_id, result_id=f"cult:{i}", option_id=option
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload

    pytest.fail("Maulerfiend did not complete its activation")


@pytest.mark.parametrize(
    ("seed", "wounds", "charge", "hit", "wound"),
    [
        ("13", 16, 0, 0, 0),
        ("02", 9, 1, 1, 0),
        ("08", 8, 1, 1, 0),
    ],
    ids=["healthy", "injured", "exactly-half"],
)
def test_maulerfiend_charge_and_melee(
    seed: str, wounds: int, charge: int, hit: int, wound: int
) -> None:
    session = LocalGameSession()
    _attack(session, seed, wounds)
    _check_combat(session, charge, hit, wound)
    assert_exact_replay(session)


def _check_combat(session: LocalGameSession, charge: int, hit: int, wound: int) -> None:
    _check_charge(session, charge)
    _check_fists(session, hit, wound)


def _check_charge(session: LocalGameSession, charge: int) -> None:
    state = session.lifecycle.state
    assert state is not None
    effects = [e for e in state.persisting_effects if e.source_rule_id == f"{JULY}:4"]
    assert len(effects) == 2
    assert all(e.target_unit_instance_ids == (MAULER,) for e in effects)
    events = session.lifecycle.decision_controller.event_log.records
    (roll,) = (e.payload for e in events if e.event_type == "charge_roll_resolved")
    assert isinstance(roll, dict)
    assert roll["unit_instance_id"] == MAULER
    modifiers = roll["charge_roll_modifiers"]
    if charge:
        assert isinstance(modifiers, list)
        assert len(modifiers) == 1
        modifier = modifiers[0]
        assert isinstance(modifier, dict)
        assert modifier["source_id"] == SOURCE
        assert modifier["operand"] == modifier["priority"] == charge
        assert f"000002639:3:clause:{charge:03}" in str(modifier["modifier_id"])
    else:
        assert modifiers == []
    result = roll["roll_result"]
    assert isinstance(result, dict)
    modified = result["modified_roll"]
    assert isinstance(modified, dict)
    raw = modified["unmodified"]
    assert isinstance(raw, dict)
    assert isinstance(raw["value"], int)
    assert roll["maximum_distance_inches"] == raw["value"] + charge


def _check_fists(session: LocalGameSession, hit: int, wound: int) -> None:
    events = session.lifecycle.decision_controller.event_log.records
    counts = {"hit": 0, "wound": 0}
    for e in events:
        if e.event_type != "attack_sequence_step":
            continue
        row = e.payload
        assert isinstance(row, dict)
        step = row["step"]
        if step not in ("hit", "wound"):
            continue
        data = row["payload"]
        assert isinstance(data, dict)
        if data["weapon_profile_id"] != FISTS:
            continue
        delta = hit if step == "hit" else wound
        assert data["modifier"] == data["capped_modifier"] == delta
        assert isinstance(data["unmodified_roll"], int)
        assert data["final_roll"] == data["unmodified_roll"] + delta
        counts[str(step)] += 1
    assert counts["hit"] == 8
    assert counts["wound"] > 0


@pytest.mark.parametrize(("gap", "bonus"), [(8.999, 2), (9.0, 2), (9.001, 0)])
def test_scent_charge_boundary(gap: float, bonus: int) -> None:
    session = LocalGameSession()
    _attack(session, "02", 7, remaining=5, gap=gap)
    state = session.lifecycle.state
    assert state is not None
    (attacker,) = present_geometry_models_for_rules_unit(state=state, unit_instance_id=MAULER)
    (enemy,) = present_geometry_models_for_rules_unit(state=state, unit_instance_id=TARGET)
    distance = DistanceMeasurementContext.from_models(attacker, enemy).closest_distance_inches()
    assert abs(distance - gap) < 1e-10
    if gap == 9:
        assert distance == 9
    _check_charge(session, bonus)


@pytest.mark.parametrize(("remaining", "hit"), [(5, 1), (4, 0), (1, 0)])
def test_savage_below_half_with_attacker_damage(remaining: int, hit: int) -> None:
    (card,) = (o for o in prices.vehicle_audit().observations if o.source_id == SOURCE)
    assert card.app_version == "1008"
    assert (
        "DAMAGED: 1-4 WOUNDS REMAINING\n\nWhile this model has 1-4 wounds remaining, "
        "each time this model makes an attack, subtract 1 from the Hit roll." in card.operative_text
    )
    catalog, _ = prices.roster_catalog("vehicle-zerkers")
    (effect,) = catalog.datasheet_by_id("000002639").damaged_effects
    assert (
        effect.damaged_effect_id,
        effect.source_id,
        effect.wounds_min,
        effect.wounds_max,
        effect.modifier,
    ) == ("000002639:damaged:001", SOURCE, 1, 4, -1)
    session = LocalGameSession()
    _attack(session, "02", 7, remaining=remaining)
    _check_combat(session, 2, hit, 1)


def test_vehicle_zerkers_talons_and_savage_exaltation_between_melee_pools() -> None:
    """Cleave counts living defenders at declaration. Savage rechecks the target later."""
    (card,) = (o for o in prices.vehicle_audit().observations if o.source_id == SOURCE)
    assert card.app_version == "1008"
    assert "This model is equipped with: lasher tendrils; Maulerfiend fists." in card.operative_text
    assert "Lasher tendrils\nEXTRA ATTACKS\n6\n3+\n7\n-1\n1" in card.operative_text
    assert "Maulerfiend fists\n8\n3+\n14\n-2\nD6+1" in card.operative_text
    session = LocalGameSession()
    _attack(session, "02", None, talons=True)
    state = session.lifecycle.state
    assert state is not None
    assert state.fight_phase_state is not None
    _check_charge(session, 0)
    _check_talons(session)
    # Both abilities remain bound. Only the Fight activation and its pools expire.
    for _ in range(80):
        request = pending_request(session)
        if state.battle_round == 2:
            break
        if request.decision_type == "use_stratagem":
            status = session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:decline",
                option_id="decline_stratagem_window",
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
        else:
            submit_fixture_request(session, request)
    final = session.lifecycle.state
    assert final is not None
    assert final.battle_round == 2
    assert final.fight_phase_state is None
    assert len([e for e in final.persisting_effects if e.source_rule_id == f"{JULY}:4"]) == 2
    assert_exact_replay(session)


def _check_talons(session: LocalGameSession) -> None:
    records = session.lifecycle.decision_controller.event_log.records
    (completion,) = (
        e.payload for e in records if e.event_type == "attack_sequence_completion_state_recorded"
    )
    assert isinstance(completion, dict)
    sequence_id = completion["sequence_id"]
    assert isinstance(sequence_id, str)
    sequence = completed_attack_sequence(event_records=records, sequence_id=sequence_id)
    assert sequence.attacking_unit_instance_id == MAULER
    assert sequence.source_phase == BattlePhase.FIGHT
    assert len(sequence.attack_pools) == 2
    pools = {p.weapon_profile_id: p for p in sequence.attack_pools}
    fists, lashers = pools[FISTS], pools[LASHERS]
    assert fists.target_unit_instance_id == lashers.target_unit_instance_id == INFANTRY
    # Relentless Rage supplies one attack to each profile. Only fists gain Cleave.
    assert fists.weapon_profile.attack_profile.fixed_attacks == 9
    assert weapon_ability_int_value(fists.weapon_profile, AbilityKind.CLEAVE) == 2
    assert "weapon-ability:cleave:4" in fists.targeting_rule_ids
    assert fists.attacks == 13
    assert lashers.weapon_profile.attack_profile.fixed_attacks == 7
    assert weapon_ability_int_value(lashers.weapon_profile, AbilityKind.CLEAVE) is None
    assert lashers.attacks == 7
    hits: list[tuple[str, int]] = []
    wounds: list[tuple[str, int]] = []
    for event in records:
        if event.event_type != "attack_sequence_step":
            continue
        row = event.payload
        assert isinstance(row, dict)
        if row["step"] not in ("hit", "wound"):
            continue
        assert row["sequence_id"] == sequence_id
        data = row["payload"]
        assert isinstance(data, dict)
        profile_id = data["weapon_profile_id"]
        modifier = data["modifier"]
        assert isinstance(profile_id, str)
        assert isinstance(modifier, int)
        assert data["capped_modifier"] == modifier
        (hits if row["step"] == "hit" else wounds).append((profile_id, modifier))
    # The target starts at ten. Fist casualties turn on +1 to hit but not +1 to wound.
    assert hits == [(FISTS, 0)] * 13 + [(LASHERS, 1)] * 7
    assert wounds == [(FISTS, 0)] * 9 + [(LASHERS, 0)] * 6
