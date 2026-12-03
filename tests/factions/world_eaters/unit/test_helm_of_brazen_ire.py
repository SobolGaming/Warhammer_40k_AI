"""Native allocation regressions for the stock Berzerker Warband Helm."""

import json
from dataclasses import replace
from typing import cast

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.psychic_modifier_helpers import pending_request
from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture
from tests.support.section04_fixtures import (
    declare_shooting,
    finish_attacks,
    shooting_request,
    weapon_rows,
)
from tools.generate_berzerkers_development_catalog import ROSTER_PATH

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
)
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldTransitionBatch,
    ModelPlacement,
    ModelPlacementRecord,
    UnitPlacement,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_berzerker_warband_enhancements_v995 as source,
)

LEADER = "slaughterbound"
LEADER_PROFILE = "000004103:slaughterbound"
BODYGUARD = "exalted-eightbound-1"
FORGEFIEND = "forgefiend-1"


def test_stock_helm_cost_and_eligibility(development_session: LocalGameSession) -> None:
    catalog = development_session.lifecycle.config.army_catalog
    helm = source.helm_of_brazen_ire_definition()
    (catalog_helm,) = (
        row for row in catalog.enhancements if row.enhancement_id == helm.enhancement_id
    )
    assert catalog_helm == helm
    assert (helm.name, helm.points) == ("Helm of Brazen Ire", 30)
    assert helm.target_required_faction_keywords == (source.WORLD_EATERS_FACTION_KEYWORD,)
    (detachment,) = (
        row for row in catalog.detachments if helm.enhancement_id in row.enhancement_ids
    )
    assert detachment.detachment_id == source.BERZERKER_WARBAND_ID


@pytest.mark.parametrize(
    ("equipped", "attached", "expected_damage"),
    [(True, False, 1), (True, True, 2), (False, False, 2)],
    ids=("helm-bearer", "helm-bodyguard", "no-helm"),
)
def test_native_allocated_damage_and_replay(
    development_session: LocalGameSession, equipped: bool, attached: bool, expected_damage: int
) -> None:
    initial = _shooting_checkpoint(development_session, equipped=equipped, attached=attached)
    session = LocalGameSession(GameLifecycle.from_payload(initial))
    pending_request(session)
    request = shooting_request(session, f"helm-a:{FORGEFIEND}")
    weapons = [row for row in weapon_rows(request) if "hades-autocannon" in str(row["wargear_id"])]
    assert len(weapons) == 2
    if not attached:
        weapons = weapons[:1]
    target = f"attached-unit:helm-b:{BODYGUARD}" if attached else f"helm-b:{LEADER}"
    declare_shooting(session, request, weapons, [target] * len(weapons))
    finish_attacks(session)

    damage_rows: list[dict[str, JsonValue]] = []
    for event in session.lifecycle.decision_controller.event_log.records:
        if event.event_type != "attack_sequence_step" or not isinstance(event.payload, dict):
            continue
        if event.payload["step"] != "damage":
            continue
        step = cast(dict[str, JsonValue], event.payload["payload"])
        damage = step["damage_application"]
        if isinstance(damage, dict):
            damage_rows.append(damage)
    assert damage_rows
    allocated_prefix = f"helm-b:{BODYGUARD if attached else LEADER}:"
    for row in damage_rows:
        assert row["target_unit_instance_id"] == target
        assert str(row["model_instance_id"]).startswith(allocated_prefix)
        assert row["requested_damage"] == expected_damage

    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    artifact = ReplayArtifact.capture(
        artifact_id=f"helm-attack:{equipped}:{attached}",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def _shooting_checkpoint(
    development_session: LocalGameSession, *, equipped: bool, attached: bool
) -> GameLifecyclePayload:
    config = development_session.lifecycle.config
    original = load_player_army_list(ROSTER_PATH)
    helm = source.helm_of_brazen_ire_definition()
    (helm_price,) = (
        row
        for detachment in mfm_2026_10.faction_record(original.faction_id).detachments
        if detachment.detachment_id == source.BERZERKER_WARBAND_ID
        for row in detachment.enhancements
        if row.enhancement_id == "helm-of-brazen-ire"
    )
    warlord = WarlordSelection(LEADER_PROFILE, 1, LEADER, "helm-test:warlord")
    requests: list[ArmyMusterRequest] = []
    for suffix, selected_ids in (
        ("a", {LEADER, FORGEFIEND}),
        ("b", {LEADER, BODYGUARD} if attached else {LEADER}),
    ):
        enhancement_ids: tuple[str, ...] = ()
        assignments: tuple[EnhancementAssignment, ...] = ()
        units = tuple(
            row for row in original.units if row.selection.unit_selection_id in selected_ids
        )
        if equipped and suffix == "b":
            assert helm.points is not None
            enhancement_ids = (helm.enhancement_id,)
            units = (
                replace(units[0], declared_points=units[0].declared_points + helm.points),
                *units[1:],
            )
            assignments = (
                EnhancementAssignment(
                    enhancement_id=helm.enhancement_id,
                    target_unit_selection_id=LEADER,
                    model_profile_id=LEADER_PROFILE,
                    model_index=1,
                    source_id=helm_price.source_id,
                ),
            )
        roster = replace(
            original,
            units=units,
            declared_total_points=sum(row.declared_points for row in units),
            detachment_selection=replace(
                original.detachment_selection,
                detachment_ids=(source.BERZERKER_WARBAND_ID,),
                enhancement_ids=enhancement_ids,
            ),
            warlord_selection=warlord,
            enhancement_assignments=assignments,
            dedicated_transport_manifests=(),
            attachment_declarations=tuple(
                row
                for row in original.attachment_declarations
                if row.bodyguard_unit_selection_id in selected_ids
            ),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=config.army_catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=f"helm-{suffix}",
                player_id=f"player-{suffix}",
            )
        )

    assert config.mission_setup is not None
    mission = replace(
        config.mission_setup,
        battlefield_layout_id=None,
        battlefield_width_inches=120.0,
        terrain_areas=(),
        terrain_features=(),
        objective_terrain_areas=(),
        deployment_map_id="constructed:helm-deployment",
        terrain_layout_id="constructed:helm-terrain",
    )
    session = LocalGameSession()
    session.start(
        replace(
            config,
            game_id="helm-native-shooting",
            private_rng_seed="a1" * 32,
            mission_setup=mission,
            army_muster_requests=tuple(requests),
        )
    )
    pending_request(session)
    lifecycle = session.lifecycle
    state = lifecycle.state
    assert state is not None
    board = state.battlefield_state
    assert board is not None
    positions = {
        f"helm-a:{FORGEFIEND}": (25.0, 30.0),
        f"helm-a:{LEADER}": (15.0, 10.0),
        f"helm-b:{LEADER}": (36.5, 29.5),
        f"helm-b:{BODYGUARD}": (35.0, 31.1),
    }
    placements: list[ModelPlacementRecord] = []
    for army in state.army_definitions:
        for unit in army.units:
            x, y = positions[unit.unit_instance_id]
            models = tuple(
                ModelPlacement(
                    army.army_id,
                    army.player_id,
                    unit.unit_instance_id,
                    model.model_instance_id,
                    Pose.at(x, y + 1.75 * index),
                )
                for index, model in enumerate(unit.own_models)
            )
            board = board.with_added_unit_placement(
                UnitPlacement(army.army_id, army.player_id, unit.unit_instance_id, models)
            )
            placements.extend(
                ModelPlacementRecord(
                    model_instance_id=model.model_instance_id,
                    placement_kind=BattlefieldPlacementKind.DEPLOYMENT,
                    pose=model.pose,
                    source_phase="setup",
                    source_step="deploy_armies",
                )
                for model in models
            )
    state.replace_battlefield_state(board)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-a"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    decisions = DecisionController()
    transition = BattlefieldTransitionBatch(
        placements=tuple(sorted(placements, key=lambda model: model.model_instance_id))
    )
    decisions.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": board.battlefield_id,
            "placed_model_count": len(placements),
            "transition_batch": cast(JsonValue, transition.to_payload()),
        },
    )
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    initial = lifecycle.to_payload()
    initial["decisions"] = decisions.to_payload()
    return initial
