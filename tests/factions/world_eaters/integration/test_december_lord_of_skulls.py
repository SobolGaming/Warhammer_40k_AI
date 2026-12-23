"""Vehicle Zerkers Lord of Skulls damage and Skullhurler on the provisional hull."""

from dataclasses import replace

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import SETUP, assert_exact_replay
from tests.factions.world_eaters.gameplay_helpers import events
from tests.factions.world_eaters.vehicle_zerkers import config_for_vehicles
from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase13b_shooting_declaration_helpers import _proposal_from_request
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierContext,
    ObjectiveControlModifierContext,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LORD = "vehicles-a:khorne-lord-of-skulls"
RAIDER = "vehicles-a:chaos-land-raider"
LASCANNON = "000002634:soulshatter-lascannon:standard"
TARGET = "vehicles-b:angron"
PROFILE = "000002642:skullhurler:standard"
LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-3"
SOURCE = "faction-app:world-eaters:datasheet:khorne-lord-of-skulls"


def _config(*, raider: bool = False) -> GameConfig:
    cfg = config_for_vehicles()
    requests: list[ArmyMusterRequest] = []
    for army in cfg.army_muster_requests:
        heavy = "chaos-land-raider" if raider else "khorne-lord-of-skulls"
        ids = ("angron", heavy) if army.player_id == "player-a" else ("angron",)
        grants = tuple(
            g for g in army.enhancement_assignments if raider and g.target_unit_selection_id in ids
        )
        requests.append(
            replace(
                army,
                unit_selections=tuple(
                    u for u in army.unit_selections if u.unit_selection_id in ids
                ),
                unit_points=tuple(u for u in army.unit_points if u.unit_selection_id in ids),
                attachment_declarations=(),
                enhancement_assignments=grants,
                enhancement_point_values=tuple(
                    p
                    for p in army.enhancement_point_values
                    if raider and p.target_unit_selection_id in ids
                ),
                detachment_selection=replace(
                    army.detachment_selection,
                    enhancement_ids=tuple(g.enhancement_id for g in grants),
                ),
            )
        )
    return replace(
        cfg,
        army_muster_requests=tuple(requests),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=current_tournament_mission_pack(),
            mission_pool_entry_id="mission-" + LAYOUT,
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id="purge-the-foe",
            defender_player_id="player-b",
            defender_force_disposition_id="purge-the-foe",
        ),
    )


def _pose(index: int, player: str, model: str) -> Pose:
    if model.startswith(RAIDER + ":"):
        # The sponsons extend beyond the chassis. Keep both inside the zone.
        return Pose.at(3.5, 57, facing_degrees=180)
    if model.startswith(LORD + ":"):
        return Pose.at(6.6, 57.4)
    return Pose.at(2.5, 3) if player == "player-a" else Pose.at(38.75, 58)


def _reach(session: LocalGameSession, *, setup: bool, raider: bool = False) -> None:
    attacker = RAIDER if raider else LORD
    profile = LASCANNON if raider else PROFILE
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    for i in range(48):
        request = pending_request(session)
        family = request.decision_type
        ids = [o.option_id for o in request.options]
        if events(session, "attack_sequence_completion_state_recorded"):
            return
        if setup and family == "select_movement_unit":
            return
        payload: JsonValue = None
        option = ""
        if family == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=_pose
            )
        elif family in ("select_deployment_unit", "resolve_sequencing_order"):
            option = ids[0]
        elif state.stage is not GameLifecycleStage.BATTLE:
            option = SETUP[family]
        elif family == "submit_stratagem_target_proposal":
            payload = choices.generate_payload(request=request)
        elif family == "select_shooting_unit":
            assert attacker in ids
            option = attacker
        elif family == "select_shooting_type":
            option = "normal"
        elif family == "submit_shooting_declaration":
            proposal = _proposal_from_request(
                request=request, target_unit_id=TARGET, weapon_profile_id=profile
            )
            if raider:
                assert isinstance(request.payload, dict)
                context = request.payload["proposal_request"]
                assert isinstance(context, dict)
                available = context["available_weapons"]
                assert isinstance(available, list)
                copies: list[str] = []
                for row in available:
                    assert isinstance(row, dict)
                    if row["weapon_profile_id"] == LASCANNON:
                        instance = row["weapon_instance_id"]
                        assert isinstance(instance, str)
                        assert instance
                        copies.append(instance)
                assert len(copies) == len(set(copies)) == 2
                (weapon,) = proposal.declarations
                assert weapon.weapon_instance_id in copies
                assert proposal.unit_instance_id == RAIDER
                assert weapon.weapon_profile_id == LASCANNON
                assert weapon.target_unit_instance_id == TARGET
            payload = validate_json_value(proposal.to_payload())
        else:
            option = choices.choose_option(request=request)
        key = f"skulls:{setup}:{i}"
        if payload is None:
            status = session.submit_option(
                request_id=request.request_id, result_id=key, option_id=option
            )
        else:
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=key, payload=payload
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, str(status.payload)[:600]
        if events(session, "attack_sequence_completion_state_recorded"):
            return
    raise AssertionError("No Skullhurler sequence")


def _damage(session: LocalGameSession, hp: int, *, unit_id: str = LORD) -> None:
    state = session.lifecycle.state
    assert state is not None
    assert state.current_battle_phase is not None
    (m,) = state.army_definitions[0].source_unit_by_id(unit_id).own_models
    apply_direct_mortal_wounds_to_unit(
        state=state,
        decisions=session.lifecycle.decision_controller,
        application_id=f"fixture:prior-damage:{unit_id}:{hp}",
        source_rule_id="fixture:prior-damage",
        source_context={"source_kind": "fixture_preexisting_casualties"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id="player-b",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=state.current_battle_phase,
            source_step="fixture_preexisting_casualties",
        ),
        target_unit_instance_id=unit_id,
        mortal_wounds=m.current_wounds - hp,
    )
    assert state.army_definitions[0].source_unit_by_id(unit_id).own_models[0].current_wounds == hp


def _check_threshold(session: LocalGameSession, *, hp: int, delta: int) -> None:
    state = session.lifecycle.state
    catalog = session.lifecycle.config.army_catalog
    assert state is not None
    assert catalog is not None
    (model,) = state.army_definitions[0].source_unit_by_id(LORD).own_models
    (ranged,) = (p for w in catalog.wargear for p in w.weapon_profiles if p.profile_id == PROFILE)
    (melee,) = (
        p
        for w in catalog.wargear
        for p in w.weapon_profiles
        if p.profile_id == "000002642:great-cleaver-of-khorne:strike"
    )
    registry = _runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    _damage(session, hp)
    ops = registry.objective_control_operations(
        ObjectiveControlModifierContext(
            state=state,
            unit_instance_id=LORD,
            model_instance_id=model.model_instance_id,
            base_objective_control=8,
            current_objective_control=8,
        ),
        value=CharacteristicValue(Characteristic.OBJECTIVE_CONTROL, 8, 8, 8),
    )
    assert sum(int(op.operand) for op in ops) == 4 * delta
    for phase, profile in ((BattlePhase.SHOOTING, ranged), (BattlePhase.FIGHT, melee)):
        assert (
            registry.hit_roll_modifier(
                HitRollModifierContext(
                    state=state,
                    attacking_unit_instance_id=LORD,
                    attacker_model_instance_id=model.model_instance_id,
                    target_unit_instance_id=TARGET,
                    weapon_profile=profile,
                    source_phase=phase,
                )
            )
            == delta
        )


def _check_card(cfg: GameConfig) -> None:
    (card,) = (c for c in prices.vehicle_audit().observations if c.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "c073298e03be463c4b3cc7fe3fb9e65f4169cb247747ca28c49b5332786977de"
    assert (
        "While this model has 1-8 wounds remaining, subtract 4 from this model\u2019s Objective "
        "Control characteristic and each time this model makes an attack, subtract 1 from the "
        "Hit roll." in card.operative_text
    )
    assert 'Skullhurler\nRAPID FIRE 3\n60"\n2D6\n4+\n14\n-3\n3' in card.operative_text
    assert cfg.army_catalog is not None
    effects = cfg.army_catalog.datasheet_by_id("000002642").damaged_effects
    assert {
        (e.effect_kind.value, e.source_id, e.wounds_min, e.wounds_max, e.modifier) for e in effects
    } == {("objective_control_modifier", SOURCE, 1, 8, -4), ("hit_roll_modifier", SOURCE, 1, 8, -1)}


def _volley(session: LocalGameSession, *, oc: int, hit: int) -> None:
    _reach(session, setup=False)
    state = session.lifecycle.state
    assert state is not None
    (movement,) = (r for r in state.objective_control_records if r.phase == "movement")
    home = movement.result_by_objective_id(LAYOUT + "-attacker-home")
    (contributor,) = home.contributors
    assert contributor.unit_instance_id == LORD
    assert not contributor.battle_shocked
    assert contributor.effective_objective_control == oc
    (completion,) = events(session, "attack_sequence_completion_state_recorded")
    sequence_id = completion["sequence_id"]
    assert isinstance(sequence_id, str)
    sequence = completed_attack_sequence(
        event_records=session.lifecycle.decision_controller.event_log.records,
        sequence_id=sequence_id,
    )
    assert sequence.source_phase == BattlePhase.SHOOTING
    assert sequence.attacking_unit_instance_id == LORD
    (pool,) = sequence.attack_pools
    assert pool.weapon_profile_id == PROFILE
    assert pool.target_unit_instance_id == TARGET
    assert "weapon-ability:rapid-fire:3" in pool.targeting_rule_ids
    assert "core-rules:benefit-of-cover" in pool.targeting_rule_ids
    rolls: list[int] = []
    for row in events(session, "attack_sequence_step"):
        if row["step"] != "hit":
            continue
        assert row["sequence_id"] == sequence_id
        data = row["payload"]
        assert isinstance(data, dict)
        assert data["weapon_profile_id"] == PROFILE
        assert data["modifier"] == data["capped_modifier"] == hit
        raw = data["unmodified_roll"]
        assert isinstance(raw, int)
        assert data["final_roll"] == max(1, raw + hit)
        # Cover changes the target number. The damaged penalty changes the die.
        assert data["target_number"] == 5
        if raw == 4:
            assert data["successful"] is False
        if raw == 5:
            assert data["successful"] is (hit == 0)
        rolls.append(raw)
    assert len(rolls) == pool.attacks
    assert pool.attacks == 9
    assert {4, 5}.issubset(rolls)


def test_lord_of_skulls_damaged_control_and_skullhurler() -> None:
    session = LocalGameSession()
    cfg = _config()
    _check_card(cfg)
    session.start(cfg)
    _reach(session, setup=True)
    state = session.lifecycle.state
    assert state is not None
    (model,) = state.army_definitions[0].source_unit_by_id(LORD).own_models
    assert model.current_wounds == 24
    (line,) = (
        row
        for row in state.army_definitions[0].unit_points
        if row.unit_selection_id == "khorne-lord-of-skulls"
    )
    assert line.points == 505
    assert sorted(model.wargear_ids) == [
        "000002642:gorestorm-cannon",
        "000002642:great-cleaver-of-khorne",
        "000002642:skullhurler",
    ]
    # Isolate the 1/8/9 profile boundaries from the unmodified replay.
    damaged = session.fork()
    _check_threshold(damaged, hp=9, delta=0)
    _check_threshold(damaged, hp=8, delta=-1)
    _volley(damaged, oc=4, hit=-1)
    _check_threshold(damaged, hp=1, delta=-1)
    _volley(session, oc=8, hit=0)
    assert_exact_replay(session)


def test_land_raider_damaged_soulshatter_with_murder_forged_entity() -> None:
    source = "faction-app:world-eaters:datasheet:chaos-land-raider"
    (card,) = (c for c in prices.vehicle_audit().observations if c.source_id == source)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "c4105c4d299e7136137f65d4543c2d0a78a95e457dc04b70ae32a33861193b91"
    assert (
        "While this model has 1-5 wounds remaining, each time this model makes an attack, "
        "subtract 1 from the Hit roll." in card.operative_text
    )
    assert 'Soulshatter lascannon\nRAPID FIRE 2\n48"\n2\n4+\n12\n-3\nD6+1' in card.operative_text
    cfg = _config(raider=True)
    # Isolate the Hit threshold on an open component board. The stock
    # vehicle and separate damage checkpoints retain their physical models.
    assert cfg.mission_setup is not None
    cfg = replace(
        cfg,
        mission_setup=replace(
            cfg.mission_setup,
            battlefield_layout_id=None,
            terrain_layout_id="raider-open",
            deployment_map_id="raider-open",
            terrain_features=(),
            terrain_areas=(),
            objective_terrain_areas=(),
        ),
    )
    assert cfg.army_catalog is not None
    (effect,) = cfg.army_catalog.datasheet_by_id("000002634").damaged_effects
    assert effect.effect_kind.value == "hit_roll_modifier"
    assert effect.source_id == source
    assert (effect.wounds_min, effect.wounds_max, effect.modifier) == (1, 5, -1)
    session = LocalGameSession()
    session.start(cfg)
    _reach(session, setup=True, raider=True)
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definitions[0]
    (line,) = (u for u in army.unit_points if u.unit_selection_id == "chaos-land-raider")
    assert "COSTS\n1 model\n200 pts" in card.operative_text
    assert line.points == 200
    (grant,) = army.enhancement_assignments
    (cost,) = army.enhancement_point_values
    assert line.points + cost.points == 215
    assert grant.enhancement_id == cost.enhancement_id == "murder-forged-entity"
    assert grant.target_unit_selection_id == cost.target_unit_selection_id == "chaos-land-raider"
    assert (grant.model_profile_id, grant.model_index, cost.points) == (
        "000002634:chaos-land-raider",
        1,
        15,
    )
    vehicle = army.unit_by_id(RAIDER)
    assert {"FRAME", "DAEMON"}.issubset(vehicle.keywords)
    (model,) = vehicle.own_models
    assert model.current_wounds == 16
    assert model.wargear_ids.count("000002634:soulshatter-lascannon") == 2

    # Each continuation starts after independent prior damage to the same stock model.
    for hp, penalty in ((1, -1), (5, -1), (6, 0)):
        fork = session.fork()
        _damage(fork, hp, unit_id=RAIDER)
        game = session_from_casualty_checkpoint(fork.lifecycle)
        _reach(game, setup=False, raider=True)
        (completion,) = events(game, "attack_sequence_completion_state_recorded")
        sequence_id = completion["sequence_id"]
        assert isinstance(sequence_id, str)
        sequence = completed_attack_sequence(
            event_records=game.lifecycle.decision_controller.event_log.records,
            sequence_id=sequence_id,
        )
        assert sequence.source_phase is BattlePhase.SHOOTING
        assert sequence.attacking_unit_instance_id == RAIDER
        (pool,) = sequence.attack_pools
        assert pool.attacker_model_instance_id == model.model_instance_id
        assert pool.weapon_profile_id == LASCANNON
        assert pool.target_unit_instance_id == TARGET
        # Only one of the two issued weapons fires, beyond half range.
        assert pool.attacks == 2
        skill = 4 + int("core-rules:benefit-of-cover" in pool.targeting_rule_ids)
        hits = [row for row in events(game, "attack_sequence_step") if row["step"] == "hit"]
        assert len(hits) == pool.attacks
        for row in hits:
            assert row["sequence_id"] == sequence_id
            data = row["payload"]
            assert isinstance(data, dict)
            assert data["weapon_profile_id"] == LASCANNON
            assert data["target_number"] == skill
            assert data["modifier"] == data["capped_modifier"] == penalty
            raw = data["unmodified_roll"]
            assert isinstance(raw, int)
            assert 1 <= raw <= 6
            final = max(1, raw + penalty)
            assert data["final_roll"] == final
            assert data["successful"] is (final >= skill)
        assert_exact_replay(game)
