"""Vehicle Zerkers on the December Tournament Companion through the local adapter."""

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import SETUP, assert_exact_replay
from tests.movement_submission_helpers import straight_line_witness_for_unit

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import MovementMode, RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import AbilityKind
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.movement_keyword_effects import movement_keywords_granted_by_effects
from warhammer40k_core.engine.movement_proposals import (
    MOVEMENT_PROPOSAL_DECISION_TYPE,
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.weapon_abilities import weapon_ability_int_value
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_brazen_butchers_v995 as brazen,
)

LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-2"


def config_for_vehicles() -> GameConfig:
    first, second = (
        current_tournament_muster(
            "vehicle-zerkers", army_id="vehicles-" + side, player_id="player-" + side
        )
        for side in ("a", "b")
    )
    return GameConfig(
        game_id="vehicle-zerkers",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=first.catalog,
        model_geometries=first.model_geometries,
        army_muster_requests=(first.request, second.request),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=first.mission_pack,
            mission_pool_entry_id=f"mission-{LAYOUT}",
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id="purge-the-foe",
            defender_player_id="player-b",
            defender_force_disposition_id="purge-the-foe",
        ),
    )


RAIDER = "vehicles-a:chaos-land-raider"
TRAIL = "use-stratagem:trail-of-destruction:target:" + RAIDER


def check_bearers(session: LocalGameSession) -> None:
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    config = session.lifecycle.config
    assert config.army_catalog is not None
    runtime = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    for army in state.army_definitions:
        models = [m for u in army.units for m in u.own_models]
        assert len(models) == 35
        assert {
            record.bodyguard_unit_instance_id: record.leader_unit_instance_ids
            for record in state.starting_attached_unit_records
            if record.player_id == army.player_id
        } == {army.army_id + ":khorne-berzerkers-1": (army.army_id + ":kharn-the-betrayer",)}
        for model in models:
            assert (
                state.battlefield_state.model_placement_or_none(model.model_instance_id) is not None
            )
        raider = army.unit_by_id(army.army_id + ":chaos-land-raider")
        assert "DAEMON" in raider.keywords
        assert "FRAME" in raider.keywords
        assert len(raider.own_models[0].geometry.parts) == 5
        unit = army.unit_by_id(army.army_id + ":maulerfiend-1")
        for profile_id, expected in (
            (brazen.MAULERFIEND_FISTS_PROFILE_ID, 2),
            ("000002639:lasher-tendrils:standard", None),
        ):
            profile = next(
                p
                for gear in config.army_catalog.wargear
                for p in gear.weapon_profiles
                if p.profile_id == profile_id
            )
            modified = runtime.runtime_modifier_registry.modified_weapon_profile(
                WeaponProfileModifierContext(
                    state=state,
                    source_phase=BattlePhase.FIGHT,
                    attacking_unit_instance_id=unit.unit_instance_id,
                    attacker_model_instance_id=unit.own_models[0].model_instance_id,
                    target_unit_instance_id=(
                        "vehicles-b" if army.player_id == "player-a" else "vehicles-a"
                    )
                    + ":angron",
                    weapon_profile=profile,
                )
            )
            assert weapon_ability_int_value(modified, AbilityKind.CLEAVE) == expected


def pose(index: int, player: str, model: str) -> Pose:
    positions = {
        "angron": (34.4, 56.0),
        "chaos-land-raider": (12.5, 55.0),
        "khorne-lord-of-skulls": (4.4, 55.0),
        "maulerfiend-1": (19.0, 43.0),
        "forgefiend-1": (19.0, 56.0),
        "forgefiend-2": (28.5, 56.0),
    }
    unit = model.split(":")[1]
    if unit == "jakhals":
        x, y = 1.2 + 1.65 * (index % 5), 42 + 1.7 * (index // 5)
    elif unit == "goremongers":
        x, y = 22.6 + 1.45 * (index % 3), 54 + 1.55 * (index // 3)
    elif unit in ("kharn-the-betrayer", "khorne-berzerkers-1"):
        x, y = 38.1 + 1.6 * (index % 4), 50 + 1.6 * (index // 4)
    else:
        x, y = positions[unit]
    return Pose.at(x, y) if player == "player-a" else Pose.at(44 - x, 60 - y, facing_degrees=180)


def test_vehicle_zerkers_deployment_blessings_and_brazen_move() -> None:
    session = LocalGameSession()
    session.start(config_for_vehicles())
    state = session.lifecycle.state
    assert state is not None
    assert not session.lifecycle.config.allow_legacy_non_strict_rosters
    choices = ContinuationChoices()
    idols: set[str] = set()
    mobile = False
    for index in range(64):
        status = session.advance_until_decision_or_terminal()
        request = status.decision_request
        assert request is not None, status
        family = request.decision_type
        result_id = f"vehicles:{index}"
        if (
            isinstance(request.payload, dict)
            and request.payload.get("effect_kind") == "world_eaters_blessings_of_khorne"
        ):
            actor = request.actor_id
            assert actor is not None
            army = state.army_definition_for_player(actor)
            assert army is not None
            idol = army.unit_by_id(army.army_id + ":khorne-lord-of-skulls").own_models[0]
            assert request.payload["idol_source_model_ids"] == [idol.model_instance_id]
            dice = request.payload["dice_values"]
            assert isinstance(dice, list)
            assert len(dice) == 9
            idols.add(actor)
        if family == MOVEMENT_PROPOSAL_DECISION_TYPE:
            proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
            path = straight_line_witness_for_unit(
                session.lifecycle, unit_instance_id=RAIDER, dy=-0.75
            )
            movement = MovementProposalPayload(
                proposal_request_id=proposal.request_id,
                proposal_kind=proposal.proposal_kind,
                unit_instance_id=RAIDER,
                movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
                witness=path,
                movement_mode=MovementMode.NORMAL.value,
                fall_back_mode=None,
            )
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=validate_json_value(movement.to_payload()),
            )
            assert mobile
            assert state.battlefield_state is not None
            model_id = RAIDER + ":000002634:chaos-land-raider:001"
            assert state.battlefield_state.model_placement_by_id(model_id).pose == Pose.at(
                12.5, 54.25
            ), status.payload
            restored = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
            check_bearers(restored)
            assert_exact_replay(session)
            return
        if request.is_parameterized_submission_request():
            payload = (
                deployment_placement_payload_for_request(
                    session.lifecycle, request=request, pose_factory=pose
                )
                if family == "submit_deployment_placement"
                else choices.generate_payload(request=request)
            )
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=result_id, payload=payload
            )
        else:
            if family in ("select_deployment_unit", "resolve_sequencing_order"):
                option = request.options[0].option_id
            elif state.stage is not GameLifecycleStage.BATTLE:
                option = SETUP[family]
            elif family == "select_movement_unit":
                assert idols == {"player-a", "player-b"}
                check_bearers(session)
                option = RAIDER
            elif family == "use_stratagem" and TRAIL in {o.option_id for o in request.options}:
                option = TRAIL
            elif family == "select_movement_action":
                effects = tuple(
                    effect
                    for effect in state.persisting_effects
                    if effect.source_rule_id == brazen.TRAIL_OF_DESTRUCTION.source_id
                )
                assert movement_keywords_granted_by_effects(
                    effects, owner_player_id="player-a"
                ) == ("MOBILE",)
                mobile = True
                option = "normal_move"
            else:
                option = choices.choose_option(request=request)
            status = session.submit_option(
                request_id=request.request_id, option_id=option, result_id=result_id
            )
        assert status.status_kind in (
            LifecycleStatusKind.ADVANCED,
            LifecycleStatusKind.WAITING_FOR_DECISION,
        ), (family, status.payload)
    raise AssertionError("Movement proposal not reached")
