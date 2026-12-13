"""Strict December Priority Assets roster, native deployment and two complete rounds."""

from dataclasses import replace
from typing import cast

import pytest
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import (
    EnhancementAssignment,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    rule,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayArtifactPayload, ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)

LAYOUT = "priority-assets-vs-priority-assets-layout-1"
SETUP = {
    "select_secondary_missions": "fixed:assassination:bring_it_down",
    "select_reserve_declaration": "complete_reserve_declarations",
    "select_prebattle_action": "complete_prebattle_actions",
}


def config_for_cult(*, bodyguard: str | None = None) -> GameConfig:
    catalog, geometries = prices.roster_catalog("berzerkers")
    catalog = cult.with_cult_of_blood(catalog)
    base = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    goremongers = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id="goremongers",
            datasheet_id="000004076",
            model_profile_selections=(
                ModelProfileSelection("000004076:blood-herald", 1),
                ModelProfileSelection("000004076:goremongers", 7),
            ),
        ),
        declared_points=70,
    )
    roster = replace(
        base,
        army_list_id="cult-december",
        name="Priority Assets",
        units=(
            *(
                row
                for row in base.units
                if row.selection.unit_selection_id in ("angron", "jakhals")
            ),
            goremongers,
        ),
        declared_total_points=485,
        attachment_declarations=(),
        dedicated_transport_manifests=(),
        detachment_selection=replace(base.detachment_selection, detachment_ids=(cult.DETACHMENT,)),
        force_disposition_id="priority-assets",
        provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
    )
    if bodyguard is not None:
        (leader,) = (u for u in base.units if u.selection.unit_selection_id == "slaughterbound")
        (profile,) = leader.selection.model_profile_selections
        (points,) = (
            item
            for f in prices.source_package().factions
            if f.faction_id == cult.FACTION
            for d in f.detachments
            if d.detachment_id == cult.DETACHMENT
            for item in d.enhancements
            if item.enhancement_id == cult.BUTCHER
        )
        total = leader.declared_points + points.points
        roster = replace(
            roster,
            units=(*roster.units, replace(leader, declared_points=total)),
            declared_total_points=roster.declared_total_points + total,
            detachment_selection=replace(
                roster.detachment_selection, enhancement_ids=(cult.BUTCHER,)
            ),
            enhancement_assignments=(
                EnhancementAssignment(
                    profile.model_profile_id,
                    1,
                    cult.BUTCHER,
                    leader.selection.unit_selection_id,
                    points.source_id,
                ),
            ),
            attachment_declarations=(
                AttachmentDeclaration(leader.selection.unit_selection_id, bodyguard),
            ),
        )
    return GameConfig(
        game_id="cult-native",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=geometries,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_list=roster,
                points_source_package=prices.source_package(),
                army_id=f"cult-{side}",
                player_id=f"player-{side}",
            )
            for side in ("a", "b")
        ),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=current_tournament_mission_pack(),
            mission_pool_entry_id=f"mission-{LAYOUT}",
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id=roster.force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=roster.force_disposition_id,
        ),
    )


def _pose(index: int, player: str, model: str) -> Pose:
    if ":angron:" in model:
        x, y = 10.9, 56.5
    else:
        columns, x0 = (5, 1.3) if ":jakhals:" in model else (4, 14.5)
        x, y = x0 + 1.56 * (index % columns), 55 + 1.56 * (index // columns)
    return Pose.at(x, y) if player == "player-a" else Pose.at(44 - x, 60 - y)


def test_cult_muster_is_local_to_the_selected_detachment() -> None:
    config = config_for_cult()
    catalog = config.army_catalog
    assert catalog is not None
    request = config.army_muster_requests[0]
    assert request.points_source_package_id == "gw-11e-mfm-2026-12"
    assert request.roster_legality_required
    army = muster_army(catalog=catalog, request=request, model_geometries=config.model_geometries)
    assert army.roster_legality_report.is_legal
    assert sum(row.points for row in army.unit_points) == 485
    for unit in army.units:
        granted = unit.datasheet_id != "000002621"
        assert ("BATTLELINE" in unit.keywords) == granted
        assert "BATTLELINE" not in catalog.datasheet_by_id(unit.datasheet_id).effective_keywords
        for model in unit.own_models:
            assert ("BATTLELINE" in model.keywords) == granted
            assert (cult.KEYWORDS in model.keyword_assignment.source_ids) == granted
    bad = replace(request, force_disposition_id="purge-the-foe")
    assert not validate_roster_legality(catalog=catalog, request=bad).is_legal


@pytest.mark.parametrize("bodyguard", ["jakhals", "goremongers"])
def test_butcher_lord_bearer_and_mfm_attachment(bodyguard: str) -> None:
    from warhammer40k_core.engine.deployment_ability_queries import rules_unit_has_infiltrators
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.unit_abilities import unit_has_infiltrators

    config = config_for_cult(bodyguard=bodyguard)
    assert config.army_catalog is not None
    request = config.army_muster_requests[0]
    illegal = replace(
        request,
        enhancement_assignments=(),
        enhancement_point_values=(),
        detachment_selection=replace(request.detachment_selection, enhancement_ids=()),
    )
    report = validate_roster_legality(
        catalog=config.army_catalog, request=illegal, model_geometries=config.model_geometries
    )
    assert "attachment_declaration_invalid" in {v.violation_code for v in report.violations}
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definitions[0]
    (formation,) = army.attached_units
    assert formation.attachment_source_ids == (
        request.enhancement_point_values[0].source_id + ":leader",
    )
    leader = next(u for u in army.units if u.datasheet_id == "000004103")
    assert unit_has_infiltrators(leader)
    view = rules_unit_view_by_id(state=state, unit_instance_id=leader.unit_instance_id)
    assert rules_unit_has_infiltrators(state=state, view=view) == (bodyguard == "goremongers")
    checkpoint = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )


@pytest.mark.parametrize("idol", [cult.RAGE, cult.WRATH, cult.BLOOD])
def test_cult_command_and_exact_replay(idol: str) -> None:
    session = play_cult(stop_after_first_choice=True, opening=idol)
    _assert_exact_replay(session)
    _assert_idol_boundaries(session, config_for_cult(), idol)


def test_cult_two_rounds_and_exact_replay() -> None:
    play_cult(stop_after_first_choice=False)


def play_cult(*, stop_after_first_choice: bool, opening: str = cult.RAGE) -> LocalGameSession:
    from warhammer40k_core.engine.decision_request import DecisionError

    config = config_for_cult()
    session = LocalGameSession()
    session.start(config)
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    selections: list[tuple[str | None, str]] = []
    for index in range(160):
        status = session.advance_until_decision_or_terminal()
        if state.battle_round == 3:
            break
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        family = request.decision_type
        result_id = f"cult:{index}"
        if request.is_parameterized_submission_request():
            payload = (
                deployment_placement_payload_for_request(
                    session.lifecycle,
                    request=request,
                    pose_factory=_pose,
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
            elif isinstance(request.payload, dict) and request.payload.get("hook_id") == rule.HOOK:
                round_number = state.battle_round
                mode = (
                    (opening, cult.WRATH)[round_number - 1]
                    if request.actor_id == "player-a"
                    else (cult.BLOOD, cult.RAGE)[round_number - 1]
                )
                option = f"{rule.HOOK}:{mode}"
                issued = {o.option_id for o in request.options}
                assert option in issued
                assert len(issued) == 5 - round_number
                for actor, spent in selections:
                    if actor == request.actor_id:
                        assert f"{rule.HOOK}:{spent}" not in issued
                assert not any(
                    effect.source_rule_id == rule.HOOK
                    and effect.owner_player_id == request.actor_id
                    for effect in state.persisting_effects
                )
                before = session.to_persistence_payload()
                with pytest.raises(DecisionError, match="finite action space"):
                    session.submit_option(
                        request_id=request.request_id,
                        option_id=f"{rule.HOOK}:invalid",
                        result_id=f"{result_id}:invalid",
                    )
                assert session.to_persistence_payload() == before
                selections.append((request.actor_id, mode))
            else:
                option = choices.choose_option(request=request)
            status = session.submit_option(
                request_id=request.request_id, option_id=option, result_id=result_id
            )
        assert status.status_kind in (
            LifecycleStatusKind.ADVANCED,
            LifecycleStatusKind.WAITING_FOR_DECISION,
        ), (family, status.payload)
        if isinstance(request.payload, dict) and request.payload.get("hook_id") == rule.HOOK:
            actor, mode = selections[-1]
            assert actor is not None
            for unit in next(a for a in state.army_definitions if a.player_id == actor).units:
                assert rule.active(state, unit.unit_instance_id, mode) == (
                    unit.datasheet_id != "000002621"
                )
            if stop_after_first_choice:
                assert selections == [("player-a", opening)]
                return session
    else:
        pytest.fail("Two native rounds exceeded the decision budget.")
    assert selections == [
        ("player-a", cult.RAGE),
        ("player-b", cult.BLOOD),
        ("player-a", cult.WRATH),
        ("player-b", cult.RAGE),
    ]
    assert (
        sum(
            event.event_type == "fight_phase_completed"
            for event in session.lifecycle.decision_controller.event_log.records
        )
        == 4
    )
    _assert_exact_replay(session)
    return session


def _assert_exact_replay(session: LocalGameSession) -> None:
    checkpoint = session.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    artifact = ReplayArtifact.from_payload(
        cast(ReplayArtifactPayload, checkpoint["replay_artifact"])
    )
    replay = ReplayRunner(artifact).run()
    assert replay.reproduced_exactly, replay.to_payload()
    assert replay.final_event_log_hash == checkpoint["event_log_hash"]


def _assert_idol_boundaries(session: LocalGameSession, config: GameConfig, mode: str) -> None:
    from warhammer40k_core.core.attributes import Characteristic
    from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
    from warhammer40k_core.engine.battlefield_state import ModelPlacement
    from warhammer40k_core.engine.effects import EffectExpirationBoundary
    from warhammer40k_core.engine.phase import BattlePhase
    from warhammer40k_core.engine.runtime_modifiers import (
        AdvanceRollModifierContext,
        ChargeRollModifierContext,
        HitRollModifierContext,
        MovementBudgetModifierContext,
        SaveOptionModifierContext,
        WoundRollModifierContext,
    )
    from warhammer40k_core.engine.saves import SaveKind, SaveOption

    state = session.lifecycle.state
    assert state is not None
    assert config.army_catalog is not None
    friendly, enemy = state.army_definitions
    assert rule.available_idols(state, friendly.player_id, 1) == ()
    assert rule.available_idols(state, friendly.player_id, 2) == tuple(
        item for item in cult.OPTIONS if item[0] != mode
    )
    assert rule.available_idols(state, enemy.player_id, 2) == cult.OPTIONS
    emitter = next(u for u in friendly.units if u.datasheet_id == "000002621")
    cultists = next(u for u in friendly.units if u.datasheet_id == "000004076")
    unit_id = cultists.unit_instance_id
    model = cultists.own_models[0]
    enemy_id = next(u.unit_instance_id for u in enemy.units if u.datasheet_id == "000004076")
    assert not rule.active(state, enemy_id, mode)
    profile = next(
        p
        for w in config.army_catalog.wargear
        if w.wargear_id in model.wargear_ids
        for p in w.weapon_profiles
    )
    bindings = rule.runtime_contribution()
    hit = HitRollModifierContext(
        state, unit_id, model.model_instance_id, enemy_id, profile, BattlePhase.FIGHT
    )
    wound = WoundRollModifierContext(
        state, BattlePhase.FIGHT, unit_id, model.model_instance_id, enemy_id, profile, 4, 4
    )
    assert bindings.hit_roll_modifier_bindings[0].handler(hit) == int(mode == cult.RAGE)
    assert bindings.wound_roll_modifier_bindings[0].handler(wound) == int(mode == cult.RAGE)
    move = MovementBudgetModifierContext(
        state, unit_id, model.model_instance_id, model.characteristic(Characteristic.MOVEMENT)
    )
    expected = (1,) if mode == cult.WRATH else ()
    assert (
        tuple(m.operand for m in bindings.movement_budget_modifier_bindings[0].handler(move))
        == expected
    )
    advance = bindings.advance_roll_modifier_bindings[0].handler(
        AdvanceRollModifierContext(state, unit_id, ())
    )
    assert tuple(m.operand for m in advance) == expected
    charge = bindings.charge_roll_modifier_bindings[0].handler(
        ChargeRollModifierContext(state, unit_id, ())
    )
    assert tuple(m.operand for m in charge) == expected
    save = bindings.save_option_modifier_bindings[0].handler
    armour = SaveOption(SaveKind.ARMOUR, 6, 6, 0)
    options = save(SaveOptionModifierContext(state, unit_id, (armour,)))
    assert tuple(o.target_number for o in options if o.save_kind is SaveKind.INVULNERABLE) == (
        (4,) if mode == cult.BLOOD else ()
    )
    better = SaveOption(SaveKind.INVULNERABLE, 3, 3, 0)
    retained_armour, retained_save = save(
        SaveOptionModifierContext(state, unit_id, (armour, better))
    )
    assert retained_armour == armour
    assert retained_save.save_kind is SaveKind.INVULNERABLE
    assert retained_save.target_number == better.target_number
    assert retained_save.characteristic_target_number == better.characteristic_target_number
    assert (retained_save.characteristic_trace is not None) == (mode == cult.BLOOD)
    battlefield = state.battlefield_state
    assert battlefield is not None
    placement = battlefield.unit_placement_by_id(unit_id)
    diameter = emitter.own_models[0].base_size.diameter_mm
    assert diameter is not None
    for delta in (-0.001, 0.001):
        moved: list[ModelPlacement] = []
        for i, position in enumerate(placement.model_placements):
            other = next(
                m for m in cultists.own_models if m.model_instance_id == position.model_instance_id
            )
            size = other.base_size.diameter_mm
            assert size is not None
            x = 10.9 + (diameter + size) / 50.8 + 6 + delta + i * 1.7
            moved.append(replace(position, pose=Pose.at(x, 56.5)))
        state.replace_battlefield_state(
            battlefield.with_unit_placement(replace(placement, model_placements=tuple(moved)))
        )
        assert rule.active(state, unit_id, mode) is (delta < 0)
    state.replace_battlefield_state(battlefield)
    (effect,) = (e for e in state.persisting_effects if e.source_rule_id == rule.HOOK)
    for actor in (enemy.player_id, friendly.player_id):
        expired = state.expire_persisting_effects_at_boundary(
            EffectExpirationBoundary.phase_start(
                battle_round=2, phase=BattlePhaseKind.COMMAND, player_id=actor
            )
        )
        assert (effect in expired) == (actor == friendly.player_id)
        assert rule.active(state, unit_id, mode) == (actor == enemy.player_id)
