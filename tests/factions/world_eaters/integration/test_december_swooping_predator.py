"""Swooping Predator on the retained model, in a scoped Movement phase fixture.

The 127 mm height is an owner estimate. This does not admit the full winged card.
"""

import json
from dataclasses import replace
from functools import cache
from typing import cast

import pytest
from tests.support.faction_batch01 import Scene, anchor, locate, request, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tools.generate_berzerkers_development_catalog import (
    INTAKE_ID,
    INTAKE_VERSION,
    retained_source_rows,
)
from tools.generate_december_berzerkers_prince import HEIGHTS

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.catalog_rule_consumption import (
    SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE as OFFER,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_ir_consumers_for_rule,
)
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.move_crossing_rule import move_crossing_rule
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.unit_move_completed_hooks import (
    UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT as RESOLVED,
)
from warhammer40k_core.engine.unit_move_completed_hooks import (
    UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_ROLLED_EVENT as ROLL,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)
from warhammer40k_core.rules.wahapedia_bridge import build_wahapedia_canonical_bridge_artifacts
from warhammer40k_core.rules.wahapedia_bridge_defaults import ModelHeightOverride

SLUG = "daemon-prince-of-khorne-with-wings"
PAGE = "faction-app:world-eaters:datasheet:" + SLUG
WINGS = "000002757"
PROFILE = WINGS + ":" + SLUG


@cache
def _bridge() -> CanonicalCatalogPackage:
    roster = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    prince = PlayerArmyListUnit(
        selection=UnitMusterSelection(SLUG, WINGS, (ModelProfileSelection(PROFILE, 1),)),
        declared_points=170,
    )
    rows = retained_source_rows(
        replace(
            roster,
            units=(prince,),
            declared_total_points=170,
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            warlord_selection=None,
        )
    )
    height = json.loads(HEIGHTS.read_bytes())["profiles"][PROFILE]["height_mm"]
    assert height == 127
    override = ModelHeightOverride(
        datasheet_id=WINGS,
        model_name="daemon prince of khorne with wings",
        height=height,
        height_units=GeometrySourceUnits.MILLIMETERS,
        height_source_id="world-eaters:2026-12:height:" + PROFILE,
        height_document_reference=HEIGHTS.as_posix(),
        reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
        evidence_kind=GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE,
    )
    return build_canonical_catalog_report(
        package_id=INTAKE_ID,
        catalog_version=INTAKE_VERSION,
        source_artifacts=build_wahapedia_canonical_bridge_artifacts(
            source_artifacts=rows,
            bridge_package_id=INTAKE_ID,
            datasheet_ids=rows.datasheet_ids,
            height_overrides=(override,),
        ),
    ).require_success()


@cache
def _definitions() -> Section02Definitions:
    package = _bridge()
    catalog = december.bindings_from_source_package(prices.faction_package()).bind_catalog(
        package.army_catalog
    )
    faction = replace(catalog.factions[0], faction_id="world-eaters")
    det = DetachmentDefinition(
        canonical_detachment_id="berzerker-warband",
        detachment_id="berzerker-warband",
        name="Berzerker Warband",
        faction_id=faction.faction_id,
        detachment_point_cost=2,
        unit_datasheet_ids=(WINGS,),
        force_disposition_ids=("take-and-hold", "purge-the-foe"),
        source_ids=("fixture:scoped-winged-prince",),
    )
    catalog = replace(catalog, factions=(faction,), detachments=(det,))
    return Section02Definitions(replace(package, army_catalog=catalog), 0.0)


def test_exact_december_move_window() -> None:
    page = next(p for p in prices.source_audit().observations if p.source_id == PAGE)
    assert page.app_version == "1008"
    assert page.capture_sha256 == "9b2c8c8730a73badd0079dc31c055399072fa28ab9b9577b2233aea4a021a843"
    (cost,) = (
        u
        for u in prices.source_package().faction_by_id("world-eaters").units
        if u.record_id == "units-" + SLUG
    )
    assert tuple(b.rows[0].points for b in cost.cost_brackets) == (170,)
    (geometry,) = _bridge().model_geometries
    assert geometry.model_profile_id == PROFILE
    (base,) = (
        e for e in geometry.evidence if e.measurement_kind is GeometryMeasurementKind.FOOTPRINT
    )
    assert base.evidence_kind is GeometryEvidenceKind.OFFICIAL_BASE_SIZE
    assert dict(base.source_dimensions) == {"diameter": 60}
    (height,) = (
        e for e in geometry.evidence if e.measurement_kind is GeometryMeasurementKind.HEIGHT
    )
    assert height.reviewer_status is GeometryReviewStatus.PROVISIONAL_ESTIMATE
    assert height.evidence_kind is GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE
    assert geometry.height.height_inches == 127 / 25.4
    old = _bridge().army_catalog.datasheet_by_id(WINGS)
    new = _definitions().package.army_catalog.datasheet_by_id(WINGS)
    prior = next(a for a in old.abilities if a.ability_id == WINGS + ":swooping-predator")
    ability = next(a for a in new.abilities if a.ability_id == prior.ability_id)
    assert ability.source_id == PAGE
    assert ability.effect_description in page.operative_text
    assert "Normal or Advance move" in prior.effect_description
    assert (
        prior.effect_description.replace("Normal or Advance move", "Normal move")
        == ability.effect_description
    )
    terror = december.bindings_from_source_package(prices.faction_package()).bloodied_terror
    replacements = {prior.ability_id: ability, terror.ability_id: terror}
    assert new == replace(
        old, abilities=tuple(replacements.get(a.ability_id, a) for a in old.abilities)
    )
    rule = RuleIR.from_payload(cast(RuleIRPayload, ability.rule_ir_payload))
    assert catalog_rule_ir_consumers_for_rule(rule) == (
        "catalog-ir:unit-move-completed-mortal-wounds",
    )
    (clause,) = rule.clauses
    crossing = move_crossing_rule(clause)
    assert crossing is not None
    assert crossing.fixed_roll_count == 6
    assert crossing.success_threshold == 4
    assert crossing.this_model
    assert not crossing.excluded_keywords
    assert crossing.matches(
        action="normal_move", phase=BattlePhase.SHOOTING, mover="a", turn_player="b"
    )
    for action in ("advance", "fall_back", "charge", "set_up"):
        assert not crossing.matches(
            action=action, phase=BattlePhase.MOVEMENT, mover="a", turn_player="a"
        )


def _start() -> Scene:
    d = _definitions()
    s = scene(
        d,
        (selection(d, WINGS, "mover"),),
        tuple(selection(d, WINGS, name) for name in ("crossed", "miss")),
        seed="winged-prince-crossing",
        detachment_id_by_faction={"world-eaters": "berzerker-warband"},
    )
    locate(s, "own:mover", (Pose.at(10, 10),))
    locate(s, "foe:crossed", (Pose.at(15, 10),))
    locate(s, "foe:miss", (Pose.at(15, 21),))
    anchor(s)
    return s


def _move(s: Scene, action: str, end: int) -> LifecycleStatus:
    game = s.session
    step = request(game.advance_until_decision_or_terminal(), "select_movement_unit")
    step = request(
        game.submit_option(request_id=step.request_id, option_id="own:mover", result_id="unit"),
        "select_movement_action",
    )
    mode = MovementMode.FLY_TAKE_TO_SKIES.value
    option = next(
        o
        for o in step.options
        if isinstance(o.payload, dict)
        and o.payload.get("movement_phase_action") == action
        and o.payload.get("movement_mode") == mode
    )
    step = request(
        game.submit_option(
            request_id=step.request_id, option_id=option.option_id, result_id="action"
        ),
        "submit_movement_proposal",
    )
    proposal = MovementProposalRequest.from_decision_request_payload(step.payload)
    assert proposal.movement_phase_action is not None
    (mid,) = s.units["own:mover"].own_model_ids()
    witness = PathWitness.for_paths(((mid, (Pose.at(10, 10), Pose.at(end, 10))),))
    payload = MovementProposalPayload(
        step.request_id,
        proposal.proposal_kind,
        "own:mover",
        proposal.movement_phase_action,
        witness,
        movement_mode=mode,
    )
    return game.submit_parameterized_payload(
        request_id=step.request_id,
        payload=validate_json_value(payload.to_payload()),
        result_id="move",
    )


@pytest.mark.parametrize(("action", "end"), [("normal_move", 6), ("advance", 20)])
def test_no_offer_after_non_crossing_or_advance(action: str, end: int) -> None:
    s = _start()
    status = _move(s, action, end)
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    assert status.decision_request is None or status.decision_request.decision_type != OFFER
    records = s.session.lifecycle.decision_controller.event_log.records
    assert any(e.event_type == "movement_activation_completed" for e in records)
    assert not any(e.event_type in (ROLL, RESOLVED) for e in records)


def test_normal_move_over_monster_optional_six_dice() -> None:
    s = _start()
    initial = s.session.lifecycle.to_payload()
    pending = request(_move(s, "normal_move", 20), OFFER)
    assert pending.actor_id == "owner"
    assert isinstance(pending.payload, dict)
    assert pending.payload["source_rule_id"] == PAGE
    assert pending.payload["roll_count"] == 6
    assert pending.payload["available_target_unit_instance_ids"] == ["foe:crossed"]
    decline, accept = pending.options
    assert not any(
        e.event_type == ROLL for e in s.session.lifecycle.decision_controller.event_log.records
    )
    saved = s.session.to_persistence_payload()
    for use, choice in ((False, decline), (True, accept)):
        game = LocalGameSession.from_persistence_payload(saved)
        assert game.lifecycle.pending_decision_request() == pending
        with pytest.raises(DecisionError, match="option_id"):
            game.submit_option(
                request_id=pending.request_id, option_id="foe:miss", result_id="illegal"
            )
        assert game.lifecycle.pending_decision_request() == pending
        status = game.submit_option(
            request_id=pending.request_id, option_id=choice.option_id, result_id="choose"
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
        totals: list[int] = []
        wounds = 0
        for event in game.lifecycle.decision_controller.event_log.records:
            if event.event_type not in (ROLL, RESOLVED):
                continue
            assert isinstance(event.payload, dict)
            assert event.payload["target_unit_instance_id"] == "foe:crossed"
            if event.event_type == ROLL:
                assert event.payload["roll_threshold"] == 4
                roll = event.payload["trigger_roll"]
                assert isinstance(roll, dict)
                total = roll["current_total"]
                assert type(total) is int
                totals.append(total)
            else:
                assert event.payload["mortal_wounds"] == 1
                wounds += 1
        assert len(totals) == (6 if use else 0)
        assert wounds == sum(n >= 4 for n in totals)
        assert totals == ([2, 4, 2, 5, 5, 5] if use else [])
        state = game.lifecycle.state
        assert state is not None
        foe = state.army_definition_for_player("opponent")
        assert foe is not None
        for uid, damage in (("foe:crossed", wounds), ("foe:miss", 0)):
            (model,) = foe.unit_by_id(uid).own_models
            assert model.starting_wounds is not None
            assert model.wounds_remaining == model.starting_wounds - damage
        artifact = ReplayArtifact.capture(
            artifact_id="swooping:replay",
            initial_lifecycle_payload=initial,
            final_lifecycle=game.lifecycle,
        )
        replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
        assert replay.reproduced_exactly, replay.to_payload()
        restored = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
        for viewer in ("owner", "opponent"):
            assert restored.view(viewer_player_id=viewer) == game.view(viewer_player_id=viewer)
