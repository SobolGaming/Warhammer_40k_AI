"""December Jakhals and Slaughterbound on Purge the Foe layouts 2 and 3."""

from dataclasses import replace

from tests.charge_distance_helpers import select_targets
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import SETUP, assert_exact_replay
from tests.factions.world_eaters.gameplay_helpers import events
from tests.factions.world_eaters.unit.berzerkers_v995_roster_source_scenarios import (
    place_rule_test_unit,
)
from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle
from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import MovementMode, RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import AbilityKind
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    ProposalKind,
)
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.weapon_abilities import weapon_ability_applies
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-2"
HOME = LAYOUT + "-attacker-home"
JAKHALS = "we-a:jakhals"
LORD = "we-a:slaughterbound"
OPPONENT = "we-b:slaughterbound"
RAVAGED = "faction-app:world-eaters:datasheet:jakhals"
POSSESSED = "faction-app:world-eaters:datasheet:slaughterbound"


def _config(*, duel: bool = False) -> GameConfig:
    layout = "purge-the-foe-vs-purge-the-foe-layout-3" if duel else LAYOUT
    catalog, geometries = prices.roster_catalog("berzerkers")
    base = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    requests: list[ArmyMusterRequest] = []
    for side in ("a", "b"):
        ids = ("slaughterbound", "jakhals") if side == "a" and not duel else ("slaughterbound",)
        units = tuple(u for u in base.units if u.selection.unit_selection_id in ids)
        leader = units[0].selection
        army = replace(
            base,
            army_list_id=f"ravaged-{side}",
            units=units,
            declared_total_points=sum(u.declared_points for u in units),
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            detachment_selection=replace(
                base.detachment_selection, detachment_ids=("berzerker-warband",)
            ),
            warlord_selection=WarlordSelection(
                leader.model_profile_selections[0].model_profile_id,
                1,
                leader.unit_selection_id,
                "ravaged-warlord",
            ),
            provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_list=army,
                points_source_package=prices.source_package(),
                army_id=f"we-{side}",
                player_id=f"player-{side}",
            )
        )
    return GameConfig(
        game_id="objective-ravaged",
        private_rng_seed="37" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=geometries,
        army_muster_requests=tuple(requests),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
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
    if model.startswith(JAKHALS + ":"):
        # Two bases touch the linked terrain footprint at Command end.
        return Pose.at(3.8 + 1.55 * (index % 5), 44.0 + 1.6 * (index // 5))
    return Pose.at(2, 58) if player == "player-a" else Pose.at(42, 2)


def _profile(session: LocalGameSession, source: str) -> tuple[int | None, bool]:
    state = session.lifecycle.state
    catalog = session.lifecycle.config.army_catalog
    assert state is not None
    assert catalog is not None
    (profile,) = (
        p
        for w in catalog.wargear
        if w.wargear_id == "000004103:lacerator-and-daemonic-claw"
        for p in w.weapon_profiles
    )
    (bearer,) = (
        state.army_definitions[0 if source == LORD else 1].source_unit_by_id(source).own_models
    )
    registry = _runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    modified = registry.modified_weapon_profile(
        WeaponProfileModifierContext(
            state=state,
            source_phase=BattlePhase.FIGHT,
            attacking_unit_instance_id=source,
            attacker_model_instance_id=bearer.model_instance_id,
            target_unit_instance_id=OPPONENT if source == LORD else LORD,
            weapon_profile=profile,
        )
    )
    return modified.attack_profile.fixed_attacks, weapon_ability_applies(
        modified, AbilityKind.DEVASTATING_WOUNDS, target_keywords=("INFANTRY",)
    )


def _assert_sources(config: GameConfig) -> None:
    catalog = config.army_catalog
    assert catalog is not None
    for source, ability_id, clause in (
        (
            RAVAGED,
            "000002628:objective-ravaged",
            "At the end of your Command phase, if this unit is within range of an objective marker "
            "you control, that objective marker remains under your control until your "
            "opponent\u2019s Level of Control over that objective marker is greater than yours "
            "at the end of a phase.",
        ),
        (
            POSSESSED,
            "000004103:possessed-lord",
            "Once per battle, at the start of the Fight phase, this model can use this ability. "
            "If it does, until the end of the phase, add 3 to the Attacks characteristic of melee "
            "weapons equipped by this model and those weapons have the "
            "[DEVASTATING WOUNDS] ability.",
        ),
    ):
        (card,) = (o for o in prices.source_audit().observations if o.source_id == source)
        assert card.app_version == "1008"
        assert clause in card.operative_text
        sheet = catalog.datasheet_by_id(ability_id.split(":")[0])
        (ability,) = (a for a in sheet.abilities if a.ability_id == ability_id)
        assert ability.source_id == source
        assert ability.effect_description == clause


def _normal_move(
    session: LocalGameSession, request: DecisionRequest, *, dx: float = 0, dy: float = 0
) -> JsonValue:
    move = MovementProposalRequest.from_decision_request_payload(request.payload)
    path = straight_line_witness_for_unit(
        session.lifecycle, unit_instance_id=move.unit_instance_id, dx=dx, dy=dy
    )
    return validate_json_value(
        MovementProposalPayload(
            proposal_request_id=move.request_id,
            proposal_kind=move.proposal_kind,
            unit_instance_id=move.unit_instance_id,
            movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
            witness=path,
            movement_mode=MovementMode.NORMAL.value,
            fall_back_mode=None,
        ).to_payload()
    )


def _assert_takeover(session: LocalGameSession) -> None:
    """Isolate the opposing normal move. Only the original deployment path is replayed."""
    state = session.lifecycle.state
    assert state is not None
    assert state.active_player_id == "player-b"
    # Start the challenger outside the linked footprint and within one move of it.
    place_rule_test_unit(state, unit_id=OPPONENT, positions=((3.4, 51.5),))
    for option in (OPPONENT, "normal_move"):
        request = pending_request(session)
        status = session.submit_option(
            request_id=request.request_id, result_id=f"challenge:{option}", option_id=option
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    request = pending_request(session)
    assert request.decision_type == "submit_movement_proposal"
    (retained,) = state.sticky_objective_control_states
    assert retained.source_rule_id == RAVAGED
    before = state.objective_control_records[-1].result_by_objective_id(HOME)
    assert before.controlled_by_player_id == "player-a"
    assert before.retained_control_source_id == RAVAGED
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="challenge:move",
        payload=_normal_move(session, request, dx=6.5, dy=-2.15),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    pending_request(session)
    record = state.objective_control_records[-1]
    assert record.active_player_id == "player-b"
    assert record.phase == "movement"
    assert record.timing is ObjectiveControlTiming.PHASE_END
    result = record.result_by_objective_id(HOME)
    (enemy,) = result.contributors
    assert enemy.unit_instance_id == OPPONENT
    assert enemy.effective_objective_control == 1
    assert result.controlled_by_player_id == "player-b"
    assert result.retained_control_source_id is None
    assert not state.sticky_objective_control_states


def test_ravaged_and_possessed_lord() -> None:
    session = LocalGameSession()
    config = _config()
    _assert_sources(config)
    session.start(config)
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    mover = ""
    windows: list[tuple[str, str]] = []
    for i in range(40):
        request = pending_request(session)
        family = request.decision_type
        ids = [o.option_id for o in request.options]
        if state.battle_round == 2:
            break
        payload: JsonValue = None
        option = ""
        if family == "select_faction_rule_battle_round_option":
            assert not state.sticky_objective_control_states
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
            (retained,) = state.sticky_objective_control_states
            assert retained.objective_id == HOME
            assert retained.player_id == "player-a"
            assert retained.originating_unit_instance_id == JAKHALS
            assert retained.source_rule_id == RAVAGED
            assert retained.phase == "command"
            if state.active_player_id == "player-b":
                _assert_takeover(session.fork())
            mover = option = ids[0]
        elif family == "select_movement_action":
            option = "normal_move" if mover == JAKHALS else "remain_stationary"
        elif family == "submit_movement_proposal":
            assert mover == JAKHALS
            payload = _normal_move(session, request, dy=-1.65)
        elif family == "select_faction_rule_fight_phase_start_option":
            assert isinstance(request.payload, dict)
            assert request.payload["source_rule_id"] == POSSESSED
            assert request.payload["ability_id"] == "000004103:possessed-lord"
            assert state.current_battle_phase == BattlePhase.FIGHT
            assert request.actor_id is not None
            assert state.active_player_id is not None
            windows.append((state.active_player_id, request.actor_id))
            use = request.actor_id == "player-a"
            assert request.payload["source_unit_instance_id"] == (LORD if use else OPPONENT)
            assert _profile(session, OPPONENT) == (7, False)
            # The first player's activation lasts through the opponent's decision in this
            # Fight phase. A decline preserves that opponent's choice on the next turn.
            active = state.active_player_id == "player-a" and not use
            assert _profile(session, LORD) == ((10, True) if active else (7, False))
            (option,) = (item for item in ids if item.endswith(":use" if use else ":decline"))
        else:
            option = choices.choose_option(request=request)
        if payload is None:
            status = session.submit_option(
                request_id=request.request_id, result_id=f"ravaged:{i}", option_id=option
            )
        else:
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=f"ravaged:{i}", payload=payload
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, str(status.payload)[:1100]
        if (
            family == "select_faction_rule_fight_phase_start_option"
            and request.actor_id == "player-a"
        ):
            assert _profile(session, LORD) == (10, True)
            assert _profile(session, OPPONENT) == (7, False)
    assert state.battle_round == 2
    assert windows == [("player-a", "player-a"), ("player-a", "player-b"), ("player-b", "player-b")]
    assert _profile(session, LORD) == (7, False)
    assert _profile(session, OPPONENT) == (7, False)
    command, *later = (
        record.result_by_objective_id(HOME)
        for record in state.objective_control_records
        if record.battle_round == 1
    )
    assert command.controlled_by_player_id == "player-a"
    assert {row.unit_instance_id for row in command.contributors} == {JAKHALS}
    assert len(command.contributors) == 2
    assert command.retained_control_source_id is None
    assert len(later) == 11
    for result in later:
        assert not result.contributors
        assert result.controlled_by_player_id == "player-a"
        assert result.retained_control_source_id == RAVAGED
    assert_exact_replay(session)


def _combat_deployment(index: int, player: str, model: str) -> Pose:
    return Pose.at(13 if player == "player-a" else 37, 58)


def test_possessed_lord_deals_mortal_wounds_in_melee() -> None:
    session = LocalGameSession()
    session.start(_config(duel=True))
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    for i in range(100):
        request = pending_request(session)
        family = request.decision_type
        ids = [o.option_id for o in request.options]
        if state.battle_round > 1:
            break
        option = ""
        payload: JsonValue = None
        if family == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=_combat_deployment
            )
        elif family == "submit_stratagem_target_proposal":
            payload = choices.generate_payload(request=request)
        elif family in (
            "resolve_sequencing_order",
            "select_deployment_unit",
            "select_movement_unit",
        ):
            option = ids[0]
        elif state.stage is not GameLifecycleStage.BATTLE:
            option = SETUP[family]
        elif family == "select_movement_action":
            option = "normal_move"
        elif (
            family == "submit_movement_proposal"
            and state.current_battle_phase == BattlePhase.MOVEMENT
        ):
            payload = _normal_move(
                session, request, dx=9.95 if request.actor_id == "player-a" else -9.95
            )
        elif family == "select_charging_unit":
            option = OPPONENT if OPPONENT in ids else "complete_charge_phase"
        elif family == "select_charge_targets":
            request = select_targets(session, request, (LORD,), result_id="duel-target")
            assert state.battlefield_state is not None
            (model,) = state.battlefield_state.unit_placement_by_id(OPPONENT).model_placements
            # Opposing 50 mm bases meet on the same horizontal line.
            contact = Pose.at(22.95 + 50 / 25.4 + 1e-12, 58)
            payload = validate_json_value(
                ChargeMoveProposal(
                    proposal_request_id=request.request_id,
                    proposal_kind=ProposalKind.CHARGE_MOVE,
                    unit_instance_id=OPPONENT,
                    movement_phase_action="charge_move",
                    movement_mode=MovementMode.CHARGE,
                    charge_target_unit_instance_ids=(LORD,),
                    witness=PathWitness.for_paths(
                        ((model.model_instance_id, (model.pose, contact)),)
                    ),
                ).to_payload()
            )
        elif family == "select_faction_rule_fight_phase_start_option":
            assert isinstance(request.payload, dict)
            assert request.payload["source_rule_id"] == POSSESSED
            use = request.actor_id == state.active_player_id
            (option,) = (z for z in ids if z.endswith(":use" if use else ":decline"))
        elif family == "select_fight_activation":
            assert request.actor_id == "player-b"
            option = ids[0]
        elif state.current_battle_phase == BattlePhase.FIGHT and family != "use_stratagem":
            if family == "submit_melee_declaration":
                assert request.actor_id == "player-b"
                assert _profile(session, OPPONENT) == (10, True)
            submit_fixture_request(session, request)
            continue
        else:
            option = choices.choose_option(request=request)
        if payload is None:
            result_id = f"strike:{i}" if family == "select_fight_activation" else f"contest:{i}"
            status = session.submit_option(
                request_id=request.request_id, result_id=result_id, option_id=option
            )
        else:
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=f"contest:{i}", payload=payload
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, str(status.payload)[:900]
    assert state.battle_round == 2
    assert _profile(session, OPPONENT) == (7, False)
    _assert_melee_damage(session)
    assert_exact_replay(session)


def _assert_melee_damage(session: LocalGameSession) -> None:
    first, second = events(session, "devastating_wounds_mortal_wounds_applied")
    rolls: dict[str, list[JsonValue]] = {"hit": [], "wound": [], "save": []}
    critical: list[JsonValue] = []
    for step in events(session, "attack_sequence_step"):
        name = step["step"]
        if not isinstance(name, str) or name not in rolls:
            continue
        assert step["sequence_id"] == first["sequence_id"]
        payload = step["payload"]
        assert isinstance(payload, dict)
        rolls[name].append(payload["unmodified_roll"])
        if name == "save":
            assert step["attack_context_id"] not in critical
        if name == "wound" and payload["unmodified_roll"] == 6:
            assert payload["critical"] is True
            critical.append(step["attack_context_id"])
    assert rolls == {
        "hit": [6, 5, 2, 3, 4, 2, 1, 3, 3, 1],
        "wound": [3, 1, 2, 6, 4, 2, 6, 1],
        "save": [2, 6],
    }
    # One failed normal save leaves four wounds. Both critical wounds bypass saves.
    remaining = 4
    for event, context in zip((first, second), critical, strict=True):
        assert event["attacking_unit_instance_id"] == OPPONENT
        assert event["target_unit_instance_id"] == LORD
        assert event["source_rule_id"] == "weapon-ability:devastating-wounds"
        assert event["sequence_id"] == first["sequence_id"]
        assert event["attack_context_ids"] == [context]
        assert event["mortal_wounds"] == 2
        result = event["mortal_wound_application"]
        assert isinstance(result, dict)
        assert result["spill_over"] is False
        applications = result["applications"]
        assert isinstance(applications, list)
        assert len(applications) == 2
        for damage in applications:
            assert isinstance(damage, dict)
            assert damage["target_unit_instance_id"] == LORD
            assert damage["damage_kind"] == "mortal"
            assert damage["wounds_lost"] == 1
            assert damage["starting_wounds_remaining"] == remaining
            remaining -= 1
            assert damage["final_wounds_remaining"] == remaining
            assert damage["destroyed"] is (remaining == 0)
