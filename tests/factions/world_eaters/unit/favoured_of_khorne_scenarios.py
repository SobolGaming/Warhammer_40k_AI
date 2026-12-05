"""Shared native favoured of khorne detachment scenarios."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.psychic_modifier_helpers import pending_request
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import EnhancementAssignment, WarlordSelection
from warhammer40k_core.engine.battle_round_hooks import BattleRoundStartRequestContext
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
    blessings_reroll,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.reserves import ReserveKind, ReserveStatus, ReserveUnitPointValue
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.interfaces.cli import render_pending_decision_for_cli, submit_cli_choice
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_favoured_of_khorne_v995 as source,
)

_BEARER = "slaughterbound"


_BEARER_PROFILE = "000004103:slaughterbound"


_BODYGUARD = "exalted-eightbound-1"


_DECLARE_BEARER_RESERVE = f"declare_strategic_reserves:favoured-a:{_BEARER}"


_LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-1"


NO_BLESSING = "world_eaters:blessings:none"


def build_development_catalog() -> CanonicalCatalogPackage:
    original = load_player_army_list(ROSTER_PATH)
    assert original.declared_total_points == 1985
    package = build_catalog_package(original, retained_source_rows(original))
    (definition,) = (
        row
        for row in package.army_catalog.enhancements
        if row.enhancement_id == source.ENHANCEMENT_ID
    )
    assert definition == source.favoured_of_khorne_definition()
    assert definition.points == 20
    assert {
        row.detachment_id
        for row in package.army_catalog.detachments
        if source.ENHANCEMENT_ID in row.enhancement_ids
    } == {source.BERZERKER_WARBAND_ID}
    return package


def favoured_session(
    package: CanonicalCatalogPackage,
    *,
    off_board: bool = False,
    include_angron: bool = False,
    include_favoured: bool = True,
) -> LocalGameSession:
    original = load_player_army_list(ROSTER_PATH)
    units = tuple(
        row
        for row in original.units
        if row.selection.unit_selection_id in {_BEARER, _BODYGUARD, "forgefiend-1", "forgefiend-2"}
    )
    (price_row,) = (
        enhancement
        for detachment in mfm_2026_10.faction_record(original.faction_id).detachments
        if detachment.detachment_id == source.BERZERKER_WARBAND_ID
        for enhancement in detachment.enhancements
        if enhancement.enhancement_id == "favoured-of-khorne"
    )
    assert price_row.points == 20
    bare = replace(
        original,
        army_list_id="favoured-control-roster",
        name="Favoured control roster",
        detachment_selection=replace(
            original.detachment_selection, detachment_ids=(source.BERZERKER_WARBAND_ID,)
        ),
        attachment_declarations=tuple(
            row
            for row in original.attachment_declarations
            if row.source_unit_selection_id == _BEARER
        ),
        dedicated_transport_manifests=(),
        units=units,
        declared_total_points=sum(row.declared_points for row in units),
        warlord_selection=WarlordSelection(
            unit_selection_id=_BEARER,
            model_profile_id=_BEARER_PROFILE,
            model_index=1,
            source_id="favoured-control:warlord",
        ),
    )
    enhanced = replace(
        bare,
        army_list_id="favoured-bearer-roster",
        name="Favoured bearer roster",
        attachment_declarations=() if off_board else bare.attachment_declarations,
        detachment_selection=replace(
            bare.detachment_selection, enhancement_ids=(source.ENHANCEMENT_ID,)
        ),
        enhancement_assignments=(
            EnhancementAssignment(
                enhancement_id=source.ENHANCEMENT_ID,
                target_unit_selection_id=_BEARER,
                model_profile_id=_BEARER_PROFILE,
                model_index=1,
                source_id=price_row.source_id,
            ),
        ),
        units=tuple(
            replace(row, declared_points=row.declared_points + price_row.points)
            if row.selection.unit_selection_id == _BEARER
            else row
            for row in units
        ),
        declared_total_points=bare.declared_total_points + price_row.points,
    )
    player_a = enhanced if include_favoured else bare
    if include_angron:
        (angron,) = (row for row in original.units if row.selection.unit_selection_id == "angron")
        player_a = replace(
            player_a,
            units=(*player_a.units, angron),
            declared_total_points=player_a.declared_total_points + angron.declared_points,
            warlord_selection=original.warlord_selection,
        )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=package.army_catalog,
            army_list=roster,
            points_source_package=mfm_2026_10.source_package(),
            army_id=f"favoured-{suffix}",
            player_id=f"player-{suffix}",
        )
        for suffix, roster in (("a", player_a), ("b", bare))
    )
    (bearer_points,) = (row for row in requests[0].unit_points if row.unit_selection_id == _BEARER)
    bearer_enhancements = tuple(
        row
        for row in requests[0].enhancement_point_values
        if row.target_unit_selection_id == _BEARER
    )
    session = LocalGameSession()
    session.start(
        GameConfig(
            game_id="favoured-of-khorne-native",
            private_rng_seed="f2" * 32,
            ruleset_descriptor=(
                RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                    descriptor_version="favoured-of-khorne-native"
                )
            ),
            army_catalog=package.army_catalog,
            army_muster_requests=requests,
            reserve_unit_points=(
                ReserveUnitPointValue(
                    unit_instance_id=f"favoured-a:{_BEARER}",
                    points=bearer_points.points + sum(row.points for row in bearer_enhancements),
                    source_id=";".join(
                        (bearer_points.source_id, *(row.source_id for row in bearer_enhancements))
                    ),
                ),
            ),
            player_ids=("player-a", "player-b"),
            turn_order=("player-a", "player-b"),
            fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
            model_geometries=package.model_geometries,
            mission_setup=MissionSetup.from_mission_pack(
                mission_pack=warhammer_event_companion_2026_07_mission_pack(),
                mission_pool_entry_id=f"mission-{_LAYOUT}",
                terrain_layout_id=_LAYOUT,
                attacker_player_id="player-a",
                attacker_force_disposition_id=bare.force_disposition_id,
                defender_player_id="player-b",
                defender_force_disposition_id=bare.force_disposition_id,
            ),
        )
    )
    return session


def _pose(_index: int, player_id: str, model_id: str) -> Pose:
    if ":angron:" in model_id:
        x, y = 4.0, 56.0
    elif ":forgefiend-1:" in model_id:
        x, y = 4.0, 41.0
    elif ":forgefiend-2:" in model_id:
        x, y = 4.0, 49.0
    elif f":{_BEARER}:" in model_id:
        x, y = 18.5, 52.1
    else:
        ordinal = int(model_id.rsplit(":", 1)[1]) - 1
        if ":exalted-eightbound-champion:" in model_id:
            ordinal = 2
        x, y = 13.7 + ordinal * 2.4, 54.5
    if player_id == "player-b":
        x, y = 44.0 - x, 60.0 - y
    return Pose.at(x, y)


def submit_blessings_choice(
    session: LocalGameSession, request: DecisionRequest, option_id: str
) -> LifecycleStatus:
    assert request.actor_id is not None
    prompt = render_pending_decision_for_cli(session=session, viewer_player_id=request.actor_id)
    return submit_cli_choice(
        session=session,
        prompt=prompt,
        choice=option_id,
        result_id=f"{request.request_id}:{option_id}",
    )


def reach_player_a_blessings(session: LocalGameSession, *, off_board: bool) -> DecisionRequest:
    reserved = False
    for _ in range(40):
        request = pending_request(session)
        assert request.actor_id is not None
        if request.decision_type == "select_faction_rule_battle_round_option":
            if request.actor_id == "player-a":
                assert reserved is off_board
                return request
            assert NO_BLESSING in {option.option_id for option in request.options}
            status = submit_blessings_choice(session, request, NO_BLESSING)
        elif request.decision_type == "submit_deployment_placement":
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=request, pose_factory=_pose
                ),
                result_id=f"{request.request_id}:place",
            )
        elif request.decision_type == "select_reserve_declaration":
            options = {option.option_id for option in request.options}
            if off_board and request.actor_id == "player-a" and not reserved:
                assert _DECLARE_BEARER_RESERVE in options
                status = submit_blessings_choice(session, request, _DECLARE_BEARER_RESERVE)
                reserved = True
            else:
                status = submit_blessings_choice(session, request, "complete_reserve_declarations")
        else:
            status = submit_blessings_choice(session, request, request.options[0].option_id)
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, (
            request.decision_type,
            status,
        )
    pytest.fail("Did not reach the native player-A round-start Blessings request.")


def exercise_favoured_native_blessings_roll(
    development_catalog: CanonicalCatalogPackage, off_board: bool, *, decline: bool = False
) -> None:
    session = favoured_session(development_catalog, off_board=off_board)
    request = reach_player_a_blessings(session, off_board=off_board)
    state = session.lifecycle.state
    assert state is not None
    assert state.battle_round == 1
    assert state.battlefield_state is not None
    army = state.army_definition_for_player("player-a")
    assert army is not None
    (bearer,) = army.unit_by_id(f"favoured-a:{_BEARER}").own_models
    assert (state.battlefield_state.model_placement_or_none(bearer.model_instance_id) is None) is (
        off_board
    )
    decisions = session.lifecycle.decision_controller
    assert isinstance(request.payload, dict)
    if off_board:
        reserve = state.reserve_state_for_unit(f"favoured-a:{_BEARER}")
        assert reserve is not None
        assert reserve.reserve_kind is ReserveKind.STRATEGIC_RESERVES
        assert reserve.status is ReserveStatus.IN_RESERVES
        assert request.payload["effect_kind"] == army_rule.BLESSINGS_OF_KHORNE_EFFECT_KIND
        assert not any(
            event.event_type == "dice_reroll_resolved" for event in decisions.event_log.records
        )
    else:
        assert request.payload["submission_kind"] == blessings_reroll.SUBMISSION_KIND
        assert request.payload["source_rule_id"] == source.SOURCE_ID
        assert request.payload["maximum_reroll_dice"] == 2
        roll_id = request.payload["roll_id"]
        assert isinstance(roll_id, str)
        original = latest_roll_state(decisions=decisions, roll_id=roll_id)
        count = session.decision_record_count()
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:invalid-die",
                option_id="add-die-8",
            )
        assert pending_request(session) == request
        assert session.decision_record_count() == count
        selected_indices = () if decline else (1, 5)
        for index in selected_indices:
            assert isinstance(request.payload, dict)
            assert request.payload["roll_id"] == roll_id
            assert request.payload["current_values"] == list(original.current_values)
            status = submit_blessings_choice(session, request, f"add-die-{index}")
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
            request = pending_request(session)
            assert f"add-die-{index}" not in {option.option_id for option in request.options}
        option_ids = tuple(option.option_id for option in request.options)
        if decline:
            assert "finish" in option_ids
        else:
            assert option_ids == ("finish",)
        assert latest_roll_state(decisions=decisions, roll_id=roll_id) == original
        status = submit_blessings_choice(session, request, "finish")
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = pending_request(session)
        updated = latest_roll_state(decisions=decisions, roll_id=roll_id)
        assert updated.rerolled_indices() == selected_indices
        assert len(updated.rerolls) == int(not decline)
        if decline:
            assert updated == original
        assert tuple(updated.current_values[i] for i in (0, 2, 3, 4, 6, 7)) == tuple(
            original.current_values[i] for i in (0, 2, 3, 4, 6, 7)
        )
        assert isinstance(request.payload, dict)
        assert request.payload["roll_state"] == updated.to_payload()
        assert request.payload["dice_values"] == list(updated.current_values)

        # This local witness supplies a second real dice pool to the shared selector.
        # It does not add a gameplay producer or activate another Blessing.
        fork = session.fork()
        fork_state = fork.lifecycle.state
        assert fork_state is not None
        fork_decisions = fork.lifecycle.decision_controller
        another = DiceRollManager(
            fork_state.private_rng_seed, event_log=fork_decisions.event_log
        ).roll(original.original_result.spec)
        assert another.original_result.roll_id != roll_id
        separate = blessings_reroll.request(
            BattleRoundStartRequestContext(state=fork_state, decisions=fork_decisions),
            roll_state=another,
            hook_id=army_rule.HOOK_ID,
        )
        assert separate is not None
        assert isinstance(separate.payload, dict)
        assert separate.payload["roll_id"] == another.original_result.roll_id
        assert separate.payload["selected_indices"] == []
        assert separate.payload["maximum_reroll_dice"] == 2
        assert len(separate.options) == 1 + len(another.current_values)

    status = submit_blessings_choice(session, request, NO_BLESSING)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    artifact = ReplayArtifact.from_payload(
        session.replay_artifact(artifact_id=f"favoured:{off_board}")
    )
    assert ReplayRunner(artifact).run().reproduced_exactly
