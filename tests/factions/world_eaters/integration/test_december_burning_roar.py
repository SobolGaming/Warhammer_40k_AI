"""Burning Roar belongs to the Gore Hound in the ordinary December squad."""

from dataclasses import replace

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
from tests.factions.world_eaters.world_eaters_helpers import _fixed_secondary_choice
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase13b_shooting_declaration_helpers import (
    _proposal_from_declarations,
    _proposal_from_request,
)
from tests.psychic_modifier_helpers import pending_request
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.faction_batch01 import events, unit_placement
from tests.support.section04_fixtures import shooting_request, weapon_rows

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
    muster_army,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_daemonkin_v1008 as pact,
)

SHEET = "000004108"
SOURCE = "faction-app:blood-legions:datasheet:flesh-hounds"
ATTACKER = "owner:hounds"
TARGET = "opponent:warlord"
HUNTERS_SOURCE = SOURCE + ":000004108:hunters-from-the-warp"


def _request(
    catalog: ArmyCatalog, player: str, *, ally: bool, attached: bool = False
) -> ArmyMusterRequest:
    units = {"warlord": "000002621"}
    if attached:
        assert ally
        units["lord"] = pact.LORD
    if ally:
        units["hounds"] = SHEET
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
    if attached:
        (paid,) = (e for e in catalog.enhancements if e.enhancement_id == pact.DISCIPLE)
        request = replace(
            request,
            detachment_selection=replace(
                request.detachment_selection, enhancement_ids=(pact.DISCIPLE,)
            ),
            attachment_declarations=(AttachmentDeclaration("lord", "hounds"),),
            enhancement_assignments=(
                EnhancementAssignment(
                    choices[1].model_profile_selections[0].model_profile_id,
                    1,
                    pact.DISCIPLE,
                    "lord",
                    paid.source_id,
                ),
            ),
        )
    cost = calculate_mfm_army_points(catalog=catalog, request=request)
    return replace(
        request,
        unit_points=cost.roster_unit_point_values(),
        enhancement_point_values=cost.roster_enhancement_point_values(),
        points_source_package_id=prices.source_package().source_package_id,
    )


def _checkpoint(
    roster: str = "berzerkers",
    *,
    phase: BattlePhase = BattlePhase.SHOOTING,
    opponent_first: bool = False,
    engaged: bool = False,
    attached: bool = False,
) -> LocalGameSession:
    catalog, geometry = prices.roster_catalog(roster, detachment_id="khorne-daemonkin")
    requests = (
        _request(catalog, "owner", ally=True, attached=attached),
        _request(catalog, "opponent", ally=False),
    )
    first, second = ("opponent", "owner") if opponent_first else ("owner", "opponent")
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id=first,
        defender_player_id=second,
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
        game_id="hounds-roar",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=geometry,
        army_muster_requests=requests,
        player_ids=("owner", "opponent"),
        turn_order=(first, second),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    lc = GameLifecycle()
    lc.start(config)
    state = lc.state
    assert state is not None

    coords = {
        TARGET: (8.6, 21) if engaged and attached else (19.6 if engaged else 27, 22),
        "owner:warlord": (37, 43),
        "owner:lord": (12.7, 21),
    }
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
                        tuple(Pose.at(16, y) for y in (18, 20, 22, 24, 26))
                        if u.unit_instance_id == ATTACKER
                        else (Pose.at(*coords[u.unit_instance_id]),),
                    )
                    for u in army.units
                ),
            )
        )
    if attached:
        from warhammer40k_core.engine.enhancement_effects import apply_enhancement_effects
        from warhammer40k_core.engine.faction_content.runtime import (
            build_runtime_content_bundle_for_armies,
        )

        bundle = build_runtime_content_bundle_for_armies(
            config=config, armies=tuple(state.army_definitions)
        )
        apply_enhancement_effects(
            state=state,
            registry=bundle.enhancement_effect_registry,
            decisions=lc.decision_controller,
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
    state.active_player_id = first
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)
    return session_from_casualty_checkpoint(GameLifecycle.from_payload(lc.to_payload()))


def test_burning_roar_requires_gore_hound() -> None:
    (card,) = (c for c in pact.source_audit().observations if c.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "633fe03446772c0ebf159da87d2965f22289f22351845e956c37dacc212e2f7f"
    assert 'Burning roar\nIGNORES COVER\nTORRENT\n12"\nD6\n-\n4\n0\n1' in card.operative_text
    assert "The Gore Hound is equipped with: burning roar" in card.operative_text
    game = _checkpoint()
    state = game.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("owner")
    assert army is not None
    assert army.roster_legality_report.is_legal
    assert [p.points for p in army.unit_points if p.unit_selection_id == "hounds"] == [75]
    models = army.source_unit_by_id(ATTACKER).own_models
    assert len(models) == 5
    (gore,) = [m for m in models if m.model_profile_id == SHEET + ":gore-hound"]
    ordinary = next(m for m in models if m.model_instance_id != gore.model_instance_id)
    assert pending_request(game).decision_type == "select_shooting_unit"
    q = shooting_request(game, ATTACKER)
    (weapon,) = weapon_rows(q)
    profile = SHEET + ":burning-roar:standard"
    assert weapon["weapon_profile_id"] == profile
    assert weapon["model_instance_id"] == gore.model_instance_id
    proposal = _proposal_from_request(request=q, target_unit_id=TARGET, weapon_profile_id=profile)
    (decl,) = proposal.declarations
    wrong = _proposal_from_declarations(
        request=q,
        declarations=(replace(decl, attacker_model_instance_id=ordinary.model_instance_id),),
    )
    fork = game.fork()
    invalid = fork.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="wrong-hound",
        payload=validate_json_value(wrong.to_payload()),
    )
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert isinstance(invalid.payload, dict)
    report = invalid.payload["proposal_validation"]
    assert isinstance(report, dict)
    violations = report["violations"]
    assert isinstance(violations, list)
    (failure,) = violations
    assert isinstance(failure, dict)
    assert failure["violation_code"] == "weapon_declaration_unavailable"
    assert not events(fork, "shooting_declaration_accepted")
    assert not events(fork, "dice_rolled")
    status = game.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="gore-hound",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    for _ in range(20):
        request = pending_request(game)
        if events(game, "attack_sequence_completion_state_recorded"):
            break
        submit_gameplay_request(game, request)
    (completion,) = events(game, "attack_sequence_completion_state_recorded")
    sequence = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records,
        sequence_id=str(completion["sequence_id"]),
    )
    (pool,) = sequence.attack_pools
    assert pool.attacker_model_instance_id == gore.model_instance_id
    assert pool.weapon_instance_id == decl.weapon_instance_id
    assert pool.weapon_profile_id == profile
    assert pool.target_unit_instance_id == TARGET
    steps = events(game, "attack_sequence_step")
    hits = [r["payload"] for r in steps if r["step"] == "hit"]
    assert 1 <= pool.attacks <= 6
    assert len(hits) == pool.attacks == sum(r["step"] == "wound" for r in steps)
    for hit in hits:
        assert isinstance(hit, dict)
        assert hit["skipped"] is True
        assert hit["successful"] is True
        assert hit["critical"] is False
        assert hit["roll_state"] is None
    assert_exact_replay(game)
    payload = game.to_persistence_payload()
    assert isinstance(payload, dict)
    print(pool.attacks, payload["event_log_hash"])


@pytest.mark.parametrize("roster", ["berzerkers", "vehicle-zerkers"])
def test_allied_collar_damage_scope(roster: str) -> None:
    """Classified ability damage checkpoint, independent of the attacker's activation."""
    from tests.order120_psychic_damage_helpers import official_psychic_damage_source

    from warhammer40k_core.engine.abilities import AbilityCatalogIndex
    from warhammer40k_core.engine.ability_catalog import catalog_ability_records_from_catalog
    from warhammer40k_core.engine.ability_damage_context import ability_damage_source_context
    from warhammer40k_core.engine.catalog_rule_consumption import (
        record_catalog_feel_no_pain_sources_for_unit,
    )
    from warhammer40k_core.engine.damage_allocation import (
        destroy_model_by_rule,
        resolve_feel_no_pain_rolls,
    )
    from warhammer40k_core.engine.dice import DiceRollManager
    from warhammer40k_core.engine.faction_content.feel_no_pain_sources import (
        feel_no_pain_sources_for_damage,
    )
    from warhammer40k_core.engine.feel_no_pain_conditions import (
        feel_no_pain_source_applies_to_attack,
    )
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        mortal_wound_feel_no_pain_sources,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError

    psychic = official_psychic_damage_source()
    context = ability_damage_source_context(
        source=psychic, source_context={"source_rule_id": psychic.source_rule_id}
    )
    game = _checkpoint(roster)
    saved = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for session in (game, restored):
        state = session.lifecycle.state
        assert state is not None
        army = state.army_definition_for_player("owner")
        assert army is not None
        assert army.roster_legality_report.is_legal
        hounds = army.source_unit_by_id(ATTACKER)
        assert len(hounds.own_models) == 5
        for model_id in hounds.own_model_ids():
            assert not mortal_wound_feel_no_pain_sources(state=state, model_instance_id=model_id)
            granted = mortal_wound_feel_no_pain_sources(
                state=state, model_instance_id=model_id, source_context=context
            )
            assert len(granted) == 1, (model_id, granted)
            (source,) = granted
            assert source.threshold == 3
            assert not source.mortal_wounds
            assert source.source_id.startswith(army.source_package_id + ":catalog-ability:")
            assert SOURCE in source.source_id
            assert SHEET + ":collar-of-khorne" in source.source_id
            assert feel_no_pain_source_applies_to_attack(source=source, is_psychic_attack=True)
            assert not feel_no_pain_source_applies_to_attack(source=source, is_psychic_attack=False)
            assert (
                feel_no_pain_sources_for_damage(state=state, model_instance_id=model_id) == granted
            )
        (other,) = army.source_unit_by_id("owner:warlord").own_model_ids()
        assert all(
            SOURCE not in candidate.source_id
            for candidate in feel_no_pain_sources_for_damage(state=state, model_instance_id=other)
        )

        assert session.to_persistence_payload() == saved
        lost, survivor, *_ = hounds.own_model_ids()
        (protection,) = mortal_wound_feel_no_pain_sources(
            state=state, model_instance_id=lost, source_context=context
        )
        resolution = resolve_feel_no_pain_rolls(
            manager=DiceRollManager(state.private_rng_seed),
            source=protection,
            player_id=army.player_id,
            model_instance_id=lost,
            requested_wounds=6,
        )
        assert len(resolution.rolls) == 6
        assert all(
            r.source == protection and r.successful == (r.roll_state.current_total >= 3)
            for r in resolution.rolls
        )
        if session is restored:
            destroy_model_by_rule(state=state, model_instance_id=lost)
            assert not feel_no_pain_sources_for_damage(state=state, model_instance_id=lost)
            assert feel_no_pain_sources_for_damage(state=state, model_instance_id=survivor) == (
                protection,
            )
            continue
        catalog, _ = prices.roster_catalog(roster, detachment_id=pact.DETACHMENT)
        index = AbilityCatalogIndex.from_records(catalog_ability_records_from_catalog(catalog))
        recorded = record_catalog_feel_no_pain_sources_for_unit(
            state=state,
            ability_index=index,
            unit=hounds,
            current_model_instance_ids=hounds.own_model_ids(),
        )
        assert tuple(mid for mid, _ in recorded) == tuple(sorted(hounds.own_model_ids()))
        for mid, materialized in recorded:
            assert feel_no_pain_sources_for_damage(state=state, model_instance_id=mid) == (
                materialized,
            )
        state.record_model_feel_no_pain_sources(
            model_instance_id=lost, sources=(replace(protection, threshold=4),)
        )
        with pytest.raises(GameLifecycleError, match="Feel No Pain source identity is duplicated"):
            feel_no_pain_sources_for_damage(state=state, model_instance_id=lost)


@pytest.mark.parametrize("attached", [True, False])
@pytest.mark.parametrize("use", [True, False])
def test_hunters_opponent_turn_end_choice(use: bool, attached: bool) -> None:
    from warhammer40k_core.engine.reserves import ReserveKind, ReserveOrigin, ReserveStatus

    game = _checkpoint(phase=BattlePhase.FIGHT, opponent_first=True, attached=attached)
    state = game.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("owner")
    assert army is not None
    unit = army.source_unit_by_id(ATTACKER)
    assert army.roster_legality_report.is_legal
    assert SOURCE in unit.datasheet_source_ids
    (hunters,) = (
        ability for ability in unit.datasheet_abilities if ability.source_id == HUNTERS_SOURCE
    )
    assert hunters.ability_id == SHEET + ":hunters-from-the-warp"
    (collar,) = (
        ability
        for ability in unit.datasheet_abilities
        if ability.ability_id == SHEET + ":collar-of-khorne"
    )
    assert collar.source_id == SOURCE
    request = pending_request(game)
    assert request.decision_type == "select_faction_rule_turn_end_option"
    assert request.actor_id == "owner"
    data = request.payload
    assert isinstance(data, dict)
    assert data["source_rule_id"] == HUNTERS_SOURCE
    assert data["ability_id"] == SHEET + ":hunters-from-the-warp"
    assert data["active_player_id"] == "opponent"
    assert data["target_unit_instance_id"] == ATTACKER
    assert len(request.options) == 2
    (choice,) = (
        option
        for option in request.options
        if isinstance(option.payload, dict) and option.payload["use_ability"] is use
    )
    saved = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    status = restored.submit_option(
        request_id=request.request_id, option_id=choice.option_id, result_id="hunters"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    (event,) = events(
        restored,
        "catalog_ir_turn_end_reserves_used" if use else "catalog_ir_turn_end_reserves_declined",
    )
    assert event["use_ability"] is use
    assert event["request_id"] == request.request_id
    assert event["result_id"] == "hunters"
    assert event["source_rule_id"] == HUNTERS_SOURCE
    assert event["target_unit_instance_id"] == ATTACKER
    state = restored.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert state.battlefield_state.is_unit_placed(ATTACKER) is not use
    reserve = state.reserve_state_for_unit(ATTACKER)
    if attached:
        assert state.battlefield_state.is_unit_placed("owner:lord") is not use
        assert state.reserve_state_for_unit("owner:lord") == reserve
    if use:
        assert reserve is not None
        assert reserve.unit_instance_id == ("attached-unit:" + ATTACKER if attached else ATTACKER)
        assert reserve.status is ReserveStatus.IN_RESERVES
        assert reserve.reserve_origin is ReserveOrigin.DURING_BATTLE_ABILITY
        assert reserve.reserve_kind is ReserveKind.STRATEGIC_RESERVES
        assert reserve.source_rule_ids == (HUNTERS_SOURCE,)
        assert reserve.to_payload() == event["reserve_state"]
    else:
        assert reserve is None
        assert event["reserve_state"] is None
    assert_exact_replay(restored)


@pytest.mark.parametrize(
    ("opponent_first", "engaged", "attached"),
    [(False, False, False), (True, True, False), (True, False, False), (True, True, True)],
)
def test_hunters_current_eligibility(opponent_first: bool, engaged: bool, attached: bool) -> None:
    from warhammer40k_core.engine.faction_content.runtime import (
        build_runtime_content_bundle_for_armies,
    )
    from warhammer40k_core.engine.turn_end_hooks import TurnEndRequestContext
    from warhammer40k_core.engine.unit_proximity import unit_within_enemy_engagement_range

    lc = _checkpoint(
        phase=BattlePhase.FIGHT, opponent_first=opponent_first, engaged=engaged, attached=attached
    ).lifecycle
    state = lc.state
    assert state is not None
    assert unit_within_enemy_engagement_range(state=state, unit_instance_id=ATTACKER) is engaged
    if attached:
        from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
        from warhammer40k_core.engine.physical_engagement import (
            physical_geometry_models_for_rules_unit,
        )

        scenario = battlefield_scenario_for_state(state=state)
        (enemy,) = physical_geometry_models_for_rules_unit(
            scenario=scenario, unit_instance_id=TARGET
        )
        group = physical_geometry_models_for_rules_unit(
            scenario=scenario, unit_instance_id=ATTACKER
        )
        army = state.army_definition_for_player("owner")
        assert army is not None
        assert len(group) == 6
        assert all(enemy.range_to(model) > 0 for model in group)
        assert (
            tuple(
                model.model_id
                for model in group
                if enemy.range_to(model)
                <= state.runtime_ruleset_descriptor().engagement_policy.horizontal_inches
            )
            == army.source_unit_by_id("owner:lord").own_model_ids()
        )
    bundle = build_runtime_content_bundle_for_armies(
        config=lc.config, armies=tuple(state.army_definitions)
    )
    candidates = bundle.turn_end_hook_registry.candidates_for(
        TurnEndRequestContext(state, lc.decision_controller, BattlePhase.FIGHT)
    )
    assert [
        c.participant.player_id
        for c in candidates
        if c.participant.source_rule_id == HUNTERS_SOURCE
    ] == (["owner"] if opponent_first and not engaged else [])
