"""Native v995 Berzerker Warband Blessings reroll controls."""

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
from warhammer40k_core.core.dice import DiceRollState
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import EnhancementAssignment, WarlordSelection
from warhammer40k_core.engine.battle_round_hooks import BattleRoundStartRequestContext
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_request import DecisionRequest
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
from warhammer40k_core.engine.sequencing import SEQUENCING_DECISION_TYPE
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.interfaces.cli import render_pending_decision_for_cli, submit_cli_choice
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_favoured_of_khorne_v995 as source,
)

_BEARER = "slaughterbound"
_BEARER_PROFILE = "000004103:slaughterbound"
_BODYGUARD = "exalted-eightbound-1"
_DECLARE_BEARER_RESERVE = f"declare_strategic_reserves:favoured-a:{_BEARER}"
_LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-1"
_NO_BLESSING = "world_eaters:blessings:none"
_ANGRON_SOURCE = pack.WRATHFUL_PRESENCE_MODES[pack.BLOOD_GODS_FAVOUR_MODE].source_id


@pytest.fixture(scope="module")
def development_catalog() -> CanonicalCatalogPackage:
    original = load_player_army_list(ROSTER_PATH)
    assert original.declared_total_points == 1985
    base = build_catalog_package(original, retained_source_rows(original))
    definition = source.favoured_of_khorne_definition()
    assert definition.points == 20
    if definition in base.army_catalog.enhancements:
        return base
    # Supply the same definition while shared catalog integration is pending.
    return replace(
        base,
        army_catalog=replace(
            base.army_catalog,
            enhancements=(*base.army_catalog.enhancements, definition),
            detachments=tuple(
                replace(row, enhancement_ids=(*row.enhancement_ids, definition.enhancement_id))
                if row.detachment_id == source.BERZERKER_WARBAND_ID
                else row
                for row in base.army_catalog.detachments
            ),
        ),
    )


def _session(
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


def _submit(session: LocalGameSession, request: DecisionRequest, option_id: str) -> LifecycleStatus:
    assert request.actor_id is not None
    prompt = render_pending_decision_for_cli(session=session, viewer_player_id=request.actor_id)
    return submit_cli_choice(
        session=session,
        prompt=prompt,
        choice=option_id,
        result_id=f"{request.request_id}:{option_id}",
    )


def _reach_player_a_blessings(session: LocalGameSession, *, off_board: bool) -> DecisionRequest:
    reserved = False
    for _ in range(40):
        request = pending_request(session)
        assert request.actor_id is not None
        if request.decision_type == "select_faction_rule_battle_round_option":
            if request.actor_id == "player-a":
                assert reserved is off_board
                return request
            assert _NO_BLESSING in {option.option_id for option in request.options}
            status = _submit(session, request, _NO_BLESSING)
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
                status = _submit(session, request, _DECLARE_BEARER_RESERVE)
                reserved = True
            else:
                status = _submit(session, request, "complete_reserve_declarations")
        else:
            status = _submit(session, request, request.options[0].option_id)
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, (
            request.decision_type,
            status,
        )
    pytest.fail("Did not reach the native player-A round-start Blessings request.")


@pytest.mark.parametrize("off_board", [False, True], ids=["deployed", "strategic-reserves"])
def test_favoured_native_blessings_roll(
    development_catalog: CanonicalCatalogPackage, off_board: bool
) -> None:
    session = _session(development_catalog, off_board=off_board)
    request = _reach_player_a_blessings(session, off_board=off_board)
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
        for index in (1, 5):
            assert isinstance(request.payload, dict)
            assert request.payload["roll_id"] == roll_id
            assert request.payload["current_values"] == list(original.current_values)
            status = _submit(session, request, f"add-die-{index}")
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
            request = pending_request(session)
            assert f"add-die-{index}" not in {option.option_id for option in request.options}
        assert tuple(option.option_id for option in request.options) == ("finish",)
        assert latest_roll_state(decisions=decisions, roll_id=roll_id) == original
        status = _submit(session, request, "finish")
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = pending_request(session)
        updated = latest_roll_state(decisions=decisions, roll_id=roll_id)
        assert updated.rerolled_indices() == (1, 5)
        assert len(updated.rerolls) == 1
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

    status = _submit(session, request, _NO_BLESSING)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    artifact = ReplayArtifact.from_payload(
        session.replay_artifact(artifact_id=f"favoured:{off_board}")
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def _start_angron_mode(session: LocalGameSession) -> DecisionRequest:
    request = _reach_player_a_blessings(session, off_board=False)
    assert pack.BLOOD_GODS_FAVOUR_MODE in {option.option_id for option in request.options}
    status = _submit(session, request, pack.BLOOD_GODS_FAVOUR_MODE)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    return pending_request(session)


@pytest.fixture(scope="module")
def combined_session(development_catalog: CanonicalCatalogPackage) -> LocalGameSession:
    session = _session(development_catalog, include_angron=True)
    assert _start_angron_mode(session).decision_type == SEQUENCING_DECISION_TYPE
    return session


def _select_indices(
    session: LocalGameSession,
    *,
    reroll_source: str,
    cap: int,
    expected_values: DiceRollState,
    selected: tuple[int, ...],
) -> DecisionRequest:
    request = pending_request(session)
    roll_id = expected_values.original_result.roll_id
    assert isinstance(request.payload, dict)
    assert request.payload["source_rule_id"] == reroll_source
    assert request.payload["maximum_reroll_dice"] == cap
    assert request.payload["roll_id"] == roll_id
    assert request.payload["current_values"] == list(expected_values.current_values)
    assert request.payload["selected_indices"] == []
    assert {option.option_id for option in request.options} == {
        "finish",
        *(
            f"add-die-{index}"
            for index in range(len(expected_values.current_values))
            if index not in expected_values.rerolled_indices()
        ),
    }
    for index in selected:
        status = _submit(session, request, f"add-die-{index}")
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = pending_request(session)
        assert f"add-die-{index}" not in {option.option_id for option in request.options}
    eligible_dice = len(expected_values.current_values) - len(expected_values.rerolled_indices())
    if len(selected) == min(cap, eligible_dice):
        assert tuple(option.option_id for option in request.options) == ("finish",)
    if not selected:
        assert request.option_by_id("finish").label == "Keep all dice"
    assert (
        latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
        == expected_values
    )
    status = _submit(session, request, "finish")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    return pending_request(session)


@pytest.mark.parametrize(
    ("first_source", "first_cap", "first_picks", "second_source", "second_cap", "second_picks"),
    [
        (_ANGRON_SOURCE, 6, (0, 1, 2, 3, 4, 5), source.SOURCE_ID, 2, (6, 7)),
        (source.SOURCE_ID, 2, (6, 7), _ANGRON_SOURCE, 6, (0, 1, 2, 3, 4, 5)),
        (source.SOURCE_ID, 2, (), _ANGRON_SOURCE, 6, (2,)),
    ],
    ids=["angron-first", "favoured-first", "decline-favoured"],
)
def test_combined_blessings_rerolls_share_one_native_roll(
    combined_session: LocalGameSession,
    first_source: str,
    first_cap: int,
    first_picks: tuple[int, ...],
    second_source: str,
    second_cap: int,
    second_picks: tuple[int, ...],
) -> None:
    session = combined_session.fork()
    order = pending_request(session)
    assert order.decision_type == SEQUENCING_DECISION_TYPE
    assert order.actor_id == "player-a"
    assert {option.label for option in order.options} == {
        "Favoured of Khorne",
        "The Blood God's Favour",
    }
    (choice_index,) = (
        index
        for index, option in enumerate(order.options, 1)
        if option.option_id.endswith(f":{first_source}")
    )
    status = _submit(session, order, str(choice_index))
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    first = pending_request(session)
    assert isinstance(first.payload, dict)
    roll_id = first.payload["roll_id"]
    assert isinstance(roll_id, str)
    original = latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
    assert original.rerolls == ()
    second = _select_indices(
        session,
        reroll_source=first_source,
        cap=first_cap,
        expected_values=original,
        selected=first_picks,
    )
    first_result = latest_roll_state(
        decisions=session.lifecycle.decision_controller, roll_id=roll_id
    )
    assert first_result.rerolled_indices() == first_picks
    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    session = LocalGameSession.from_persistence_payload(checkpoint)
    assert pending_request(session) == second

    final_request = _select_indices(
        session,
        reroll_source=second_source,
        cap=second_cap,
        expected_values=first_result,
        selected=second_picks,
    )
    final = latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
    assert final.original_result == original.original_result
    assert tuple(row.selected_indices for row in final.rerolls) == tuple(
        picks for picks in (first_picks, second_picks) if picks
    )
    assert isinstance(final_request.payload, dict)
    assert final_request.payload["roll_state"] == final.to_payload()
    assert final_request.payload["dice_values"] == list(final.current_values)
    status = _submit(session, final_request, _NO_BLESSING)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    artifact = ReplayArtifact.from_payload(
        session.replay_artifact(artifact_id=f"combined:{first_source}")
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def test_angron_only_keeps_native_six_die_selection(
    development_catalog: CanonicalCatalogPackage,
) -> None:
    session = _session(development_catalog, include_angron=True, include_favoured=False)
    request = _start_angron_mode(session)
    assert request.decision_type == "select_faction_rule_battle_round_option"
    assert isinstance(request.payload, dict)
    roll_id = request.payload["roll_id"]
    assert isinstance(roll_id, str)
    original = latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
    final = _select_indices(
        session,
        reroll_source=_ANGRON_SOURCE,
        cap=6,
        expected_values=original,
        selected=(0, 1, 2, 3, 4, 5),
    )
    assert isinstance(final.payload, dict)
    assert final.payload["effect_kind"] == army_rule.BLESSINGS_OF_KHORNE_EFFECT_KIND
