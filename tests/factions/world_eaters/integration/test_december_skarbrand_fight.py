"""December Skarbrand in a witnessed Advance and two damaged Fight modes."""

from dataclasses import replace

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.world_eaters_helpers import _fixed_secondary_choice
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.faction_batch01 import events, request, unit_placement
from tests.support.section04_fixtures import finish_attacks

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.fight_resolution import (
    MeleeDeclarationProposal,
    MeleeDeclarationProposalRequest,
    MeleeTargetAllocation,
    MeleeWeaponDeclaration,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_daemonkin_v1008 as pact,
)

SHEET = "000004104"
SOURCE = "faction-app:blood-legions:datasheet:skarbrand"
GEAR = SHEET + ":slaughter-and-carnage"
ATTACKER = "owner:skarbrand"
TARGET = "opponent:warlord"
LORD = "000004105"
LORD_SOURCE = "faction-app:blood-legions:datasheet:bloodthirster"


def _request(
    catalog: ArmyCatalog, player: str, *, ally: bool, bloodletters: bool = False, lords: int = 0
) -> ArmyMusterRequest:
    units = {"warlord": "000002621"}
    if ally:
        units["skarbrand"] = SHEET
    if bloodletters:
        units["bloodletters"] = "000004106"
    for index in range(lords):
        units[f"lord-{index}"] = LORD
    choices = tuple(
        UnitMusterSelection(
            key,
            uid,
            tuple(
                ModelProfileSelection(c.model_profile_id, c.min_models)
                for c in catalog.datasheet_by_id(uid).composition
            ),
        )
        for key, uid in units.items()
    )
    request = ArmyMusterRequest(
        army_id=player,
        player_id=player,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection("world-eaters", ("khorne-daemonkin",)),
        force_disposition_id="reconnaissance",
        unit_selections=choices,
        warlord_selection=WarlordSelection(
            choices[0].model_profile_selections[0].model_profile_id,
            1,
            choices[0].unit_selection_id,
            "fixture:warlord",
        ),
        battle_size=BattleSize.STRIKE_FORCE,
        roster_legality_required=True,
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=request)
    return replace(
        request,
        unit_points=cost.roster_unit_point_values(),
        points_source_package_id=prices.source_package().source_package_id,
    )


def _checkpoint(
    phase: BattlePhase,
    coords: dict[str, tuple[float, float]],
    *,
    bloodletters: bool = False,
    opposing_letters_only: bool = False,
    lords: int = 0,
) -> tuple[GameLifecycle, GameConfig]:
    catalog, geometry = prices.roster_catalog("berzerkers", detachment_id="khorne-daemonkin")
    requests = (
        _request(catalog, "owner", ally=True, bloodletters=bloodletters, lords=lords),
        _request(
            catalog, "opponent", ally=False, bloodletters=bloodletters or opposing_letters_only
        ),
    )
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="owner",
        defender_player_id="opponent",
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="reconnaissance",
    )
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="pact-fixture",
        deployment_map_id="pact-fixture",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    config = GameConfig(
        game_id="skarbrand-strike",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=geometry,
        army_muster_requests=requests,
        player_ids=("owner", "opponent"),
        turn_order=("owner", "opponent"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    lc = GameLifecycle()
    lc.start(config)
    state = lc.state
    assert state is not None

    placed: list[PlacedArmy] = []
    for req in requests:
        army = muster_army(catalog=catalog, request=req, model_geometries=geometry)
        state.record_army_definition(army)
        state.record_secondary_mission_choice(_fixed_secondary_choice(player_id=army.player_id))
        placed.append(
            PlacedArmy(
                army.army_id,
                army.player_id,
                tuple(
                    unit_placement(
                        army.army_id,
                        army.player_id,
                        u,
                        _fixture_poses(coords[u.unit_instance_id], len(u.own_models)),
                    )
                    for u in army.units
                ),
            )
        )
    state.record_battlefield_state(
        BattlefieldRuntimeState(
            config.game_id,
            mission.battlefield_width_inches,
            mission.battlefield_depth_inches,
            placed_armies=tuple(placed),
            terrain_features=mission.terrain_features,
        )
    )
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    state.battle_round = 1
    state.active_player_id = "owner"
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)

    return lc, config


def _fixture_poses(point: tuple[float, float], count: int) -> tuple[Pose, ...]:
    x, y = point
    if count == 1:
        return (Pose.at(x, y),)
    assert count == 10
    return tuple(Pose.at(x + 1.5 * (i // 5), y + 1.5 * (i % 5)) for i in range(count))


def _fight(*, lord_gap: float | None = None) -> LocalGameSession:
    # The two 100 mm bases are within engagement range. The friendly Warlord stays clear.
    coords: dict[str, tuple[float, float]] = {
        TARGET: (20.4, 22),
        "owner:warlord": (37, 43),
        ATTACKER: (16, 22),
    }
    if lord_gap is not None:
        # Facing 0, 120 mm long axis of the oval and 100 mm round.
        coords["owner:lord-0"] = (16 - 110 / 25.4 - lord_gap, 22)
    lc, _ = _checkpoint(BattlePhase.FIGHT, coords, lords=int(lord_gap is not None))
    state = lc.state
    assert state is not None
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=ATTACKER
    ) == (TARGET,)
    # Record the prior damage through the engine before rooting the replay here.
    apply_direct_mortal_wounds_to_unit(
        state=state,
        decisions=lc.decision_controller,
        application_id=f"fixture:prior-damage:{ATTACKER}",
        source_rule_id="fixture:prior-damage",
        source_context={"source_kind": "fixture_preexisting_casualties"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id="opponent",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.FIGHT,
            source_step="fixture_preexisting_casualties",
        ),
        target_unit_instance_id=ATTACKER,
        mortal_wounds=13,
    )

    return session_from_casualty_checkpoint(GameLifecycle.from_payload(lc.to_payload()))


def _declare(g: LocalGameSession) -> MeleeDeclarationProposalRequest:
    status = g.advance_until_decision_or_terminal()
    for i in range(2):
        step = request(status, "submit_movement_proposal")
        move = MovementProposalRequest.from_decision_request_payload(step.payload)
        assert move.proposal_kind == ProposalKind.PILE_IN
        assert isinstance(move.context, dict)
        status = g.submit_parameterized_payload(
            request_id=step.request_id,
            result_id=f"pile-{i}",
            payload=validate_json_value(
                {
                    "proposal_request_id": step.request_id,
                    "proposal_kind": move.proposal_kind.value,
                    "unit_instance_id": move.unit_instance_id,
                    "movement_phase_action": move.movement_phase_action,
                    "movement_mode": move.context["movement_mode"],
                }
            ),
        )
    choice = request(status, "select_fight_activation")
    assert choice.actor_id == "owner"
    (first,) = choice.options
    status = g.submit_option(
        request_id=choice.request_id, option_id=first.option_id, result_id="swing"
    )
    step = request(status, "submit_melee_declaration")
    p = MeleeDeclarationProposalRequest.from_decision_request(step)
    assert p.unit_instance_id == ATTACKER
    assert p.target_unit_instance_ids == (TARGET,)
    return p


@pytest.fixture(scope="module")
def pre_activation() -> LocalGameSession:
    return _fight()


def test_skarbrand_damaged_strike_budget_and_replay(pre_activation: LocalGameSession) -> None:
    _assert_mode(pre_activation.fork(), "strike", 8, "2+\n16\n-4\n6")


def test_skarbrand_damaged_sweep_budget_and_replay(pre_activation: LocalGameSession) -> None:
    _assert_mode(pre_activation.fork(), "sweep", 16, "2+\n8\n-2\n2")


def _assert_mode(
    game: LocalGameSession, mode: str, base: int, stats: str, *, hit_bonus: int | None = None
) -> None:
    profile = GEAR + ":" + mode
    (card,) = (o for o in pact.source_audit().observations if o.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "b6e3b12da4e491ec3326ab6e35abbb6802bd56dd9da1732caa4a854d074532cd"
    assert "DAMAGED: 1-7 WOUNDS REMAINING" in card.operative_text
    assert f"Slaughter and Carnage ({mode})\n{base}\n{stats}" in card.operative_text
    state = game.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("owner")
    assert army is not None
    (bearer,) = army.source_unit_by_id(ATTACKER).own_models
    assert bearer.current_wounds == 7
    p = _declare(game)
    (row,) = (
        r for r in p.available_weapons if isinstance(r, dict) and r["weapon_profile_id"] == profile
    )
    declared = row["weapon_profile"]
    assert isinstance(declared, dict)
    printed = declared["attack_profile"]
    assert isinstance(printed, dict)
    assert printed["fixed_attacks"] == base
    assert row["engaged_target_unit_instance_ids"] == [TARGET]
    assert row["model_instance_id"] == bearer.model_instance_id
    assert row["wargear_id"] == GEAR
    instance = row["weapon_instance_id"]
    assert isinstance(instance, str)
    selection = MeleeWeaponDeclaration(
        attacker_model_instance_id=bearer.model_instance_id,
        wargear_id=GEAR,
        weapon_profile_id=profile,
        weapon_instance_id=instance,
        target_allocations=(MeleeTargetAllocation(TARGET),),
    )
    proposal = MeleeDeclarationProposal(
        p.request_id,
        p.proposal_kind,
        p.actor_id,
        p.battle_round,
        p.unit_instance_id,
        p.source_decision_request_id,
        p.source_decision_result_id,
        (selection,),
    )
    status = game.submit_parameterized_payload(
        request_id=p.request_id,
        result_id=mode,
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    finish_attacks(game)
    (receipt,) = events(game, "attack_sequence_completion_state_recorded")
    sequence_id = receipt["sequence_id"]
    assert isinstance(sequence_id, str)
    completed = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records, sequence_id=sequence_id
    )
    assert completed.attacking_unit_instance_id == ATTACKER
    assert completed.source_phase == BattlePhase.FIGHT
    (pool,) = completed.attack_pools
    assert pool.weapon_profile_id == profile
    assert pool.target_unit_instance_id == TARGET
    assert pool.attacker_model_instance_id == bearer.model_instance_id
    attacks = pool.weapon_profile.attack_profile
    assert attacks.source_fixed_value == base
    by_id = {bonus.modifier_id: bonus for bonus in attacks.modifiers}
    assert attacks.fixed_attacks == pool.attacks == base + 3
    (aura,) = (
        modifier for modifier in attacks.modifiers if modifier.modifier_id != SHEET + ":damaged"
    )
    assert aura.modifier_id == SHEET + ":rage-embodied:aura"
    assert aura.source_id == SOURCE
    assert aura.operand == 1
    bonus = by_id[SHEET + ":damaged"]
    assert bonus.modifier_id == SHEET + ":damaged"
    assert bonus.source_id == SOURCE
    assert bonus.operand == 2
    hits = [
        r
        for r in events(game, "attack_sequence_step")
        if r["step"] == "hit" and r["sequence_id"] == sequence_id
    ]
    assert len(hits) == pool.attacks
    for hit in hits:
        payload = hit["payload"]
        assert isinstance(payload, dict)
        assert payload["weapon_profile_id"] == profile
        assert payload["skipped"] is False
        assert isinstance(payload["unmodified_roll"], int)
        if hit_bonus is not None:
            assert payload["modifier"] == payload["capped_modifier"] == hit_bonus
            assert payload["final_roll"] == max(1, payload["unmodified_roll"] + hit_bonus)
    assert_exact_replay(game)


def test_murderlust_after_witnessed_advance() -> None:
    from tests.charge_distance_helpers import select_targets
    from tests.support.section09_fixtures import propose
    from tests.support.section11_fixtures import begin, choose, witness
    from tests.support.section11_fixtures import propose as charge

    (card,) = (o for o in pact.source_audit().observations if o.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "b6e3b12da4e491ec3326ab6e35abbb6802bd56dd9da1732caa4a854d074532cd"
    assert (
        "Murderlust\n\nThis unit is eligible to declare a charge in a turn in which it Advanced."
        in card.operative_text
    )
    # Both 100 mm owner models finish equally close to the same enemy.
    # Keep both Advances outside Engagement Range and charge directly forward.
    control = "owner:warlord"
    lc, _ = _checkpoint(
        BattlePhase.MOVEMENT, {TARGET: (24, 22), control: (24, 14.8), ATTACKER: (16.8, 22)}
    )
    game = session_from_casualty_checkpoint(GameLifecycle.from_payload(lc.to_payload()))
    state = game.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("owner")
    assert army is not None
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    q = begin(game)
    for uid, end in ((ATTACKER, Pose.at(17.8, 22)), (control, Pose.at(24, 15.8))):
        assert q.decision_type == "select_movement_unit"
        action = choose(game, uid, result_id=uid + ":select")
        assert action.decision_type == "select_movement_action"
        movement = choose(game, "advance", result_id=uid + ":advance")
        assert movement.decision_type == "submit_movement_proposal"
        status = propose(
            game, movement, army.source_unit_by_id(uid), (end,), result_id=uid + ":path"
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
        q = begin(game)
    state = game.lifecycle.state
    assert state is not None
    advanced = {row.unit_instance_id: row for row in state.advanced_unit_states}
    assert set(advanced) == {control, ATTACKER}
    assert not advanced[control].can_declare_charge
    assert not advanced[ATTACKER].can_shoot
    assert advanced[ATTACKER].can_declare_charge
    (receipt,) = events(game, "advance_eligibility_hooks_resolved")
    assert receipt["unit_instance_id"] == ATTACKER
    assert receipt["result_id"] == ATTACKER + ":path"
    grants = receipt["grants"]
    assert isinstance(grants, list)
    (grant,) = grants
    assert isinstance(grant, dict)
    assert grant["hook_id"] == "catalog-ir:can-advance-and-charge"
    evidence = grant["replay_payload"]
    assert isinstance(evidence, dict)
    assert evidence["ability_ids"] == [SHEET + ":murderlust"]
    assert evidence["source_rule_ids"] == [SOURCE]
    assert q.decision_type == "select_charging_unit"
    assert {x.option_id for x in q.options} == {"complete_charge_phase", ATTACKER}
    checkpoint = game.to_persistence_payload()
    game = LocalGameSession.from_persistence_payload(checkpoint)
    assert game.to_persistence_payload() == checkpoint
    targets = choose(game, ATTACKER)
    (roll,) = events(game, "charge_roll_resolved")
    assert roll["reachable_target_unit_instance_ids"] == [TARGET]
    assert roll["charge_move_available"] is True
    move = select_targets(game, targets, (TARGET,))
    assert move.decision_type == "submit_movement_proposal"
    restored = game.lifecycle.state
    assert restored is not None
    result = charge(game, ATTACKER, (TARGET,), witness(restored, ATTACKER, 2.2))
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.message
    (completed,) = events(game, "charge_move_completed")
    assert completed["unit_instance_id"] == ATTACKER
    assert game.lifecycle.state is not None
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=game.lifecycle.state, unit_instance_id=ATTACKER
    ) == (TARGET,)
    assert_exact_replay(game)


@pytest.mark.parametrize("extra", [0.0, 0.01])
def test_rage_embodied_aura_real_bearer_and_recipient_filters(extra: float) -> None:
    from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext

    # 100mm Skarbrand and 32mm Bloodletter bases: first model's edge is 6"
    # away (or 0.01" further); the rest of the unit is placed further away.
    lc, config = _checkpoint(
        BattlePhase.FIGHT,
        {
            ATTACKER: (16, 16),
            "owner:bloodletters": (22 + 66 / 25.4 + extra, 16),
            "opponent:bloodletters": (16, 20),
            "owner:warlord": (16, 11),
            TARGET: (35, 35),
        },
        bloodletters=True,
    )
    state = lc.state
    assert state is not None
    catalog = config.army_catalog
    registry = build_runtime_content_bundle_for_armies(
        config=config,
        armies=tuple(state.army_definitions),
    ).runtime_modifier_registry

    def aura_delta(unit_id: str, gear_id: str, mode: str | None = None) -> int:
        owner = unit_id.split(":")[0]
        army = state.army_definition_for_player(owner)
        assert army is not None
        model = army.source_unit_by_id(unit_id).own_models[0]
        gear = next(g for g in catalog.wargear if g.wargear_id == gear_id)
        profile = next(
            p for p in gear.weapon_profiles if mode is None or p.profile_id.endswith(mode)
        )
        context = WeaponProfileModifierContext(
            state,
            BattlePhase.FIGHT,
            unit_id,
            model.model_instance_id,
            TARGET if owner == "owner" else "owner:warlord",
            profile,
        )
        modified = registry.modified_weapon_profile(context)
        found = tuple(
            m.operand
            for m in modified.attack_profile.modifiers
            if m.modifier_id == SHEET + ":rage-embodied:aura"
        )
        assert found in ((), (1,))
        return int(bool(found))

    assert aura_delta("opponent:bloodletters", "000004106:hellblade") == 0
    assert aura_delta("owner:warlord", "000002621:samniarius-and-spinegrinder", ":strike") == 0
    assert aura_delta(ATTACKER, SHEET + ":bellow-of-endless-fury") == 0
    assert aura_delta("owner:bloodletters", "000004106:hellblade") == (extra == 0.0)

    if extra == 0.0:
        apply_direct_mortal_wounds_to_unit(
            state=state,
            decisions=lc.decision_controller,
            application_id="fixture:rage-source-destroyed",
            source_rule_id="fixture:prior-damage",
            source_context={"source_kind": "fixture_preexisting_casualties"},
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id="opponent",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=BattlePhase.FIGHT,
                source_step="fixture_preexisting_casualties",
            ),
            target_unit_instance_id=ATTACKER,
            mortal_wounds=20,
        )
        assert aura_delta("owner:bloodletters", "000004106:hellblade") == 0


@pytest.mark.parametrize(("gap", "bonus"), [(6.0, 1), (6.01, 0)])
def test_daemon_lord_hit_aura_during_fight(gap: float, bonus: int) -> None:
    (card,) = (o for o in pact.source_audit().observations if o.source_id == LORD_SOURCE)
    assert card.capture_sha256 == "d3b2e7263ce6c637062c7976906b0fb6f52a513bb18fa8058855fa035e50e37a"
    assert (
        'While a friendly BLOOD LEGIONS unit is within 6" of this model, each time '
        "a model in that unit makes a melee attack, add 1 to the Hit roll." in card.operative_text
    )
    game = _fight(lord_gap=gap)
    state = game.lifecycle.state
    assert state is not None
    assert all(army.roster_legality_report.is_legal for army in state.army_definitions)
    _assert_mode(game, "strike", 8, "2+\n16\n-4\n6", hit_bonus=bonus)


def test_daemon_lord_same_aura_once_and_recipients() -> None:
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds

    from warhammer40k_core.engine.runtime_modifiers import HitRollModifierContext

    lc, config = _checkpoint(
        BattlePhase.FIGHT,
        {
            ATTACKER: (16, 16),
            "owner:lord-0": (11, 16),
            "owner:lord-1": (21, 16),
            "owner:warlord": (11, 11),
            TARGET: (37, 43),
            "opponent:bloodletters": (20, 20),
        },
        opposing_letters_only=True,
        lords=2,
    )
    state = lc.state
    assert state is not None
    catalog = config.army_catalog
    registry = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    ).runtime_modifier_registry

    def modifiers(
        unit_id: str, profile_id: str, phase: BattlePhase = BattlePhase.FIGHT
    ) -> tuple[int, ...]:
        owner = unit_id.split(":")[0]
        army = state.army_definition_for_player(owner)
        assert army is not None
        model = army.source_unit_by_id(unit_id).own_models[0]
        (profile,) = (
            w
            for g in catalog.wargear
            if g.wargear_id in model.wargear_ids
            for w in g.weapon_profiles
            if w.profile_id == profile_id
        )
        context = HitRollModifierContext(
            state,
            unit_id,
            model.model_instance_id,
            TARGET if owner == "owner" else "owner:warlord",
            profile,
            phase,
        )
        return tuple(
            m.operand for m in registry.hit_roll_modifiers(context) if m.source_id == LORD_SOURCE
        )

    assert modifiers(ATTACKER, GEAR + ":strike") == (1,)
    assert modifiers("owner:lord-0", LORD + ":great-axe-of-khorne:strike") == (1,)
    assert modifiers("owner:warlord", "000002621:samniarius-and-spinegrinder:strike") == ()
    assert modifiers("opponent:bloodletters", "000004106:hellblade:standard") == ()
    assert modifiers("owner:lord-0", LORD + ":hellfire-breath:standard", BattlePhase.SHOOTING) == ()

    for index, expected in enumerate(((1,), ())):
        army = state.army_definition_for_player("owner")
        assert army is not None
        unit_id = f"owner:lord-{index}"
        destroy_models_with_recorded_mortal_wounds(
            state=state,
            decisions=lc.decision_controller,
            unit_instance_id=unit_id,
            model_instance_ids=army.source_unit_by_id(unit_id).own_model_ids(),
            application_id=f"lord-loss-{index}",
            destroying_player_id="opponent",
        )
        assert modifiers(ATTACKER, GEAR + ":strike") == expected
