"""Shared native relentless rage detachment scenarios."""

import json
from dataclasses import replace
from typing import cast

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.weapon_profiles import WeaponProfile, WeaponProfilePayload
from warhammer40k_core.engine.attack_completion_authority import ATTACK_COMPLETION_STATE_EVENT
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldTransitionBatch,
    ModelPlacement,
    ModelPlacementRecord,
    UnitPlacement,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.weapon_selection_context import (
    WeaponSelectionContext,
    WeaponSelectionContextPayload,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09,
)


def exercise_relentless_rage_resolves_native_fight_on_the_opponents_turn(
    development_session: LocalGameSession,
) -> None:
    _assert_native_fight(development_session, attack_bonus=1)


def exercise_native_relentless_rage_uses_the_selected_detachment_rule(
    development_session: LocalGameSession,
    september_rule: bool,
) -> None:
    config = development_session.lifecycle.config
    catalog = config.army_catalog
    source = world_eaters_faction_pack_2026_09
    if september_rule:
        # Remove the broad marker while retaining the actual datasheet rules and profiles.
        catalog = replace(
            catalog,
            datasheets=tuple(
                replace(
                    sheet,
                    source_ids=tuple(
                        identifier
                        for identifier in sheet.source_ids
                        if identifier != source.SOURCE_PACKAGE_ID
                    ),
                )
                for sheet in catalog.datasheets
            ),
        )
    else:
        # The predecessor catalog used the detachment construction provenance here.
        catalog = replace(
            catalog,
            detachments=tuple(
                replace(detachment, rule_source_ids=detachment.source_ids)
                if detachment.detachment_id == source.BERZERKER_WARBAND_ID
                else detachment
                for detachment in catalog.detachments
            ),
        )
    session = LocalGameSession()
    session.start(replace(config, army_catalog=catalog))
    pending_request(session)
    _assert_native_fight(session, attack_bonus=int(september_rule))


def exercise_native_wrath_of_khorne_excludes_invocatus_formation(
    development_session: LocalGameSession,
) -> None:
    _assert_native_fight(development_session, attack_bonus=1, check_wrath_exclusion=True)


def _assert_native_fight(
    opening: LocalGameSession, *, attack_bonus: int, check_wrath_exclusion: bool = False
) -> None:
    lifecycle = opening.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    source_id = world_eaters_faction_pack_2026_09.RELENTLESS_RAGE_SOURCE_ID
    (warband,) = (
        row
        for row in lifecycle.config.army_catalog.detachments
        if row.detachment_id == world_eaters_faction_pack_2026_09.BERZERKER_WARBAND_ID
    )
    assert (source_id in warband.rule_source_ids) is bool(attack_bonus)
    assert state.battlefield_state is not None
    board = state.battlefield_state
    assert state.mission_setup is not None
    mission = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        battlefield_width_inches=120.0,
        terrain_areas=(),
        terrain_features=(),
        objective_terrain_areas=(),
        deployment_map_id="constructed:relentless-rage-deployment",
        terrain_layout_id="constructed:relentless-rage-terrain",
    )
    state.mission_setup = mission
    board = replace(board, battlefield_width_inches=120.0, terrain_features=())
    formation = "attached-unit:berzerkers-a:khorne-berzerkers-2"
    target = "berzerkers-b:chaos-rhino"
    fixed_positions = {
        "berzerkers-a:slaughterbound": (30.0, 49.0),
        "berzerkers-a:exalted-eightbound-1": (32.0, 49.0),
        "berzerkers-a:lord-invocatus": (52.0, 30.0),
        "berzerkers-a:khorne-berzerkers-2": (53.25, 32.0),
        "berzerkers-b:slaughterbound": (97.0, 49.0),
        "berzerkers-b:exalted-eightbound-1": (99.0, 49.0),
        target: (56.35, 30.0),
    }
    embarked = set(state.embarked_model_ids())
    assert len(embarked) == 22
    for army in state.army_definitions:
        offset = 6.0 if army.player_id == "player-a" else 80.0
        for index, unit in enumerate(army.units):
            if set(unit.own_model_ids()) <= embarked:
                continue
            x, y = fixed_positions.get(
                unit.unit_instance_id, (offset + 9 * (index % 4), 6.0 + 14 * (index // 4))
            )
            board = board.with_added_unit_placement(
                UnitPlacement(
                    army.army_id,
                    army.player_id,
                    unit.unit_instance_id,
                    tuple(
                        ModelPlacement(
                            army.army_id,
                            army.player_id,
                            unit.unit_instance_id,
                            model.model_instance_id,
                            Pose.at(x - 1.6 * (i // 2), y + 1.6 * (i % 2)),
                        )
                        for i, model in enumerate(unit.own_models)
                    ),
                )
            )
    state.replace_battlefield_state(board)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    decisions = DecisionController()
    placed = tuple(
        ModelPlacementRecord(
            model_instance_id=model.model_instance_id,
            placement_kind=BattlefieldPlacementKind.DEPLOYMENT,
            pose=model.pose,
            source_phase="setup",
            source_step="deploy_armies",
        )
        for army in board.placed_armies
        for unit in army.unit_placements
        for model in unit.model_placements
    )
    transition = BattlefieldTransitionBatch(
        placements=tuple(sorted(placed, key=lambda record: record.model_instance_id))
    )
    decisions.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": board.battlefield_id,
            "placement_kind": BattlefieldPlacementKind.DEPLOYMENT.value,
            "placed_model_count": len(transition.placements),
            "transition_batch": cast(JsonValue, transition.to_payload()),
        },
    )
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    initial = lifecycle.to_payload()
    config = initial["config"]
    assert config is not None
    config["mission_setup"] = mission.to_payload()
    initial["decisions"] = decisions.to_payload()
    session = LocalGameSession(GameLifecycle.from_payload(initial))
    fight_state = session.lifecycle.state
    assert fight_state is not None
    wrath_source = world_eaters_faction_pack_2026_09
    if check_wrath_exclusion:
        fight_army = fight_state.army_definition_for_player("player-a")
        assert fight_army is not None
        assert wrath_source.VESSELS_OF_WRATH_ID in fight_army.detachment_selection.detachment_ids
        invocatus = rules_unit_view_by_id(state=fight_state, unit_instance_id=formation)
        assert invocatus.is_attached_rules_unit
        assert set(invocatus.component_unit_instance_ids) == {
            "berzerkers-a:lord-invocatus",
            "berzerkers-a:khorne-berzerkers-2",
        }
        assert {"CHARACTER", "EPIC HERO"} <= set(invocatus.keywords)

    base_profiles = {
        profile.profile_id: profile
        for gear in session.lifecycle.config.army_catalog.wargear
        for profile in gear.weapon_profiles
    }
    offered_profiles: dict[str, int] = {}
    for _ in range(48):
        request = pending_request(session)
        phase = fight_state.fight_phase_state
        activation = phase.active_activation if phase is not None else None
        invocatus_selected = activation is not None and activation.unit_instance_id == formation
        if check_wrath_exclusion and invocatus_selected:
            assert all(
                wrath_source.WRATH_OF_KHORNE_RULE_ID not in option.option_id
                for option in request.options
            )
        if request.decision_type == "submit_melee_declaration" and request.actor_id == "player-a":
            declaration = MeleeDeclarationProposalRequest.from_decision_request(request)
            assert declaration.unit_instance_id == formation
            if check_wrath_exclusion:
                assert invocatus_selected
                assert declaration.available_weapons
                return
            for item in declaration.available_weapons:
                row = cast(dict[str, JsonValue], item)
                if target not in cast(list[str], row["engaged_target_unit_instance_ids"]):
                    continue
                selection = WeaponSelectionContext.from_payload(
                    cast(WeaponSelectionContextPayload, row["weapon_ability_selection_context"])
                )
                (profile,) = (
                    profile
                    for target_id, profile in selection.target_profiles
                    if target_id == target
                )
                base = base_profiles[profile.profile_id]
                assert base.attack_profile.fixed_attacks is not None
                attacks = base.attack_profile.fixed_attacks + attack_bonus
                assert profile.attack_profile.fixed_attacks == attacks
                assert row["fixed_attacks"] == attacks
                assert profile.strength == base.strength
                assert [modifier.source_id for modifier in profile.attack_profile.modifiers] == (
                    [source_id] if attack_bonus else []
                )
                offered_profiles[profile.profile_id] = attacks
        submit_fixture_request(session, request)
        if any(
            event.event_type == ATTACK_COMPLETION_STATE_EVENT
            and isinstance(event.payload, dict)
            and event.payload["attacking_unit_instance_id"] == formation
            for event in session.lifecycle.decision_controller.event_log.records
        ):
            break
    else:
        pytest.fail("The Invocatus formation did not complete its native Fight attack.")
    assert len(offered_profiles) >= 3
    (commit,) = (
        event.payload
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == ATTACK_COMPLETION_STATE_EVENT
        and isinstance(event.payload, dict)
        and event.payload["attacking_unit_instance_id"] == formation
    )
    pools = cast(list[dict[str, JsonValue]], commit["attack_pools"])
    assert pools
    (horn,) = (pool for pool in pools if pool["wargear_id"] == "000002623:bladed-horn")
    assert horn["attacks"] == 4 + attack_bonus
    for pool in pools:
        profile = WeaponProfile.from_payload(cast(WeaponProfilePayload, pool["weapon_profile"]))
        attacks = offered_profiles[profile.profile_id]
        assert profile.attack_profile.fixed_attacks == attacks
        assert pool["attacks"] == attacks
        assert pool["target_unit_instance_id"] == target
    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    artifact = ReplayArtifact.capture(
        artifact_id="relentless-rage-native-fight",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly
