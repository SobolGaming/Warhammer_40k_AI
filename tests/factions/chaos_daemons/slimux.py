"""Stock December Slimux and Beast of Nurgle formations."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_game import december_config
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection


def slimux_config(
    *, attached: bool, gnarlmaw: bool = False, opposed_casters: bool = False
) -> GameConfig:
    base = december_config()
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    package = ours.points_source_package_id
    assert package is not None
    assert theirs.points_source_package_id == package
    roster = [("horticulous-slimux", "000001466"), ("beasts-of-nurgle", "000001134")]
    if gnarlmaw:
        roster.append(("feculent-gnarlmaw", "000001470"))
    if opposed_casters:
        roster.append(("changecaster", "000001462"))
    ours = replace(
        ours,
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
        attachment_declarations=(AttachmentDeclaration("horticulous-slimux", "beasts-of-nurgle"),)
        if attached
        else (),
        unit_selections=tuple(
            UnitMusterSelection(
                unit_selection_id=key,
                datasheet_id=sheet,
                model_profile_selections=(ModelProfileSelection(f"{sheet}:{key}", 1),),
            )
            for key, sheet in roster
        ),
        warlord_selection=replace(
            ours.warlord_selection,
            unit_selection_id="horticulous-slimux",
            model_profile_id="000001466:horticulous-slimux",
        ),
    )
    theirs = replace(
        theirs,
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
        unit_selections=tuple(
            u for u in theirs.unit_selections if u.unit_selection_id == "belakor"
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
        detachment_selection=replace(theirs.detachment_selection, enhancement_ids=()),
    )
    if opposed_casters:
        theirs = replace(
            theirs,
            unit_selections=(
                *theirs.unit_selections,
                UnitMusterSelection(
                    unit_selection_id="enemy",
                    datasheet_id="000001462",
                    model_profile_selections=(ModelProfileSelection("000001462:changecaster", 1),),
                ),
            ),
        )
    requests: list[ArmyMusterRequest] = []
    for request in (ours, theirs):
        points = calculate_mfm_army_points(catalog=base.army_catalog, request=request)
        if gnarlmaw and request is ours:
            (fort,) = (line for line in points.unit_lines if line.datasheet_id == "000001470")
            assert fort.total_points == 100
        requests.append(
            replace(
                request,
                points_source_package_id=package,
                unit_points=points.roster_unit_point_values(),
            )
        )
    return replace(base, army_muster_requests=tuple(requests))


def submit_group_discount(
    session: LocalGameSession, discount: DecisionRequest, *, option: str
) -> DecisionRequest:
    """Bind a public Heroic Intervention discount to each viewer's prior proposal."""
    import pytest

    from tests.support.section02_consumers import payload_object, payload_text
    from tests.support.section15_fixtures import request
    from warhammer40k_core.adapters.access_control import (
        ROLE_POLICY_BY_ROLE,
        PrincipalRole,
        ViewerContext,
    )
    from warhammer40k_core.adapters.event_stream import EventStreamCursor
    from warhammer40k_core.engine.phase import GameLifecycleError

    owner = ViewerContext.for_player("player-a")
    active = ViewerContext.for_player("player-b")
    coach = ViewerContext(
        principal_id="coach-a",
        role=PrincipalRole.COACH,
        viewer_player_id="player-a",
        policy=ROLE_POLICY_BY_ROLE[PrincipalRole.COACH],
    )
    viewers = (owner, active, coach)
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    views = [session.view_for_context(viewer=v) for v in viewers]
    streams = [session.events_since_for_context(EventStreamCursor(), viewer=v) for v in viewers]
    aliases: list[str] = []
    sources: set[str] = set()
    for view, stream in zip(views, streams, strict=True):
        pending = view["pending_decision"]
        assert pending is not None
        assert pending["decision_type"] == discount.decision_type
        assert pending["actor_id"] == "player-a"
        assert [o["option_id"] for o in pending["options"]] == [
            o.option_id for o in discount.options
        ]
        aliases.append(pending["request_id"])
        data = payload_object(pending["payload"])
        source = payload_object(data["source_decision_result"])
        assert source["request_id"] == data["source_decision_request_id"]
        assert source["result_id"] == data["source_decision_result_id"]
        assert source["decision_type"] == "submit_stratagem_target_proposal"
        assert source["actor_id"] == "player-a"
        assert (
            data["target_unit_instance_id"]
            == payload_object(discount.payload)["target_unit_instance_id"]
        )
        recorded = [
            payload_object(row["payload"])["result"]
            for row in stream["events"]
            if row["event_type"] == "decision_recorded"
        ]
        assert recorded[-1] == source
        sources.update((payload_text(source["request_id"]), payload_text(source["result_id"])))
    assert len(sources) == 6
    assert len(set(aliases)) == 3
    assert discount.request_id not in aliases
    assert "heroic-group" not in sources
    for viewer, request_id, reason in (
        (active, aliases[1], "does not own"),
        (coach, aliases[2], "not permitted"),
        (owner, aliases[1], "stale or unissued"),
    ):
        with pytest.raises(GameLifecycleError, match=reason):
            restored.submit_viewer_option(
                viewer=viewer, request_id=request_id, option_id=option, result_id="pay-group"
            )
        assert restored.to_persistence_payload() == saved
        assert views == [restored.view_for_context(viewer=v) for v in viewers]
        assert streams == [
            restored.events_since_for_context(EventStreamCursor(), viewer=v) for v in viewers
        ]
    return request(
        session.submit_viewer_option(
            viewer=owner, request_id=aliases[0], option_id=option, result_id="pay-group"
        )
    )
