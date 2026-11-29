"""Source-backed Screamers movement and crossing RuleIR shape controls."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from functools import cache
from typing import cast

import pytest

from tests.support.faction_batch01 import (
    Scene,
    anchor,
    locate,
    request,
    scene,
    selection,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section05_fixtures import replace_unit
from tests.support.section20_fixtures import ingress_request, reserve_scene, submit_ingress
from tests.support.section23_fixtures import LORD, section23_definitions
from tests.support.wahapedia_bridge_fixtures import (
    bloodthirster_bridge_artifacts,
    screamers_bridge_artifacts,
)
from tests.support.wahapedia_source_fixtures import catalog_package_id, catalog_version
from tests.unit_keyword_helpers import with_unit_keywords
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import CatalogJsonObject
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.dice import DiceRollResult, DiceRollResultPayload
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.engine.ability_catalog import catalog_ability_records_from_catalog
from warhammer40k_core.engine.catalog_rule_consumption import (
    SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE,
    catalog_rule_ir_consumers_for_rule,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import EventRecord, validate_json_value
from warhammer40k_core.engine.mortal_wound_destruction_routing import EVIDENCE_KEY
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE,
    mortal_wound_resolution_source_context,
)
from warhammer40k_core.engine.move_crossing_rule import (
    MoveCrossingRule,
    crossed_enemy_rules_units,
    move_crossing_rule,
    moving_model_crosses_on_or_above,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rule_deadly_demise_mortal_wound_routing import (
    RULE_MODEL_DESTRUCTION_DEADLY_DEMISE_SOURCE_KIND,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.unit_move_completed_hooks import (
    UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT,
    UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_ROLLED_EVENT,
    apply_unit_move_completed_mortal_wound_feel_no_pain_decision,
)
from warhammer40k_core.geometry.base import CircularBase, RectangularBase
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import (
    TerrainFeatureDefinition,
    TerrainFeatureKind,
    TerrainFloorDefinition,
)
from warhammer40k_core.geometry.terrain_classification import TerrainAreaClassification
from warhammer40k_core.geometry.volume import Model, ModelVolume
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_package
from warhammer40k_core.rules.rule_ir import (
    RuleIR,
    RuleParameter,
    RuleParameterValue,
    parameter_payload,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import faction_pack_rule_ir

__all__ = ("section23_definitions",)


@cache
def _crossing_definitions() -> Section02Definitions:
    package = build_canonical_catalog_package(
        package_id=catalog_package_id(),
        catalog_version=catalog_version(),
        source_artifacts=screamers_bridge_artifacts(),
    )
    sheet_id = "000001127"
    faction = package.army_catalog.factions[0]
    detachment_id = "cavalcade-of-chaos"
    catalog = replace(
        package.army_catalog,
        factions=(replace(faction, faction_id="chaos-daemons"),),
        detachments=(
            DetachmentDefinition(
                canonical_detachment_id=detachment_id,
                detachment_id=detachment_id,
                name="Cavalcade of Chaos",
                faction_id="chaos-daemons",
                detachment_point_cost=1,
                unit_datasheet_ids=(sheet_id,),
                force_disposition_ids=("take-and-hold", "purge-the-foe"),
                source_ids=("fixture:scoped-screamers",),
            ),
        ),
    )
    return Section02Definitions(replace(package, army_catalog=catalog), 0.0)


def _crossing_scene() -> Scene:
    definitions = _crossing_definitions()
    sheet_id = "000001127"
    s = scene(
        definitions,
        (selection(definitions, sheet_id, "mover"),),
        tuple(selection(definitions, sheet_id, name) for name in ("crossed", "second", "miss")),
        seed="catalog-move-crossing",
    )
    locate(s, "own:mover", tuple(Pose.at(10, y) for y in (10, 12.3, 14.6)))
    for name, y in (("crossed", 10), ("second", 14.6), ("miss", 24)):
        locate(s, f"foe:{name}", (Pose.at(14, y), Pose.at(16, y), Pose.at(15, y + 1.6)))
    anchor(s)
    return s


def _submit_crossing_path(
    s: Scene, *, dx: float, fly: bool = True, transit_height: float | None = None
) -> LifecycleStatus:
    status = s.session.advance_until_decision_or_terminal()
    step = request(status, "select_movement_unit")
    step = request(
        s.session.submit_option(
            request_id=step.request_id, option_id="own:mover", result_id="crossing:unit"
        ),
        "select_movement_action",
    )
    movement_mode = (MovementMode.FLY_TAKE_TO_SKIES if fly else MovementMode.NORMAL).value
    action = next(
        o
        for o in step.options
        if isinstance(o.payload, dict)
        and o.payload.get("movement_phase_action") == "normal_move"
        and o.payload.get("movement_mode") == movement_mode
    )
    step = request(
        s.session.submit_option(
            request_id=step.request_id, option_id=action.option_id, result_id="crossing:action"
        ),
        "submit_movement_proposal",
    )
    proposal = MovementProposalRequest.from_decision_request_payload(step.payload)
    assert proposal.context is not None
    assert proposal.context["movement_mode"] == movement_mode
    assert proposal.movement_phase_action is not None
    assert s.state.battlefield_state is not None
    placements = s.state.battlefield_state.unit_placement_by_id("own:mover").model_placements
    paths: list[tuple[str, tuple[Pose, ...]]] = []
    for model in placements:
        start = model.pose
        end = Pose.at(start.position.x + dx, start.position.y)
        transit = (
            ()
            if transit_height is None
            else (
                Pose.at(start.position.x, start.position.y, transit_height),
                Pose.at(end.position.x, end.position.y, transit_height),
            )
        )
        paths.append((model.model_instance_id, (start, *transit, end)))
    witness = PathWitness.for_paths(tuple(paths))
    payload = MovementProposalPayload(
        step.request_id,
        proposal.proposal_kind,
        "own:mover",
        proposal.movement_phase_action,
        witness,
        movement_mode=movement_mode,
    )
    return s.session.submit_parameterized_payload(
        request_id=step.request_id,
        payload=validate_json_value(payload.to_payload()),
        result_id="crossing:move",
    )


@pytest.mark.parametrize(
    ("outcome", "dx"), [("use", 10), ("decline", 10), ("no_crossing", -4), ("invalid", 4)]
)
def test_screamers_native_move_crossing_through_session(outcome: str, dx: float) -> None:
    s = _crossing_scene()
    initial = s.session.lifecycle.to_payload()
    status = _submit_crossing_path(s, dx=dx)
    controller = s.session.lifecycle.decision_controller
    completions = tuple(
        event
        for event in controller.event_log.records
        if event.event_type == "movement_activation_completed"
    )
    if outcome == "invalid":
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert not completions
        assert not _crossing_rolls(s)
        return
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    (completed,) = completions
    if outcome != "no_crossing":
        pending = request(
            status, SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE
        )
        assert isinstance(pending.payload, dict)
        assert pending.actor_id == "owner"
        assert pending.payload["ability_name"] == "Slashing Dive"
        assert pending.payload["source_rule_id"] == (
            "gw-11e-chaos-daemons-screamers-datasheet-2026-07:datasheet:000001127:3"
        )
        assert pending.payload["available_target_unit_instance_ids"] == [
            "foe:crossed",
            "foe:second",
        ]
        assert pending.payload["roll_count"] == 3
        assert len(pending.options) == 3  # Two canonical enemy units and decline.
        assert not _crossing_rolls(s)
        selection = pending.options[0 if outcome == "decline" else 1]
        if outcome == "use":
            mover_ids = s.units["own:mover"].own_model_ids()
            assert crossed_enemy_rules_units(
                state=s.state,
                decisions=controller,
                source_rules_unit_id="own:mover",
                source_player_id="owner",
                trigger_event_id=completed.event_id,
                path_model_ids=(mover_ids[0],),
                excluded_keywords=(),
            ) == (("foe:crossed", "opponent"),)
            assert crossed_enemy_rules_units(
                state=s.state,
                decisions=controller,
                source_rules_unit_id="own:mover",
                source_player_id="owner",
                trigger_event_id=completed.event_id,
                path_model_ids=(mover_ids[2],),
                excluded_keywords=(),
            ) == (("foe:second", "opponent"),)
            filtered_state = deepcopy(s.state)
            target = s.units["foe:second"]
            replace_unit(
                filtered_state,
                with_unit_keywords(target, keywords=(*target.keywords, "VEHICLE")),
            )
            assert crossed_enemy_rules_units(
                state=filtered_state,
                decisions=controller,
                source_rules_unit_id="own:mover",
                source_player_id="owner",
                trigger_event_id=completed.event_id,
                path_model_ids=mover_ids,
                excluded_keywords=("MONSTER", "VEHICLE"),
            ) == (("foe:crossed", "opponent"),)
            with pytest.raises(DecisionError, match="option_id"):
                s.session.submit_option(
                    request_id=pending.request_id,
                    option_id="foe:miss",
                    result_id="crossing:invalid",
                )
            assert s.session.lifecycle.pending_decision_request() == pending
            assert not _crossing_rolls(s)
        status = s.session.submit_option(
            request_id=pending.request_id,
            option_id=selection.option_id,
            result_id="crossing:choice",
        )
        for index in range(3):
            allocation = status.decision_request
            if (
                allocation is None
                or allocation.decision_type != SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE
            ):
                break
            assert allocation.actor_id == "opponent"
            status = s.session.submit_option(
                request_id=allocation.request_id,
                option_id=allocation.options[0].option_id,
                result_id=f"crossing:allocate:{index}",
            )
        artifact = ReplayArtifact.capture(
            artifact_id="crossing:replay",
            initial_lifecycle_payload=initial,
            final_lifecycle=s.session.lifecycle,
        )
        replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
        assert replay.reproduced_exactly, replay.to_payload()
    else:
        next_request = status.decision_request
        assert (
            next_request is None
            or next_request.decision_type
            != SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE
        )
    rolls = _crossing_rolls(s)
    assert len(rolls) == (3 if outcome == "use" else 0)
    successful = 0
    for roll in rolls:
        assert isinstance(roll.payload, dict)
        assert roll.payload["roll_threshold"] == 4
        assert roll.payload["target_unit_instance_id"] == "foe:crossed"
        rolled = roll.payload["trigger_roll"]
        assert isinstance(rolled, dict)
        total = rolled["current_total"]
        assert type(total) is int
        successful += int(total >= 4)
    resolved = [
        event
        for event in controller.event_log.records
        if event.event_type == UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT
    ]
    assert len(resolved) == successful
    assert bool(resolved) is (outcome == "use")
    for effect in resolved:
        assert isinstance(effect.payload, dict)
        assert effect.payload["mortal_wounds"] == 1
        assert effect.payload["target_unit_instance_id"] == "foe:crossed"


def _casualty_scene(*, extinct: bool, rng_seed_label: str) -> Scene:
    definitions = _crossing_definitions()
    sheet = "000001127"
    s = scene(
        definitions,
        (selection(definitions, sheet, "mover", full=True),),
        tuple(selection(definitions, sheet, name) for name in ("crossed", "second", "miss")),
        seed="crossing-casualty",
        rng_seed_label=rng_seed_label,
    )
    locate(s, "own:mover", tuple(Pose.at(x, y) for x in (9, 11) for y in (10, 12.2, 14.4)))
    locate(s, "foe:crossed", tuple(Pose.at(15, y) for y in (10, 7.8, 5.6)))
    locate(s, "foe:second", (Pose.at(15, 14.4), Pose.at(17, 14.4), Pose.at(16, 16)))
    locate(s, "foe:miss", (Pose.at(14, 25), Pose.at(16, 25), Pose.at(15, 27)))
    if extinct:
        unit = s.units["foe:crossed"]
        replace_unit(
            s.state,
            replace(
                unit,
                own_models=tuple(replace(model, wounds_remaining=1) for model in unit.own_models),
            ),
        )
    anchor(s)
    return s


def _unit_wounds(session: LocalGameSession, unit_id: str) -> tuple[int, ...]:
    state = session.lifecycle.state
    assert state is not None
    return tuple(
        model.current_wounds
        for model in rules_unit_view_by_id(state=state, unit_instance_id=unit_id).own_models
    )


def _choose_crossed(s: Scene, pending: DecisionRequest) -> LifecycleStatus:
    option = next(
        option
        for option in pending.options
        if isinstance(option.payload, dict)
        and isinstance(
            target := option.payload.get("selected_unit_move_completed_mortal_wounds_target"), dict
        )
        and target.get("target_unit_instance_id") == "foe:crossed"
    )
    return s.session.submit_option(
        request_id=pending.request_id, option_id=option.option_id, result_id="crossing:choice"
    )


def _allocate_crossing(session: LocalGameSession, model_id: str, result_id: str) -> LifecycleStatus:
    pending = session.lifecycle.pending_decision_request()
    assert pending is not None
    assert pending.decision_type == SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE
    assert pending.actor_id == "opponent"
    return session.submit_option(
        request_id=pending.request_id, option_id=model_id, result_id=result_id
    )


@pytest.mark.parametrize("public_submission", [True, False], ids=("session", "continuation"))
def test_crossing_rejects_allocation_without_destruction_routing_evidence(
    public_submission: bool,
) -> None:
    s = _casualty_scene(extinct=False, rng_seed_label="crossing-casualty-0")
    choice = request(
        _submit_crossing_path(s, dx=12),
        SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE,
    )
    request(_choose_crossed(s, choice), SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE)
    decisions = s.session.lifecycle.decision_controller
    allocation = decisions.queue.peek_next()
    payload = allocation.payload
    assert isinstance(payload, dict)
    progress = payload["mortal_wound_progress"]
    assert isinstance(progress, dict)
    source_context = progress["source_context"]
    assert isinstance(source_context, dict)
    del source_context[EVIDENCE_KEY]

    persisted_before = deepcopy(s.session.to_persistence_payload())
    controller_before = deepcopy(decisions.to_payload())
    pending_before = deepcopy(decisions.queue.pending_requests)
    events_before = deepcopy(decisions.event_log.records)
    request_count_before = s.state.decision_request_count
    seed_before = s.state.private_rng_seed

    option_id = allocation.options[0].option_id
    result_id = "crossing:missing-destruction-evidence"
    if public_submission:
        status = s.session.submit_option(
            request_id=allocation.request_id, option_id=option_id, result_id=result_id
        )
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert status.message == "Rule mortal wound destruction evidence is missing."
    else:
        continuation = DecisionController()
        continuation.request_decision(allocation)
        result = DecisionResult.for_request(
            request=allocation, selected_option_id=option_id, result_id=result_id
        )
        continuation.submit_result(result)
        continuation_before = deepcopy(continuation.to_payload())
        with pytest.raises(
            GameLifecycleError, match="Rule mortal wound destruction evidence is missing"
        ):
            apply_unit_move_completed_mortal_wound_feel_no_pain_decision(
                state=s.state, result=result, decisions=continuation
            )
        assert continuation.to_payload() == continuation_before

    assert s.state.decision_request_count == request_count_before
    assert s.state.private_rng_seed == seed_before
    assert _unit_wounds(s.session, "foe:crossed") == (3, 3, 3)
    assert decisions.event_log.records == events_before
    assert decisions.queue.pending_requests == pending_before
    assert decisions.to_payload() == controller_before
    assert s.session.to_persistence_payload() == persisted_before


@pytest.mark.parametrize("extinct", [False, True], ids=("survivors", "extinction"))
def test_crossing_continues_after_the_only_crossed_model_dies(extinct: bool) -> None:
    s = _casualty_scene(extinct=extinct, rng_seed_label="crossing-casualty-0")
    initial = s.session.lifecycle.to_payload()
    pending = request(
        _submit_crossing_path(s, dx=12),
        SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE,
    )
    assert isinstance(pending.payload, dict)
    assert pending.payload["available_target_unit_instance_ids"] == ["foe:crossed", "foe:second"]
    assert pending.payload["roll_count"] == 6
    model_ids = s.units["foe:crossed"].own_model_ids()
    status = _choose_crossed(s, pending)
    if extinct:
        for index, model_id in enumerate(model_ids[:2]):
            request(status, SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE)
            status = _allocate_crossing(s.session, model_id, f"crossing:allocate-extinct:{index}")
        assert _unit_wounds(s.session, "foe:crossed") == (0, 0, 0)
    else:
        request(status, SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE)
        status = _allocate_crossing(s.session, model_ids[0], "crossing:allocate-first")
        request(status, SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE)
        assert _unit_wounds(s.session, "foe:crossed") == (0, 3, 3)

        stored = s.session.to_persistence_payload()
        restored = LocalGameSession.from_persistence_payload(json.loads(json.dumps(stored)))
        assert restored.to_persistence_payload() == stored
        for session in (s.session, restored):
            _allocate_crossing(session, model_ids[1], "crossing:allocate-after-casualty")
        assert restored.to_persistence_payload() == s.session.to_persistence_payload()
        assert _unit_wounds(restored, "foe:crossed") == (0, 2, 3)

    assert _unit_wounds(s.session, "foe:second") == (3, 3, 3)
    assert _unit_wounds(s.session, "foe:miss") == (3, 3, 3)
    rolls = _crossing_rolls(s)
    assert len(rolls) == 6
    keys: list[str] = []
    for event in rolls:
        assert isinstance(event.payload, dict)
        assert event.payload["target_unit_instance_id"] == "foe:crossed"
        key = event.payload["effect_key"]
        assert isinstance(key, str)
        keys.append(key)
    assert len(set(keys)) == 6
    lost_wounds = 0
    for event in s.session.lifecycle.decision_controller.event_log.records:
        if event.event_type != UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT:
            continue
        assert isinstance(event.payload, dict)
        assert event.payload["target_unit_instance_id"] == "foe:crossed"
        application = event.payload["mortal_application"]
        assert isinstance(application, dict)
        lost = application["remaining_mortal_wounds_lost"]
        assert type(lost) is int
        lost_wounds += lost
    assert (lost_wounds > 0) is extinct
    artifact = ReplayArtifact.capture(
        artifact_id="crossing:casualty-replay",
        initial_lifecycle_payload=initial,
        final_lifecycle=s.session.lifecycle,
    )
    replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
    assert replay.reproduced_exactly, replay.to_payload()


@cache
def _demise_crossing_definitions() -> Section02Definitions:
    definitions = _crossing_definitions()
    crossing = definitions.package
    demise = build_canonical_catalog_package(
        package_id=catalog_package_id(),
        catalog_version=catalog_version(),
        source_artifacts=bloodthirster_bridge_artifacts(),
    )
    catalog = crossing.army_catalog
    (detachment,) = catalog.detachments
    catalog = replace(
        catalog,
        datasheets=(*catalog.datasheets, *demise.army_catalog.datasheets),
        wargear=(*catalog.wargear, *demise.army_catalog.wargear),
        detachments=(
            replace(detachment, unit_datasheet_ids=(*detachment.unit_datasheet_ids, "000002582")),
        ),
    )
    return replace(
        definitions,
        package=replace(
            crossing,
            army_catalog=catalog,
            model_geometries=(*crossing.model_geometries, *demise.model_geometries),
        ),
    )


def _demise_crossing_scene(seed: int) -> Scene:
    definitions = _demise_crossing_definitions()
    s = scene(
        definitions,
        (selection(definitions, "000001127", "mover"),),
        (selection(definitions, "000002582", "crossed"),),
        seed="crossing-destruction",
        rng_seed_label=f"crossing-destruction-{seed}",
    )
    locate(s, "own:mover", tuple(Pose.at(8, y) for y in (10, 12.2, 14.4)))
    locate(s, "foe:crossed", (Pose.at(13, 12.2),))
    for unit_id in ("own:mover", "foe:crossed"):
        unit = s.units[unit_id]
        replace_unit(
            s.state,
            replace(
                unit,
                own_models=tuple(replace(model, wounds_remaining=1) for model in unit.own_models),
            ),
        )
    anchor(s)
    return s


@pytest.mark.parametrize(("explodes", "seed"), [(False, 0), (True, 27)], ids=("miss", "explosion"))
def test_crossing_routes_mandatory_destruction_before_the_next_effect(
    explodes: bool, seed: int
) -> None:
    s = _demise_crossing_scene(seed)
    initial = s.session.lifecycle.to_payload()
    pending = request(
        _submit_crossing_path(s, dx=11),
        SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE,
    )
    status = _choose_crossed(s, pending)
    (target_model_id,) = s.units["foe:crossed"].own_model_ids()
    mover_ids = s.units["own:mover"].own_model_ids()
    if explodes:
        pending = request(status, SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE)
        assert pending.actor_id == "owner"
        source = mortal_wound_resolution_source_context(pending)
        assert isinstance(source, dict)
        assert source["source_kind"] == RULE_MODEL_DESTRUCTION_DEADLY_DEMISE_SOURCE_KIND
        assert _unit_wounds(s.session, "foe:crossed") == (0,)
        battlefield = s.state.battlefield_state
        assert battlefield is not None
        assert target_model_id in battlefield.placed_model_ids()
        assert len(_crossing_rolls(s)) == 1
        saved = s.session.to_persistence_payload()
        restored = LocalGameSession.from_persistence_payload(json.loads(json.dumps(saved)))
        assert restored.to_persistence_payload() == saved
        for session in (s.session, restored):
            allocation = session.lifecycle.pending_decision_request()
            for index, model_id in enumerate(mover_ids[:2]):
                assert allocation is not None
                assert allocation.decision_type == SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE
                assert allocation.actor_id == "owner"
                status = session.submit_option(
                    request_id=allocation.request_id,
                    option_id=model_id,
                    result_id=f"crossing:demise:{index}",
                )
                allocation = status.decision_request
            assert allocation is None or allocation.decision_type != (
                SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE
            )
        assert restored.to_persistence_payload() == s.session.to_persistence_payload()

    events = s.session.lifecycle.decision_controller.event_log.records
    trigger_dice = [
        event
        for event in events
        if event.event_type == "dice_rolled"
        and isinstance(event.payload, dict)
        and DiceRollResult.from_payload(cast(DiceRollResultPayload, event.payload)).spec.roll_type
        == "destruction_reaction.deadly_demise.trigger"
    ]
    (trigger_die,) = trigger_dice
    (reaction,) = (
        event
        for event in events
        if event.event_type == "destruction_reaction_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("model_instance_id") == target_model_id
    )
    assert isinstance(reaction.payload, dict)
    assert reaction.payload["resolution_kind"] == "mandatory"
    detail = reaction.payload["deadly_demise"]
    assert isinstance(detail, dict)
    assert detail["triggered"] is explodes
    assert detail["affected_target_unit_ids"] == (["own:mover"] if explodes else [])
    (removal,) = (
        event
        for event in events
        if event.event_type == "model_destroyed"
        and isinstance(event.payload, dict)
        and event.payload.get("model_instance_id") == target_model_id
    )
    rolls = _crossing_rolls(s)
    assert len(rolls) == 3
    assert (
        events.index(rolls[0])
        < events.index(trigger_die)
        < events.index(reaction)
        < events.index(removal)
        < events.index(rolls[1])
    )
    assert _unit_wounds(s.session, "foe:crossed") == (0,)
    assert _unit_wounds(s.session, "own:mover") == ((0, 0, 0) if explodes else (1, 1, 1))
    if explodes:
        mover_removals = [
            event
            for event in events[: events.index(rolls[1])]
            if event.event_type == "model_destroyed"
            and isinstance(event.payload, dict)
            and event.payload.get("model_instance_id") in mover_ids
        ]
        assert len(mover_removals) == len(mover_ids)
    crossing_wounds = [
        event
        for event in events
        if event.event_type == UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT
    ]
    lethal, excess = crossing_wounds
    assert events.index(removal) < events.index(lethal) < events.index(excess)
    assert isinstance(excess.payload, dict)
    application = excess.payload["mortal_application"]
    assert isinstance(application, dict)
    assert application["remaining_mortal_wounds_lost"] == 1

    artifact = ReplayArtifact.capture(
        artifact_id="crossing:destruction-replay",
        initial_lifecycle_payload=initial,
        final_lifecycle=s.session.lifecycle,
    )
    replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("overflight", [False, True], ids=("ground-under", "flight-over"))
def test_crossing_respects_supported_elevated_enemy(overflight: bool) -> None:
    d = _crossing_definitions()
    sheet = "000001127"
    display = TerrainDisplayGeometry.axis_aligned_rectangle(
        center_x_inches=15,
        center_y_inches=12.3,
        width_inches=5,
        depth_inches=9,
        display_template_id=None,
    )
    feature = TerrainFeatureDefinition(
        "crossing:floor",
        TerrainFeatureKind.SEALED_BUILDINGS,
        15,
        12.3,
        5,
        9,
        display.footprint_polygon,
        display,
        floors=(TerrainFloorDefinition("floor", 15, 12.3, 6.4, 5, 9, 0.1),),
        classification=TerrainAreaClassification.DENSE,
    )
    s = scene(
        d,
        (selection(d, sheet, "mover"),),
        (selection(d, sheet, "crossed"),),
        terrain_features=(feature,),
        seed="crossing:floor",
    )
    locate(s, "own:mover", tuple(Pose.at(10, y) for y in (10, 12.3, 14.6)))
    locate(s, "foe:crossed", tuple(Pose.at(15, y, 6.5) for y in (10, 12.3, 14.6)))
    anchor(s)
    status = _submit_crossing_path(
        s, dx=10, fly=overflight, transit_height=10 if overflight else None
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    events = s.session.lifecycle.decision_controller.event_log.records
    assert any(event.event_type == "movement_activation_completed" for event in events)
    if overflight:
        pending = request(
            status, SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE
        )
        assert isinstance(pending.payload, dict)
        assert pending.payload["available_target_unit_instance_ids"] == ["foe:crossed"]
    else:
        assert not any(
            event.event_type == "catalog_unit_move_completed_mortal_wounds_target_requested"
            for event in events
        )
    assert not _crossing_rolls(s)


def test_crossing_clips_swept_footprint_to_height_at_the_same_parameter() -> None:
    start, end = Pose.at(0, 0), Pose.at(10, 0, 10)
    mover = Model("mover", start, CircularBase(0.5), ModelVolume(2))
    early = Model("early", Pose.at(2, 0, 6.5), CircularBase(0.5), ModelVolume(2))
    late = replace(early, pose=Pose.at(8, 0, 6.5))
    assert not moving_model_crosses_on_or_above(mover, start, end, early)
    assert not moving_model_crosses_on_or_above(mover, end, start, early)
    assert moving_model_crosses_on_or_above(mover, start, end, late)
    assert moving_model_crosses_on_or_above(mover, end, start, late)

    flat_target = replace(early, pose=Pose.at(2, 0))
    assert not moving_model_crosses_on_or_above(mover, Pose.at(0, 1), Pose.at(4, 1), flat_target)
    assert moving_model_crosses_on_or_above(mover, Pose.at(0, 0.99), Pose.at(4, 0.99), flat_target)
    corner = replace(flat_target, pose=Pose.at(0, 0), base=RectangularBase(2, 2))
    assert not moving_model_crosses_on_or_above(
        mover, Pose.at(1.45, 1.45), Pose.at(3, 1.45), corner
    )
    assert moving_model_crosses_on_or_above(mover, Pose.at(1.25, 1.3), Pose.at(3, 1.3), corner)


def _crossing_rolls(s: Scene) -> tuple[EventRecord, ...]:
    return tuple(
        event
        for event in s.session.lifecycle.decision_controller.event_log.records
        if event.event_type == UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_ROLLED_EVENT
    )


@pytest.mark.parametrize(
    ("example", "this_model", "roll_count", "threshold", "exclusions"),
    [
        ("Deff from Above", False, None, 4, ()),
        ("Lightning Assault", True, 6, 4, ("MONSTER", "VEHICLE")),
        ("Internal Grenade Racks", True, 6, 4, ()),
        ("Bomb Drop", True, 6, 3, ()),
        ("Death Sphere Bombardment", True, 6, 3, ()),
    ],
)
def test_crossing_rule_compatibility(
    example: str,
    this_model: bool,
    roll_count: int | None,
    threshold: int,
    exclusions: tuple[str, ...],
) -> None:
    template, configured = _crossing_variant(
        this_model=this_model, roll_count=roll_count, threshold=threshold, exclusions=exclusions
    )
    clause, tuned = template.clauses[0], configured.clauses[0]
    descriptor = move_crossing_rule(tuned)
    assert descriptor == MoveCrossingRule(False, this_model, exclusions, roll_count, threshold), (
        example
    )
    assert catalog_rule_ir_consumers_for_rule(configured)
    assert descriptor is not None
    assert descriptor.matches(
        action="normal_move", phase=BattlePhase.SHOOTING, mover="owner", turn_player="opponent"
    )
    passed_models = ("model-1", "model-2")
    assert descriptor.roll_models(passed_models) == (
        passed_models if roll_count is None else (None,) * roll_count
    )
    for action in ("ingress", "set_up", "advance", "fall_back"):
        assert not descriptor.matches(
            action=action, phase=BattlePhase.MOVEMENT, mover="owner", turn_player="owner"
        )
    native = move_crossing_rule(clause)
    assert native is not None
    assert not native.matches(
        action="normal_move", phase=BattlePhase.MOVEMENT, mover="owner", turn_player="opponent"
    )
    assert not native.matches(
        action="normal_move", phase=BattlePhase.SHOOTING, mover="owner", turn_player="owner"
    )
    assert tuned.trigger is not None
    trigger = parameter_payload(tuned.trigger.parameters)
    assert (
        move_crossing_rule(
            replace(
                tuned,
                trigger=replace(
                    tuned.trigger,
                    parameters=_crossing_parameters(
                        {
                            **trigger,
                            "actions": ("ingress",),
                        }
                    ),
                ),
            )
        )
        is None
    )


def _crossing_variant(
    *,
    this_model: bool,
    roll_count: int | None,
    threshold: int,
    exclusions: tuple[str, ...] = (),
) -> tuple[RuleIR, RuleIR]:
    source = faction_pack_rule_ir.datasheet_rule_ir_payload_by_source_row_id("000001127:3")
    assert source is not None
    template = RuleIR.from_payload(source)
    clause = template.clauses[0]
    assert clause.trigger is not None
    assert clause.target is not None
    effect = clause.effects[0]
    trigger = parameter_payload(clause.trigger.parameters)
    target = parameter_payload(clause.target.parameters)
    effect_parameters = parameter_payload(effect.parameters)
    trigger.update(phase="any", subject="this_model" if this_model else "this_unit")
    if exclusions:
        target.update(excluded_keywords=exclusions)
    effect_parameters.update(
        roll_count=roll_count or 1,
        roll_count_scope="fixed" if roll_count else "each_model_in_this_unit",
        success_threshold=threshold,
    )
    tuned = replace(
        clause,
        trigger=replace(clause.trigger, parameters=_crossing_parameters(trigger)),
        target=replace(clause.target, parameters=_crossing_parameters(target)),
        effects=(replace(effect, parameters=_crossing_parameters(effect_parameters)),),
    )
    return template, replace(template, clauses=(tuned,))


def test_aircraft_ingress_does_not_invoke_normal_move_crossing(
    section23_definitions: Section02Definitions,
) -> None:
    # Attach a 6D6/3+ test descriptor to the existing Section 23 Aircraft fixture.
    # No Legends datasheet is introduced into the game catalog.
    _, rule = _crossing_variant(this_model=True, roll_count=6, threshold=3)
    source = next(
        ability
        for ability in _crossing_definitions()
        .package.army_catalog.datasheet_by_id("000001127")
        .abilities
        if ability.ability_id == "000001127:slashing-dive"
    )
    ability = replace(source, rule_ir_payload=cast(CatalogJsonObject, rule.to_payload()))
    package = section23_definitions.package
    catalog = replace(
        package.army_catalog,
        datasheets=tuple(
            replace(sheet, abilities=(*sheet.abilities, ability))
            if sheet.datasheet_id == LORD
            else sheet
            for sheet in package.army_catalog.datasheets
        ),
    )
    records = catalog_ability_records_from_catalog(catalog)
    assert any(record.definition.ability_id == ability.ability_id for record in records)
    definitions = replace(section23_definitions, package=replace(package, army_catalog=catalog))
    fixture = reserve_scene(definitions, sheet=LORD)
    aircraft = with_unit_keywords(
        fixture.unit, keywords=(*fixture.unit.keywords, "AIRCRAFT", "FLY")
    )
    replace_unit(fixture.state, aircraft)
    session = fixture.session()
    pending = ingress_request(session, aircraft)
    status = submit_ingress(
        session, pending, aircraft, (Pose.at(2, 15),), result_id="crossing:ingress"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    assert fixture.state.phase_movement_history[-1].is_ingress
    records_after = session.lifecycle.decision_controller.event_log.records
    assert any(event.event_type == "reinforcement_unit_arrived" for event in records_after)
    assert not any(
        event.event_type
        in {
            "catalog_unit_move_completed_mortal_wounds_target_requested",
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_ROLLED_EVENT,
        }
        for event in records_after
    )


def _crossing_parameters(
    mapping: dict[str, RuleParameterValue],
) -> tuple[RuleParameter, ...]:
    return tuple(RuleParameter(key, value) for key, value in mapping.items())
