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


def config_for_cult(
    *, bodyguard: str | None = None, redeploy: bool = False, titanic: bool = False
) -> GameConfig:
    catalog, geometries = prices.roster_catalog("vehicle-zerkers" if titanic else "berzerkers")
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
    if titanic:
        assert bodyguard is None
        assert not redeploy
        vehicles = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))
        subset = tuple(
            u
            for u in vehicles.units
            if u.selection.unit_selection_id
            in ("angron", "khorne-lord-of-skulls", "jakhals", "goremongers")
        )
        roster = replace(
            roster,
            units=subset,
            declared_total_points=sum(u.declared_points for u in subset),
            warlord_selection=vehicles.warlord_selection,
            provenance=replace(vehicles.provenance, source_format="reviewed-december-test-subset"),
        )
    if redeploy:
        assert bodyguard is None
        duplicates = tuple(
            replace(
                u,
                selection=replace(
                    u.selection, unit_selection_id=u.selection.unit_selection_id + "-2"
                ),
            )
            for u in roster.units
            if u.selection.unit_selection_id in ("jakhals", "goremongers")
        )
        roster = replace(
            roster,
            units=(*roster.units, *duplicates),
            declared_total_points=roster.declared_total_points
            + sum(u.declared_points for u in duplicates),
        )
    if bodyguard is not None or redeploy:
        enhancement = cult.SLAUGHTER if redeploy else cult.BUTCHER
        (leader,) = (u for u in base.units if u.selection.unit_selection_id == "slaughterbound")
        (profile,) = leader.selection.model_profile_selections
        (points,) = (
            item
            for f in prices.source_package().factions
            if f.faction_id == cult.FACTION
            for d in f.detachments
            if d.detachment_id == cult.DETACHMENT
            for item in d.enhancements
            if item.enhancement_id == enhancement
        )
        total = leader.declared_points + points.points
        roster = replace(
            roster,
            units=(*roster.units, replace(leader, declared_points=total)),
            declared_total_points=roster.declared_total_points + total,
            detachment_selection=replace(
                roster.detachment_selection, enhancement_ids=(enhancement,)
            ),
            enhancement_assignments=(
                EnhancementAssignment(
                    profile.model_profile_id,
                    1,
                    enhancement,
                    leader.selection.unit_selection_id,
                    points.source_id,
                ),
            ),
            attachment_declarations=()
            if bodyguard is None
            else (AttachmentDeclaration(leader.selection.unit_selection_id, bodyguard),),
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
    if ":slaughterbound:" in model:
        x, y = 4.42, 58.35
    elif ":angron:" in model:
        x, y = 10.9, 56.5
    else:
        columns, x0 = (5, 1.3) if ":jakhals" in model else (4, 14.5)
        if ":goremongers-2:" in model:
            x0 = 36.0
        y0 = 50 if ":jakhals-2:" in model else 55
        x, y = x0 + 1.56 * (index % columns), y0 + 1.56 * (index // columns)
    return Pose.at(x, y) if player == "player-a" else Pose.at(44 - x, 60 - y)


def cult_deployment_pose(index: int, player: str, model: str, *, forward: bool) -> Pose:
    if forward and ":goremongers:" in model:
        direction = 1 if player == "player-a" else -1
        return Pose.at(1.2 + 1.56 * (index % 2), 30 + direction * (5.5 + 1.56 * (index // 2)))
    return _pose(index, player, model)


def cult_titanic_pose(index: int, player: str, model: str) -> Pose:
    # The provisional 7.5 by 5 inch footprint extends 3.75 inches to the right.
    edge = 4.4 + 3.75
    if ":khorne-lord-of-skulls:" in model:
        x, y = 4.4, 55.5
    elif ":angron:" in model:
        x, y = 36.0, 56.5
    elif ":jakhals:" in model:
        radius = (20 if ":dishonoured:" in model else 14.25) / 25.4
        x = edge + 9 - 0.001 + radius + 1.65 * (index // 2)
        y = 54 + 1.6 * (index % 2)
    else:
        assert ":goremongers:" in model
        x = edge + 9 + 0.001 + 16 / 25.4 + 1.6 * (index // 2)
        y = 57.2 + 1.6 * (index % 2)
    return Pose.at(x, y) if player == "player-a" else Pose.at(44 - x, 60 - y)


def play_cult(
    *,
    stop_after_first_choice: bool,
    opening: str = cult.RAGE,
    attached_jakhals: bool = False,
    forward: bool = False,
    titanic: bool = False,
) -> LocalGameSession:
    from warhammer40k_core.engine.decision_request import DecisionError

    config = config_for_cult(bodyguard="jakhals" if attached_jakhals else None, titanic=titanic)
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
                    pose_factory=cult_titanic_pose
                    if titanic
                    else lambda i, p, m: cult_deployment_pose(i, p, m, forward=forward),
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
                    unit.datasheet_id == "000002628"
                    or (unit.datasheet_id == "000004076" and not (forward or titanic))
                    or (attached_jakhals and unit.datasheet_id == "000004103")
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
    assert_exact_replay(session)
    return session


def assert_exact_replay(session: LocalGameSession) -> None:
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
