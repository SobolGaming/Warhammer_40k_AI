"""December Forgefiend armaments and closest eligible shooting targets."""

from dataclasses import replace
from typing import cast

import pytest
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    SETUP,
    assert_exact_replay,
    config_for_cult,
)
from tests.factions.world_eaters.unit.berzerkers_v995_roster_source_scenarios import (
    place_rule_test_unit,
)
from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle
from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.phase13b_shooting_declaration_helpers import _proposal_from_request
from tests.psychic_modifier_helpers import pending_request
from tests.support.catalog_runtime_fixtures import set_current_model_wounds

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    rule,
)
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleStage,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionContext,
    HitRollModifierContext,
)
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload, parameter_payload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)

TARGET = "cult-a:angron"
NEAR = "cult-a:kharn-the-betrayer"
GUN = "cult-b:forgefiend-1"
HADES = "000002638:hades-autocannon"
CANNON = "000002638:ectoplasma-cannon"


def _config(*, plasma: bool = False) -> GameConfig:
    cfg = config_for_cult(titanic=True)
    assert cfg.army_catalog is not None
    base = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))

    requests: list[ArmyMusterRequest] = []
    for side, ids in (
        ("a", ("angron", "kharn-the-betrayer")),
        ("b", ("kharn-the-betrayer", "forgefiend-1")),
    ):
        units = tuple(
            replace(u, selection=replace(u.selection, wargear_selections=()), declared_points=150)
            if not plasma and u.selection.datasheet_id == "000002638"
            else u
            for u in base.units
            if u.selection.unit_selection_id in ids
        )
        (leader,) = (u for u in units if u.selection.unit_selection_id == ids[0])
        army = replace(
            base,
            army_list_id=f"cult-forge-{side}",
            units=units,
            declared_total_points=sum(u.declared_points for u in units),
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            enhancement_assignments=(),
            detachment_selection=replace(
                base.detachment_selection, detachment_ids=(cult.DETACHMENT,), enhancement_ids=()
            ),
            force_disposition_id="priority-assets",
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
    layout = "priority-assets-vs-priority-assets-layout-3"
    return replace(
        cfg,
        private_rng_seed="02" * 32,
        army_muster_requests=tuple(requests),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=current_tournament_mission_pack(),
            mission_pool_entry_id=f"mission-{layout}",
            terrain_layout_id=layout,
            attacker_player_id="player-a",
            attacker_force_disposition_id="priority-assets",
            defender_player_id="player-b",
            defender_force_disposition_id="priority-assets",
        ),
    )


def _deployment(i: int, player: str, model: str) -> Pose:
    if ":angron:" in model:
        return Pose.at(12, 58)
    if ":forgefiend-" in model:
        return Pose.at(38.55, 58)
    return Pose.at(2 if player == "player-a" else 41.5, 3)


def _shoot(session: LocalGameSession, *, plasma: bool = False) -> DecisionRequest:
    session.start(_config(plasma=plasma))
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    mover = ""
    for i in range(70):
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
        elif family == "select_movement_unit":
            option = ids[0]
            mover = option
        elif family == "select_movement_action":
            option = "normal_move" if mover == GUN else "remain_stationary"
        elif (
            family == "submit_movement_proposal"
            and state.current_battle_phase == BattlePhase.MOVEMENT
        ):
            move = MovementProposalRequest.from_decision_request_payload(request.payload)
            assert move.unit_instance_id == mover
            path = straight_line_witness_for_unit(
                session.lifecycle, unit_instance_id=mover, dx=12 + 18 + 110 / 25.4 - 38.55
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
        elif family == "select_shooting_unit" and GUN in ids:
            option = GUN
        elif family == "submit_shooting_declaration":
            return request
        elif family == "use_stratagem":
            option = "decline_stratagem_window"
        else:
            option = choices.choose_option(request=request)
        if payload is None:
            status = session.submit_option(
                request_id=request.request_id, result_id=f"forge:{i}", option_id=option
            )
        else:
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=f"forge:{i}", payload=payload
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    pytest.fail("No Forgefiend declaration")


SOURCE = "40k.app:world-eaters:forgefiend:furious-onslaught"


def _distance(state: GameState, target: str) -> float:
    (gun,) = present_geometry_models_for_rules_unit(state=state, unit_instance_id=GUN)
    (enemy,) = present_geometry_models_for_rules_unit(state=state, unit_instance_id=target)
    return DistanceMeasurementContext.from_models(gun, enemy).closest_distance_inches()


def test_forgefiend_replay_at_eighteen() -> None:
    session = LocalGameSession()
    request = _shoot(session)
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definitions[1]
    (line,) = (row for row in army.unit_points if row.unit_selection_id == "forgefiend-1")
    assert line.points == 150
    (model,) = army.source_unit_by_id(GUN).own_models
    assert sorted(model.wargear_ids) == sorted([HADES, HADES, "000002638:forgefiend-jaws"])
    assert _distance(state, TARGET) == 18
    assert isinstance(request.payload, dict)
    params = request.payload["proposal_request"]
    assert isinstance(params, dict)
    weapons = params["available_weapons"]
    assert isinstance(weapons, list)
    assert len(weapons) == 2
    assert (
        len(
            {
                str(w["weapon_instance_id"])
                for w in weapons
                if isinstance(w, dict) and w["weapon_profile_id"] == HADES + ":standard"
            }
        )
        == 2
    )
    p = _proposal_from_request(
        request=request, target_unit_id=TARGET, weapon_profile_id=HADES + ":standard"
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="fire", payload=validate_json_value(p.to_payload())
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    roll = pending_request(session)
    assert roll.decision_type == "select_dice_reroll"
    assert isinstance(roll.payload, dict)
    assert (
        roll.payload["source_rule_id"]
        == f"catalog-ir:datasheet:{GUN}:closest-eligible-ranged-hit-reroll"
    )
    assert roll.payload["roll_type"] == "attack_sequence.hit"
    assert {o.option_id for o in roll.options} == {"decline", "reroll:0"}
    status = session.submit_option(
        request_id=roll.request_id, result_id="accept", option_id="reroll:0"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert_exact_replay(session)


@pytest.mark.parametrize("plasma", [False, True], ids=["hades", "ectoplasma"])
def test_eligible_enemy_and_damaged_forgefiend(plasma: bool) -> None:
    session = LocalGameSession()
    _shoot(session, plasma=plasma)
    state = session.lifecycle.state
    assert state is not None
    cfg = session.lifecycle.config
    assert cfg.army_catalog is not None
    registry = _runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    (model,) = state.army_definitions[1].source_unit_by_id(GUN).own_models
    ranged, melee = (
        (CANNON, "000002638:forgefiend-claws") if plasma else (HADES, "000002638:forgefiend-jaws")
    )
    (profile,) = next(w.weapon_profiles for w in cfg.army_catalog.wargear if w.wargear_id == ranged)
    (close,) = next(w.weapon_profiles for w in cfg.army_catalog.wargear if w.wargear_id == melee)
    context = AttackRerollPermissionContext(
        state=state,
        player_id="player-b",
        attacking_unit_instance_id=GUN,
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id=TARGET,
        source_phase=BattlePhase.SHOOTING,
        roll_type="attack_sequence.hit",
        timing_window="attack_sequence.hit",
        weapon_profile=profile,
        shooting_type=ShootingType.NORMAL,
    )
    check = registry.attack_reroll_permission_contexts
    place_rule_test_unit(state, unit_id=NEAR, positions=((27, 58),))
    near = replace(context, target_unit_instance_id=NEAR)
    assert _distance(state, NEAR) < _distance(state, TARGET)
    assert check(near)
    assert not check(context)
    # Engage the nearer infantry without changing either target's position.
    place_rule_test_unit(state, unit_id="cult-b:kharn-the-betrayer", positions=((27, 56),))
    assert not check(near)
    (permission,) = check(context)
    assert not permission.permission.mandatory
    assert not check(
        replace(context, source_phase=BattlePhase.FIGHT, weapon_profile=close, shooting_type=None)
    )
    assert isinstance(permission.source_payload, dict)
    assert permission.source_payload["source_rule_id"] == SOURCE
    assert not check(
        replace(context, roll_type="attack_sequence.wound", timing_window="attack_sequence.wound")
    )
    hit = HitRollModifierContext(
        state=state,
        attacking_unit_instance_id=GUN,
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id=TARGET,
        weapon_profile=profile,
        source_phase=BattlePhase.SHOOTING,
    )
    for hp, delta in ((5, 0), (4, -1), (1, -1)):
        set_current_model_wounds(
            state, model_instance_id=model.model_instance_id, wounds_remaining=hp
        )
        assert registry.hit_roll_modifier(hit) == delta
        assert check(context) == (permission,)
    place_rule_test_unit(state, unit_id=TARGET, positions=((11.999, 58),))
    assert abs(_distance(state, TARGET) - 18.001) < 1e-10
    assert not check(context)


def test_furious_onslaught_december_source() -> None:
    (card,) = (
        o
        for o in prices.source_audit().observations
        if o.source_id == "faction-app:world-eaters:datasheet:forgefiend"
    )
    assert card.app_version == "1008"
    assert card.capture_sha256 == "04efb7f93083dc3546475b337abdb3c29de4d8da4faa659d8c4bfe6b5dd4501c"
    assert (
        "Furious Onslaught\n\nEach time this model makes a ranged attack that targets "
        'the closest eligible target within 18", you can re-roll the Hit roll.'
        in card.operative_text
    )
    assert (
        "1 model\n150 pts\n3rd+ in your army\n+15 pts\nEctoplasma cannon\n+5 pts"
        in card.operative_text
    )
    assert (
        "DAMAGED: 1-4 WOUNDS REMAINING\n\nWhile this model has 1-4 wounds remaining, "
        "each time this model makes an attack, subtract 1 from the Hit roll." in card.operative_text
    )
    for slug in ("berzerkers", "vehicle-zerkers"):
        catalog, _ = prices.roster_catalog(slug)
        sheet = catalog.datasheet_by_id("000002638")
        (ability,) = (a for a in sheet.abilities if a.ability_id == "000002638:furious-onslaught")
        assert ability.source_id == SOURCE
        ir = RuleIR.from_payload(cast(RuleIRPayload, ability.rule_ir_payload))
        assert ir.source_id == SOURCE
        (clause,) = ir.clauses
        assert clause.unsupported_reason is None
        (gate,) = clause.conditions
        assert parameter_payload(gate.parameters) == {
            "gate_subject": "attack_target",
            "target_constraint": "closest_eligible",
            "maximum_distance_inches": 18,
        }
        (effect,) = clause.effects
        assert parameter_payload(effect.parameters) == {"attack_kind": "ranged", "roll_type": "hit"}
        (damage,) = sheet.damaged_effects
        assert (damage.wounds_min, damage.wounds_max, damage.modifier) == (1, 4, -1)


def test_three_cannon_muster() -> None:
    session = LocalGameSession()
    request = _shoot(session, plasma=True)
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definitions[1]
    (line,) = (row for row in army.unit_points if row.unit_selection_id == "forgefiend-1")
    assert line.points == 165
    (model,) = army.source_unit_by_id(GUN).own_models
    assert sorted(model.wargear_ids) == sorted([CANNON] * 3 + ["000002638:forgefiend-claws"])
    assert isinstance(request.payload, dict)
    params = request.payload["proposal_request"]
    assert isinstance(params, dict)
    weapons = params["available_weapons"]
    assert isinstance(weapons, list)
    assert len(weapons) == 3
    assert (
        len(
            {
                str(w["weapon_instance_id"])
                for w in weapons
                if isinstance(w, dict) and w["weapon_profile_id"] == CANNON + ":standard"
            }
        )
        == 3
    )
