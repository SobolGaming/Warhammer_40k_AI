"""December Lone Operative, Infernal Flames and Formless Horror."""

from dataclasses import replace
from typing import cast

import pytest

from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import december_config, events, exact_restore
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section10_fixtures import payload as shooting_payload
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.access_control import (
    ROLE_POLICY_BY_ROLE,
    PrincipalRole,
    ViewerContext,
)
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.session_protocol import AuthoritativeSession
from warhammer40k_core.adapters.session_revision import (
    SessionNonCommandOrigin,
    SessionRevisionOrigin,
)
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.lone_operative import (
    lone_operative_profile_for_rules_unit,
    lone_operative_target_allowed,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose


def _config(
    operative: str, datasheet_id: str, *, with_lord: bool = False, alternate: bool = False
) -> GameConfig:
    base = december_config()
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    package = ours.points_source_package_id
    assert package is not None
    assert theirs.points_source_package_id == package
    ours = replace(
        ours,
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
        attachment_declarations=(),
        unit_selections=tuple(
            UnitMusterSelection(
                unit_selection_id=key,
                datasheet_id=sheet,
                model_profile_selections=(ModelProfileSelection(f"{sheet}:{key}", 1),),
            )
            for key, sheet in (("changecaster", "000001462"), (operative, datasheet_id))
        ),
        warlord_selection=replace(
            ours.warlord_selection,
            unit_selection_id="changecaster",
            model_profile_id="000001462:changecaster",
        ),
    )
    if alternate:
        ours = replace(
            ours,
            unit_selections=(
                *ours.unit_selections,
                UnitMusterSelection(
                    unit_selection_id="blue",
                    datasheet_id="000002583",
                    model_profile_selections=(ModelProfileSelection("000002583:blue-horrors", 10),),
                ),
            ),
        )
    theirs = replace(
        theirs,
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
        unit_selections=tuple(
            u
            for u in theirs.unit_selections
            if u.unit_selection_id == "belakor"
            or (with_lord and u.unit_selection_id == "lord-of-change-1")
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
        detachment_selection=replace(theirs.detachment_selection, enhancement_ids=()),
    )
    requests: list[ArmyMusterRequest] = []
    for request in (ours, theirs):
        points = calculate_mfm_army_points(catalog=base.army_catalog, request=request)
        requests.append(
            replace(
                request,
                points_source_package_id=package,
                unit_points=points.roster_unit_point_values(),
            )
        )
    return replace(base, army_muster_requests=tuple(requests))


@pytest.mark.parametrize("gap", [12, 14])
def test_changeling_lone_operative_shooting_range(gap: int) -> None:
    _check_range("the-changeling", "000001118", 40, gap)


@pytest.mark.parametrize("gap", [12, 14])
def test_blue_scribes_lone_operative_shooting_range(gap: int) -> None:
    # The December catalog uses a provisional 60 mm estimate for the Large Flying Base.
    _check_range("the-blue-scribes", "000001119", 60, gap)


def _check_range(operative: str, datasheet_id: str, diameter_mm: int, gap: int) -> None:
    radii_inches = (100 + diameter_mm) / (2 * 25.4)
    life, units = formation_model_scene(
        config=_config(operative, datasheet_id),
        poses={
            operative: (Pose.at(40.5 - gap - radii_inches, 55),),
            "changecaster": (Pose.at(29, 58),),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    state = life.state
    assert state is not None
    attacker = units["belakor"]
    target = units[operative].unit_instance_id
    view = rules_unit_view_by_id(state=state, unit_instance_id=target)
    from warhammer40k_core.engine.stealth import (
        native_stealth_model_sources,
        rules_unit_stealth_sources,
    )

    (model_id,) = units[operative].own_model_ids()
    expected = (
        ("40k-app:v1008:chaos-daemons:the-changeling:stealth",)
        if operative == "the-changeling"
        else ()
    )
    assert native_stealth_model_sources(view) == {model_id: expected}
    assert (
        rules_unit_stealth_sources(state=state, target_unit_instance_id=target) is not None
    ) is bool(expected)
    profile = lone_operative_profile_for_rules_unit(view)
    assert profile is not None
    assert profile.source_id == f"40k-app:v1008:chaos-daemons:{operative}:lone-operative"
    assert profile.range_inches == 12
    (shooter,) = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=attacker.unit_instance_id
    )
    (victim,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=target)
    assert abs(shooter.range_to(victim) - gap) < 1e-10
    assert lone_operative_target_allowed(
        scenario=battlefield_scenario_for_state(state=state),
        attacker_unit=attacker,
        attacker_model_instance_id=attacker.own_model_ids()[0],
        target_rules_unit=view,
        profile=profile,
    ) is (gap == 12)
    if gap == 12 and operative == "the-changeling":
        # Passing the range gate alone does not settle other target restrictions.
        return

    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    grant = choose(session, attacker.unit_instance_id, result_id="shooter")
    assert grant.decision_type == "select_shooting_unit_grant"
    choose(session, "decline_shooting_unit_grant", result_id="decline")
    request = choose(session, "normal", result_id="normal")
    assert request.decision_type == "submit_shooting_declaration"
    (row,) = [
        w
        for w in weapon_rows(request)
        if w["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    ]
    if gap > 12:
        before = life.to_payload()
        rejected = submit(session, [row], [target], "normal", result_id="far")
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        validation = payload_object(payload_object(rejected.payload)["proposal_validation"])
        violations = validation["violations"]
        assert isinstance(violations, list)
        (violation,) = violations
        assert payload_object(violation)["violation_code"] == "target_lone_operative"
        assert life.to_payload() == before
        assert exact_restore(life).pending_decision_request() == request
        chosen = units["changecaster"].unit_instance_id
    else:
        chosen = target
    accepted = submit(
        session, [row], [chosen], "normal", result_id="retry" if gap > 12 else "shoot"
    )
    assert accepted.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, accepted.message
    (pool,) = accepted_pools(session)
    assert pool["target_unit_instance_id"] == chosen
    exact_restore(life)
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id=operative.removeprefix("the-"))
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


@pytest.mark.parametrize("focused", [False, True], ids=["witchfire", "focused"])
def test_infernal_flames_profiles_share_one_physical_weapon(focused: bool) -> None:
    life, units = formation_model_scene(
        config=_config("the-changeling", "000001118"),
        poses={
            "the-changeling": (Pose.at(30, 55),),
            "changecaster": (Pose.at(11, 55),),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    session = formation_session(life)
    shooter = units["the-changeling"]
    (bearer,) = shooter.own_model_ids()
    (other,) = units["changecaster"].own_model_ids()
    target = units["belakor"].unit_instance_id
    assert begin(session).decision_type == "select_shooting_unit"
    choose(session, shooter.unit_instance_id, result_id="shooter")
    request = choose(session, "normal", result_id="normal")
    assert request.decision_type == "submit_shooting_declaration"
    rows = sorted(weapon_rows(request), key=lambda r: str(r["weapon_profile_id"]))
    gear = "000001118:infernal-flames"
    assert [row["weapon_profile_id"] for row in rows] == [gear + ":1", gear + ":2"]
    assert all(row["model_instance_id"] == bearer for row in rows)
    assert all(row["wargear_id"] == gear for row in rows)
    assert rows[0]["weapon_instance_id"] == rows[1]["weapon_instance_id"]
    chosen = rows[int(focused)]
    wrong = chosen.copy()
    wrong["model_instance_id"] = other
    before = life.to_payload()
    for bad, reason in (
        (rows, "duplicate_weapon_declaration"),
        ([wrong], "weapon_declaration_unavailable"),
    ):
        rejected = submit(session, bad, [target] * len(bad), "normal", result_id=reason)
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        validation = payload_object(payload_object(rejected.payload)["proposal_validation"])
        violations = validation["violations"]
        assert isinstance(violations, list)
        (violation,) = violations
        assert payload_object(violation)["violation_code"] == reason
        assert life.to_payload() == before
    assert exact_restore(life).pending_decision_request() == request
    result = submit(session, [chosen], [target], "normal")
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    (pool,) = accepted_pools(session)
    assert pool["attacker_model_instance_id"] == bearer
    assert pool["target_unit_instance_id"] == target
    assert pool["weapon_instance_id"] == chosen["weapon_instance_id"]
    assert pool["weapon_profile_id"] == chosen["weapon_profile_id"]
    profile = payload_object(pool["weapon_profile"])
    assert profile["source_ids"] == ["40k-app:v1008:chaos-daemons:the-changeling"]
    assert profile["keywords"] == (
        ["Hazardous", "Ignores Cover", "Psychic", "Torrent"]
        if focused
        else ["Ignores Cover", "Psychic", "Torrent"]
    )
    bonus = 3 if focused else 0
    assert payload_object(profile["attack_profile"])["dice_expression"] == {
        "quantity": 1,
        "sides": 6,
        "modifier": bonus,
    }
    steps = [payload_object(e.payload) for e in events(life, "attack_sequence_step")]
    hits = [payload_object(step["payload"]) for step in steps if step["step"] == "hit"]
    # The declaration defers random Attacks until the weapon group is gathered.
    assert pool["attacks"] == pool["pending_attack_count_bonus"] == 0
    (gathered,) = events(life, "ranged_attack_counts_gathered")
    counts = payload_object(gathered.payload)["counts"]
    assert isinstance(counts, list)
    (entry,) = counts
    count = payload_object(entry)
    assert count["pool_index"] == 0
    (roll,) = (
        payload_object(event.payload)
        for event in events(life, "random_characteristic_rolled")
        if payload_object(event.payload)["characteristic"] == "attacks"
    )
    assert roll["timing"] == "per_weapon"
    rolled = payload_object(roll["roll_state"])
    assert payload_object(rolled["original_result"])["roll_id"] == count["roll_id"]
    values = rolled["current_values"]
    assert isinstance(values, list)
    (face,) = values
    assert type(face) is int
    assert 1 <= face <= 6
    assert len(hits) == count["attacks"] == roll["value"] == face + bonus
    for hit in hits:
        assert hit["skipped"] is True
        assert hit["successful"] is True
        assert hit["roll_state"] is None
    assert sum(step["step"] == "wound" for step in steps) == len(hits)
    hazards = events(life, "hazardous_test_resolved")
    assert len(hazards) == int(focused)
    if focused:
        hazard = payload_object(hazards[0].payload)
        assert hazard["attacking_unit_instance_id"] == shooter.unit_instance_id
        assert hazard["hazardous_weapon_instance_ids"] == [chosen["weapon_instance_id"]]
        assert hazard["hazardous_weapon_profile_ids"] == [chosen["weapon_profile_id"]]
        dice = payload_object(hazard["roll_state"])["current_values"]
        assert isinstance(dice, list)
        (die,) = dice
        assert type(die) is int
        assert 1 <= die <= 6
        assert hazard["successful"] is (die > 2)
        assert hazard["mortal_wounds"] == int(die <= 2)
    exact_restore(life)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="flames")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


@pytest.mark.parametrize(
    ("melee", "seed", "passes", "exhausted"),
    [
        (False, "01", True, False),
        (True, "01", True, False),
        (False, "07", False, False),
        (True, "03", False, False),
        (False, "03", False, True),
        (True, "03", False, True),
    ],
)
def test_formless_horror_tests_the_attacker_before_committing(
    melee: bool, seed: str, passes: bool, exhausted: bool
) -> None:
    from tests.support.section12_fixtures import decline_moves, melee_payload, select_fight

    key = "the-changeling"
    config = replace(_config(key, "000001118"), private_rng_seed=seed * 32)
    life, units = formation_model_scene(
        config=config,
        poses={
            key: (Pose.at(36.5 if melee else 30, 55),),
            "changecaster": (
                Pose.at(8, 55) if exhausted else Pose.at(40.5, 51) if melee else Pose.at(29, 58),
            ),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.FIGHT if melee else BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    session = formation_session(life)
    target = units[key].unit_instance_id
    attacker = units["belakor"].unit_instance_id
    if melee:
        assert decline_moves(session).actor_id == "player-b"
        declaration = select_fight(session, attacker)
        if declaration.decision_type == "select_fight_unit_grant":
            declaration = choose(session, "decline_fight_unit_grant", result_id="decline-fight")
        assert declaration.decision_type == "submit_melee_declaration", (
            declaration.decision_type,
            [o.option_id for o in declaration.options],
        )
        row = next(
            w
            for w in weapon_rows(declaration)
            if w["weapon_profile_id"] == "000001148:the-blade-of-shadows:strike"
        )
        targets = row["engaged_target_unit_instance_ids"]
        assert isinstance(targets, list)
        assert target in targets
    else:
        opening = begin(session)
        assert opening.decision_type == "select_faction_rule_shooting_phase_start_option"
        (mischief,) = opening.options
        assert (
            choose(session, mischief.option_id, result_id="mischief").decision_type
            == "select_shooting_unit"
        )
        assert (
            choose(session, attacker, result_id="attacker").decision_type
            == "select_shooting_unit_grant"
        )
        choose(session, "decline_shooting_unit_grant", result_id="decline")
        declaration = choose(session, "normal", result_id="normal")
        row = next(
            w
            for w in weapon_rows(declaration)
            if w["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
        )

    from warhammer40k_core.engine.decision_request import DecisionRequest
    from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus

    check_views = melee and not passes and not exhausted
    viewers = (ViewerContext.for_player("player-a"), ViewerContext.for_player("player-b"))
    aliases: list[tuple[str, str]] = []

    def attempt(request: DecisionRequest, recipient: str, identifier: str) -> LifecycleStatus:
        if not melee:
            return submit(session, [row], [recipient], "normal", result_id=identifier)
        strike = row
        if check_views:
            from warhammer40k_core.engine.decision_request import DecisionRequestPayload

            offers: list[DecisionRequest] = []
            for viewer in viewers:
                visible = session.view_for_context(viewer=viewer)["pending_decision"]
                assert visible is not None
                offer = DecisionRequest.from_payload(cast(DecisionRequestPayload, visible))
                assert offer.actor_id == "player-b"
                assert offer.decision_type == "submit_melee_declaration"
                (strike,) = [
                    w
                    for w in weapon_rows(offer)
                    if w["weapon_profile_id"] == row["weapon_profile_id"]
                ]
                assert strike["weapon_instance_id"] == row["weapon_instance_id"]
                eligible = strike["engaged_target_unit_instance_ids"]
                assert isinstance(eligible, list)
                assert units["changecaster"].unit_instance_id in eligible
                assert (target in eligible) == (identifier == "attempt")
                offers.append(offer)
            first, request = offers
            pair = first.request_id, request.request_id
            if identifier == "alternate":
                assert pair == aliases[1]
            else:
                aliases.append(pair)
        payload = payload_object(melee_payload(request, attack=False))
        payload["declarations"] = [
            {
                "attacker_model_instance_id": strike["model_instance_id"],
                "wargear_id": strike["wargear_id"],
                "weapon_profile_id": strike["weapon_profile_id"],
                "weapon_instance_id": strike["weapon_instance_id"],
                "selected_weapon_ability_ids": [],
                "target_allocations": [{"target_unit_instance_id": recipient}],
            }
        ]
        if check_views:
            checkpoint = session.to_persistence_payload()
            before_views = [session.view_for_context(viewer=v) for v in viewers]
            if identifier == "alternate":
                for wrong, alias, reason in (
                    (viewers[0], aliases[1][0], "Viewer does not own"),
                    (viewers[1], aliases[0][1], "stale or unissued"),
                ):
                    with pytest.raises(GameLifecycleError, match=reason):
                        session.submit_viewer_parameterized_payload(
                            viewer=wrong, request_id=alias, result_id=identifier, payload=payload
                        )
                    assert session.to_persistence_payload() == checkpoint
                    assert [session.view_for_context(viewer=v) for v in viewers] == before_views
            return session.submit_viewer_parameterized_payload(
                viewer=viewers[1],
                request_id=request.request_id,
                result_id=identifier,
                payload=payload,
            )
        return session.submit_parameterized_payload(
            request_id=request.request_id, result_id=identifier, payload=payload
        )

    status = attempt(declaration, target, "attempt")
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    opening_tests = events(life, "battle_shock_batch_started")
    assert opening_tests, [e.event_type for e in life.decision_controller.event_log.records[-18:]]
    (test,) = opening_tests
    witness = payload_object(test.payload)
    assert witness["target_unit_ids"] == [attacker]
    assert (
        witness["source_id"]
        == "40k-app:v1008:chaos-daemons:the-changeling:000001118:formless-horror"
    )
    (outcome,) = events(life, "attack_target_test_resolved")
    actual = payload_object(outcome.payload)
    assert actual["passed"] is passes
    assert actual["attacker_unit_instance_id"] == attacker
    assert actual["protected_unit_instance_id"] == target
    assert actual["protected_model_instance_id"] == units[key].own_model_ids()[0]
    assert actual["batch_event_id"] == test.event_id
    accepted = "melee_declaration_accepted" if melee else "shooting_declaration_accepted"
    assert life.state is not None
    (roll,) = events(life, "battle_shock_test_resolved")
    assert actual["test_resolved_event_id"] == roll.event_id
    assert payload_object(payload_object(roll.payload)["battle_shock_result"])["passed"] is passes
    if exhausted:
        assert not events(life, accepted)
        marker = (
            "melee_declaration_not_available" if melee else "shooting_without_attacks_completed"
        )
        assert events(life, marker), [
            e.event_type for e in life.decision_controller.event_log.records[-12:]
        ]
    elif not passes:
        assert not events(life, accepted)
        retry = life.pending_decision_request()
        assert retry is not None
        assert retry.actor_id == "player-b"
        assert retry.decision_type == declaration.decision_type
        assert retry.request_id != declaration.request_id
        assert exact_restore(life).pending_decision_request() == retry
        alternate = units["changecaster"].unit_instance_id
        assert life.state is not None
        assert attacker in life.state.battle_shocked_unit_ids
        (restriction,) = (
            f for f in life.state.persisting_effects if f.source_rule_id == witness["source_id"]
        )
        assert restriction.target_unit_instance_ids == (attacker,)
        assert restriction.to_payload() == actual["persisting_effect"]
        from copy import deepcopy

        from warhammer40k_core.engine.lifecycle import GameLifecycle

        before = life.to_payload()
        changed = deepcopy(before)
        (test_event,) = (
            e for e in changed["decisions"]["event_log"] if e["event_id"] == outcome.event_id
        )
        data = test_event["payload"]
        assert isinstance(data, dict)
        data["passed"] = True
        with pytest.raises(GameLifecycleError):
            GameLifecycle.from_payload(changed)
        changed = deepcopy(before)
        changed["state"]["persisting_effects"].remove(restriction.to_payload())
        with pytest.raises(GameLifecycleError, match="prohibition drifted"):
            GameLifecycle.from_payload(changed)
        denied = attempt(retry, target, "forbidden")
        assert denied.status_kind is LifecycleStatusKind.INVALID, denied
        assert life.to_payload() == before
        allowed = attempt(retry, alternate, "alternate")
        assert allowed.status_kind is not LifecycleStatusKind.INVALID, allowed
        assert len(events(life, "battle_shock_batch_started")) == 1
    if not exhausted:
        (commit,) = events(life, accepted)
        history = life.decision_controller.event_log.records
        assert history.index(test) < history.index(outcome) < history.index(commit)
        assert payload_object(commit.payload)["result_id"] == ("attempt" if passes else "alternate")
        if check_views:
            assert len(aliases) == 2
            assert (
                len(
                    {
                        *aliases[0],
                        *aliases[1],
                        declaration.request_id,
                        payload_text(payload_object(commit.payload)["request_id"]),
                    }
                )
                == 6
            )
            links: set[str] = set()
            for viewer, initial, fresh in zip(viewers, aliases[0], aliases[1], strict=True):
                stream = session.events_since_for_context(EventStreamCursor(), viewer=viewer)[
                    "events"
                ]
                (failure,) = [e for e in stream if e["event_type"] == "attack_target_test_resolved"]
                (continuation,) = [
                    e for e in stream if e["event_type"] == "attack_target_test_continued"
                ]
                (attack,) = [e for e in stream if e["event_type"] == "melee_declaration_accepted"]
                assert stream.index(failure) < stream.index(continuation) < stream.index(attack)
                detail = payload_object(failure["payload"])
                assert detail["passed"] is False
                assert detail["request_id"] == initial
                assert detail["protected_unit_instance_id"] == target
                assert continuation["payload"] == {
                    "request_id": initial,
                    "resolution_event_id": failure["event_id"],
                }
                assert payload_object(attack["payload"])["request_id"] == fresh
                links.add(failure["event_id"])
            assert len(links) == 2
            assert outcome.event_id not in links
    if not passes and not melee:
        assert life.state.current_battle_phase is BattlePhase.CHARGE
        assert not any(
            f.source_rule_id == witness["source_id"] for f in life.state.persisting_effects
        )
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="formless"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize(("seed", "passes"), [("03", True), ("11", False)])
def test_formless_horror_reactive_shooting(seed: str, passes: bool) -> None:
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.stratagems import StratagemTargetBinding, StratagemTargetKind

    key = "the-changeling"
    life, units = formation_model_scene(
        config=replace(_config(key, "000001118"), private_rng_seed=seed * 32),
        poses={
            key: (Pose.at(30, 55),),
            "changecaster": (Pose.at(8, 55),),
            "belakor": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.COMMAND,
        turn_player_id="player-a",
    )
    session = formation_session(life)
    attacker = units["belakor"].unit_instance_id
    target = units[key].unit_instance_id
    q = begin(session)
    for n in range(8):
        assert q.actor_id == ("player-b" if n in (0, 1, 6) else "player-a")
        if q.decision_type == "resolve_sequencing_order":
            (next_rule,) = (
                o.option_id for o in q.options if ":belakor:strategic-commander:" in o.option_id
            )
        elif q.decision_type == "select_faction_rule_battle_round_option":
            (next_rule,) = (
                o.option_id for o in q.options if o.label == "Wreathed in Shadows (Aura, Psychic)"
            )
        elif q.decision_type == "select_movement_unit":
            next_rule = units["changecaster"].unit_instance_id if n == 2 else target
        elif q.decision_type == "select_movement_action":
            next_rule = "remain_stationary"
        else:
            break
        q = choose(session, next_rule, result_id=f"opening-{n}")
    assert q.decision_type == "submit_stratagem_target_proposal"
    assert q.actor_id == "player-b"
    offer = payload_object(payload_object(q.payload)["proposal_request"])
    assert (
        payload_object(payload_object(offer["catalog_record"])["definition"])["handler_id"]
        == "core:fire-overwatch"
    )
    proposal = {
        k: offer[k] for k in ("proposal_kind", "context", "catalog_record", "effect_selection")
    }
    proposal["target_binding"] = validate_json_value(
        StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id="player-b",
            target_unit_instance_id=attacker,
        ).to_payload()
    )
    result = session.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="overwatch",
        payload=validate_json_value({"proposal": proposal}),
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
    request = begin(session)
    if request.decision_type == "select_shooting_unit_grant":
        request = choose(session, "decline_shooting_unit_grant", result_id="decline-grant")
    assert request.decision_type == "submit_shooting_declaration", request.decision_type
    row = next(
        w
        for w in weapon_rows(request)
        if w["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    )
    status = submit(session, [row], [target], "snap", result_id="reaction")
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    (outcome,) = events(life, "attack_target_test_resolved")
    witness = payload_object(outcome.payload)
    assert witness["passed"] is passes
    assert witness["attacker_unit_instance_id"] == attacker
    assert witness["protected_unit_instance_id"] == target
    (batch,) = events(life, "battle_shock_batch_started")
    assert payload_object(batch.payload)["active_player_id"] == "player-a"
    assert payload_object(batch.payload)["phase"] == "movement"
    assert len(events(life, "out_of_phase_shooting_declaration_accepted")) == int(passes)
    if not passes:
        effect = payload_object(witness["persisting_effect"])
        assert effect["started_phase"] == "movement"
        (completion,) = events(life, "shooting_without_attacks_completed")
        assert payload_object(completion.payload)["out_of_phase"] is True
        assert payload_object(completion.payload)["source_decision_result_id"] == "overwatch"
        assert life.state is not None
        assert life.state.out_of_phase_shooting_state is None
        assert not any(
            f.source_rule_id == witness["source_id"] for f in life.state.persisting_effects
        )
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="react"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize("case", ["replacement", "split-intent", "sullen-replacement"])
def test_formless_horror_replacement(case: str) -> None:
    key = "the-changeling"
    alternate = case == "sullen-replacement"
    base = _config(key, "000001118", with_lord=True, alternate=alternate)
    config = replace(base, private_rng_seed="01" * 32)
    poses: dict[str, tuple[Pose, ...]] = {
        key: (Pose.at(30, 55),),
        "changecaster": (Pose.at(29, 58),),
        "belakor": (Pose.at(18.1, 55),),
        "lord-of-change-1": (Pose.at(40.5, 55),),
    }
    if alternate:
        # On an open board both remaining enemies are in sight of the same unused weapon.
        poses["blue"] = tuple(Pose.at(35 + 1.2 * (i % 5), 48 + 1.2 * (i // 5)) for i in range(10))
        assert config.mission_setup is not None
        config = replace(
            config,
            mission_setup=replace(
                config.mission_setup,
                battlefield_layout_id=None,
                terrain_layout_id="alternate-open",
                objective_markers=tuple(
                    replace(marker, x_inches=38.4, y_inches=50.8)
                    if marker
                    is max(config.mission_setup.objective_markers, key=lambda m: m.y_inches)
                    else marker
                    for marker in config.mission_setup.objective_markers
                ),
                deployment_map_id="alternate-open",
                terrain_features=(),
                terrain_areas=(),
                objective_terrain_areas=(),
            ),
        )
    life, units = formation_model_scene(
        config=config,
        poses=poses,
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    session = formation_session(life)
    target = units[key].unit_instance_id
    attacker = units["lord-of-change-1"].unit_instance_id
    original = units["changecaster"].unit_instance_id
    q = begin(session)
    for i in range(6):
        if q.decision_type == "submit_shooting_declaration":
            break
        if q.decision_type == "select_shooting_unit":
            assert attacker in {o.option_id for o in q.options}, [
                payload_object(e.payload)["d6"]
                for e in events(life, "shooting_disruption_resolved")
            ]
            option = attacker
        elif q.decision_type == "select_shooting_type":
            option = "normal"
        elif q.decision_type == "select_shooting_unit_grant":
            option = "decline_shooting_unit_grant"
        elif q.decision_type == "select_faction_rule_shooting_phase_start_option":
            (option,) = (
                o.option_id
                for o in q.options
                if o.option_id.endswith("_sustained_hits_d3")
                or o.option_id.endswith(":cav:belakor")
            )
        else:
            assert q.decision_type == "resolve_sequencing_order"
            option = q.options[0].option_id
        q = choose(session, option, result_id=f"pre-{i}")
    assert q.decision_type == "submit_shooting_declaration"
    weapons = [
        w
        for w in weapon_rows(q)
        if w["weapon_profile_id"]
        in {"000001120:bolt-of-change:focused-witchfire", "000001120:rod-of-sorcery:standard"}
    ]
    assert len({payload_text(w["weapon_profile_id"]) for w in weapons}) == 2
    if case == "split-intent":
        # One declaration, two targets. Neither weapon is committed before the test.
        from warhammer40k_core.engine.decision_request import (
            DecisionRequest,
            DecisionRequestPayload,
        )
        from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus

        stamp = "2026-12-23T00:00:00Z"
        owner = ViewerContext.for_player("player-b")
        other = ViewerContext.for_player("player-a")
        role = PrincipalRole.DELAYED_SPECTATOR
        delayed = ViewerContext("watch", role, None, ROLE_POLICY_BY_ROLE[role])
        authority = AuthoritativeSession.create(
            session_id="formless",
            adapter_session=session,
            config=config,
            lifecycle_status=session.advance_until_decision_or_terminal(),
            created_at=stamp,
            started=True,
        )
        origin = SessionRevisionOrigin.noncommand(
            SessionNonCommandOrigin.LEGACY_PARAMETERIZED_DECISION
        )

        def projected(viewer: ViewerContext) -> DecisionRequest:
            item = authority.snapshot_for_viewer(viewer).adapter_session.view_for_context(
                viewer=viewer
            )["pending_decision"]
            assert item is not None
            return DecisionRequest.from_payload(cast(DecisionRequestPayload, item))

        def declare(targets: list[str], result: str) -> LifecycleStatus:
            offer = projected(owner)
            assert offer.actor_id == "player-b"
            assert offer.decision_type == "submit_shooting_declaration"
            rows = [
                w
                for w in weapon_rows(offer)
                if w["weapon_profile_id"]
                in {
                    "000001120:bolt-of-change:focused-witchfire",
                    "000001120:rod-of-sorcery:standard",
                }
            ]
            assert len(rows) == 2
            body = shooting_payload(offer, rows, targets, "normal")
            before = session.to_persistence_payload()
            for viewer, reason in (
                (other, "Viewer does not own"),
                (delayed, "Viewer is not permitted"),
            ):
                with pytest.raises(GameLifecycleError, match=reason):
                    session.submit_viewer_parameterized_payload(
                        viewer=viewer, request_id=offer.request_id, payload=body, result_id=result
                    )
                assert session.to_persistence_payload() == before
            out = session.submit_viewer_parameterized_payload(
                viewer=owner, request_id=offer.request_id, payload=body, result_id=result
            )
            assert out.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, out
            authority.commit_status(out, timestamp=stamp, origin=origin)
            return out

        viewers = (owner, other, delayed)
        initial = [projected(w).request_id for w in viewers]
        assert len(set(initial)) == 3
        assert q.request_id not in initial
        status = declare([target, original], "section10:declare")
        assert authority.snapshot_for_viewer(delayed).session_revision == 0
        assert projected(delayed).request_id == initial[2]
        earlier = authority.snapshot_for_viewer(delayed).adapter_session.events_since_for_context(
            EventStreamCursor(), viewer=delayed
        )
        assert not any(x["event_type"] == "attack_target_test_resolved" for x in earlier["events"])
        retries = [projected(w).request_id for w in (owner, other)]
        assert set(retries).isdisjoint(initial)

        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        (test,) = events(life, "battle_shock_test_resolved")
        shock = payload_object(payload_object(test.payload)["battle_shock_result"])
        assert payload_object(shock["roll_state"])["current_total"] == 5
        assert (shock["total"], shock["leadership_target"]) == (4, 6)
        (denied,) = events(life, "attack_target_test_resolved")
        data = payload_object(denied.payload)
        assert data["request_id"] == q.request_id
        assert data["passed"] is False
        assert data["attacker_unit_instance_id"] == attacker
        assert data["protected_unit_instance_id"] == target
        assert not events(life, "shooting_declaration_accepted")
        assert not events(life, "ranged_attack_counts_gathered")
        assert not events(life, "attack_sequence_step")
        retry = begin(session)
        assert retry.decision_type == q.decision_type
        assert retry.actor_id == q.actor_id == "player-b"
        assert retry.request_id != q.request_id
        assert exact_restore(life).pending_decision_request() == retry
        pairs = [(w["weapon_instance_id"], w["weapon_profile_id"]) for w in weapons]
        reissued = [
            row
            for row in weapon_rows(retry)
            if (row["weapon_instance_id"], row["weapon_profile_id"]) in pairs
        ]
        assert [(w["weapon_instance_id"], w["weapon_profile_id"]) for w in reissued] == pairs
        status = declare([original, original], "retarget")
        assert authority.snapshot_for_viewer(delayed).session_revision == 1
        retries.append(projected(delayed).request_id)
        assert len(set(initial + retries)) == 6
        assert retry.request_id not in retries
        aliases: set[str] = set()
        for viewer, first, fresh in zip(viewers, initial, retries, strict=True):
            snap = authority.snapshot_for_viewer(viewer)
            is_delayed = viewer == delayed
            assert snap.session_revision == (1 if is_delayed else 2)
            delta = snap.adapter_session.events_since_for_context(
                EventStreamCursor(), viewer=viewer
            )
            public = delta["events"]
            (failure,) = [e for e in public if e["event_type"] == "attack_target_test_resolved"]
            (resume,) = [e for e in public if e["event_type"] == "attack_target_test_continued"]
            assert failure["event_id"] != denied.event_id
            aliases.add(failure["event_id"])
            detail = payload_object(failure["payload"])
            assert detail["request_id"] == first
            assert detail["passed"] is False
            assert detail["attacker_unit_instance_id"] == attacker
            assert detail["protected_unit_instance_id"] == target
            assert detail["protected_model_instance_id"] == units[key].own_model_ids()[0]
            assert resume["payload"] == {
                "request_id": first,
                "resolution_event_id": failure["event_id"],
            }
            shots = [
                payload_object(e["payload"])
                for e in public
                if e["event_type"] == "shooting_declaration_accepted"
            ]
            if is_delayed:
                assert not shots
                assert public[: earlier["next_cursor"]] == earlier["events"]
            else:
                (shot,) = shots
                assert shot["request_id"] == fresh
        assert len(aliases) == 3

        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert begin(session).decision_type == "select_attack_weapon_group"
        (accepted,) = events(life, "shooting_declaration_accepted")
        assert payload_object(accepted.payload)["request_id"] == retry.request_id
        assert payload_object(accepted.payload)["result_id"] == "retarget"
        pools = accepted_pools(session)
        assert [(pool["weapon_instance_id"], pool["weapon_profile_id"]) for pool in pools] == pairs
        assert all(pool["target_unit_instance_id"] == original for pool in pools)
        assert len(events(life, "battle_shock_batch_started")) == 1
        exact_restore(life)
        replay = ReplayRunner.from_payload(
            session.replay_artifact(artifact_id="split-intent")
        ).run()
        assert replay.reproduced_exactly
        assert (
            replay.reproduced_decision_count
            == session.decision_record_count() - FORMATION_DECISIONS
        )
        return
    status = submit(session, weapons, [original, original], "normal")
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    group = begin(session)
    assert group.decision_type == "select_attack_weapon_group"
    assert group.actor_id == "player-b"
    assert len(group.options) == 2
    profiles: set[str] = set()
    for choice in group.options:
        payload = payload_object(choice.payload)
        assert payload["target_unit_instance_id"] == original
        contributions = payload_object(payload["gathered_group"])["contributions"]
        assert isinstance(contributions, list)
        (entry,) = contributions
        row = payload_object(entry)
        assert row["attacker_model_instance_id"] == units["lord-of-change-1"].own_model_ids()[0]
        assert row["target_unit_instance_id"] == original
        profiles.add(payload_text(row["weapon_profile_id"]))
    assert profiles == {payload_text(w["weapon_profile_id"]) for w in weapons}
    q = choose(session, group.options[0].option_id, result_id="shoot-0")
    (death,) = events(life, "model_destroyed")
    assert (
        payload_object(death.payload)["model_instance_id"]
        == units["changecaster"].own_model_ids()[0]
    )
    assert q.decision_type == "select_target_replacement"
    assert q.actor_id == "player-b"
    exact_restore(life)
    assert not events(life, "battle_shock_batch_started")
    next_choice = choose(session, "target:" + target, result_id="replace")
    (outcome,) = events(life, "attack_target_test_resolved")
    if alternate:
        assert payload_object(outcome.payload)["passed"] is False
        assert next_choice.decision_type == "select_target_replacement"
        blue = units["blue"].unit_instance_id
        choose(session, "target:" + blue, result_id="alternate")
        _split_after_battle_shock(session, blue, attacker)
        return
    assert payload_object(outcome.payload)["passed"] is True
    assert next_choice.decision_type == "select_psychic_attack_modifier_ignores"
    (committed,) = events(life, "target_replacement_resolved")
    change = payload_object(committed.payload)
    assert change["source_decision_request_id"] == q.request_id
    assert change["source_decision_result_id"] == "replace"
    assert change["replacement_target_ids"] == [target]
    assert (
        change["used_pool_indices"]
        == payload_object(payload_object(group.options[0].payload)["gathered_group"])[
            "pool_indices"
        ]
    )
    assert payload_object(outcome.payload)["attacker_unit_instance_id"] == attacker
    assert payload_object(outcome.payload)["protected_unit_instance_id"] == target
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="replacement"))
        .run()
        .reproduced_exactly
    )


def _split_after_battle_shock(session: LocalGameSession, uid: str, attacker: str) -> None:
    """A newly born Brimstone had no wounds at the earlier targeting test."""
    from tests.support.sorcerer_native import native_choice
    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind, UnitPlacement
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
    from warhammer40k_core.engine.rules_units import rules_unit_is_battle_shocked

    saved = session.to_persistence_payload()
    branch = LocalGameSession.from_persistence_payload(saved)
    assert branch.to_persistence_payload() == saved
    life = branch.lifecycle
    assert life.state is not None
    field = life.state.battlefield_state
    assert field is not None
    for step in range(8):
        q = begin(branch)
        assert rules_unit_is_battle_shocked(state=life.state, unit_instance_id=attacker)
        if q.decision_type == "submit_catalog_model_materialization_placement":
            assert q.actor_id == "player-a"
            data = payload_object(q.payload)
            assert data["source_unit_instance_id"] == uid
            assert (
                data["materialization_descriptor_id"] == "horror-materialization:brimstone-horror"
            )
            (roll,) = (
                payload_object(e.payload)
                for e in events(life, "catalog_model_materialization_roll_resolved")
                if e.event_id == data["roll_event_id"]
            )
            slot = field.model_placement_by_id(payload_text(roll["destroyed_model_instance_id"]))
            ids = data["model_instance_ids"]
            assert isinstance(ids, list)
            (mid,) = ids
            proposal = PlacementProposalPayload(
                proposal_request_id=q.request_id,
                proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
                unit_instance_id=uid,
                placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
                attempted_placement=UnitPlacement(
                    army_id=slot.army_id,
                    player_id=slot.player_id,
                    unit_instance_id=uid,
                    model_placements=(replace(slot, model_instance_id=payload_text(mid)),),
                ),
            )
            result = branch.submit_parameterized_payload(
                request_id=q.request_id,
                result_id=f"restore-position-{step}",
                payload=validate_json_value(proposal.to_payload()),
            )
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
            assert mid in life.state.catalog_materialized_model_ids
            assert len(events(life, "battle_shock_test_resolved")) == 1
            exact_restore(life)
            replay = ReplayRunner.from_payload(
                branch.replay_artifact(artifact_id="shock-split")
            ).run()
            assert replay.reproduced_exactly
            assert (
                replay.reproduced_decision_count
                == branch.decision_record_count() - FORMATION_DECISIONS
            )
            return
        assert q.decision_type == "select_damage_allocation_model"
        native_choice(branch)
    pytest.fail("Expected a Brimstone placement after the failed targeting test")
