"""Bounded Penumbral fixture with retained catalog models on a flat test battlefield."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import pytest

from tests.support.faction_batch01 import Scene, anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import body, pending, weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battle_formation_hooks import BattleFormationRequestContext
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.shadow_legion import (  # noqa: E501
    penumbral_puppetry_v1008 as puppetry,
)
from warhammer40k_core.engine.faction_rule_execution import default_faction_rule_ir_resolver
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.stealth import rules_unit_stealth_sources
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_cavalcade_2026_11,
    faction_detachments_2026_27,
    mfm_2026_12,
)

LOC = "000001120"
BLOODTHIRSTER = "000002582"
SHOOTER = "foe:shooter"
NEXT_SHOOTER = "foe:alternate"
FAR = "own:far"
BOUNDARY = "own:boundary"
NON_TZEENTCH = "own:khorne"


def _case(
    *, overlay: bool = True, targetless: bool = False, setup: bool = False, current: bool = False
) -> Scene:
    package = chaos_daemons_cavalcade_2026_11.catalog_package()
    catalog = package.army_catalog
    if current:
        catalog, geometry = mfm_2026_12.roster_catalog("cavalcade-shadow-bloodthirster")
        package = replace(package, army_catalog=catalog, model_geometries=geometry)
    definition = next(d for d in catalog.detachments if d.detachment_id == "cavalcade-of-chaos")
    shadow = next(
        row
        for row in faction_detachments_2026_27.detachment_rows()
        if row.detachment_id == "shadow-legion"
    )
    detachment = replace(
        definition,
        canonical_detachment_id=shadow.detachment_id,
        detachment_id=shadow.detachment_id,
        name=shadow.name,
        detachment_point_cost=shadow.detachment_point_cost,
        force_disposition_ids=("purge-the-foe", "take-and-hold"),
        source_ids=shadow.source_ids,
    )
    definitions = Section02Definitions(
        replace(package, army_catalog=replace(catalog, detachments=(detachment,))), 0.0
    )
    own: tuple[UnitMusterSelection, ...] = (selection(definitions, LOC, "far"),)
    if not targetless:
        own += (
            selection(definitions, LOC, "boundary"),
            selection(definitions, BLOODTHIRSTER, "khorne"),
        )
    s = scene(
        definitions,
        own,
        (selection(definitions, LOC, "shooter"), selection(definitions, LOC, "alternate")),
        phase=BattlePhase.SHOOTING,
        active="opponent",
        seed="december-penumbral",
        setup=setup,
        detachment_id_by_faction={"chaos-daemons": "shadow-legion"},
        rules_overlay_ids=(puppetry.RULES_OVERLAY_ID,) if overlay else (),
    )
    if setup:
        return s
    from tests.formation_setup_helpers import with_formations

    s = with_formations(s)
    locate(s, SHOOTER, (Pose.at(10, 10),))
    locate(s, NEXT_SHOOTER, (Pose.at(31, 24),))
    if targetless:
        locate(s, FAR, (Pose.at(54, 39),))
    else:
        locate(s, FAR, (Pose.at(26, 20),))
        locate(s, BOUNDARY, (Pose.at(28, 10),))
        x = 28 + (12 - _distance(s.state, SHOOTER, BOUNDARY))
        locate(s, BOUNDARY, (Pose.at(x, 10),))
        locate(s, NON_TZEENTCH, (Pose.at(18, 29),))
        assert _distance(s.state, SHOOTER, FAR) > 12
        assert _distance(s.state, SHOOTER, BOUNDARY) == 12
        assert _distance(s.state, SHOOTER, NON_TZEENTCH) > 12
    anchor(s)
    from tests.order130_helpers import session_from_casualty_checkpoint

    s.session = session_from_casualty_checkpoint(s.session.lifecycle)
    return s


def _distance(state: GameState, left: str, right: str) -> float:
    (a,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=left)
    (b,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=right)
    return a.range_to(b)


def _stealth(session: LocalGameSession, target: str) -> JsonValue:
    lifecycle = session.lifecycle
    state = lifecycle.state
    assert state is not None
    bundle = lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    return rules_unit_stealth_sources(
        state=state,
        target_unit_instance_id=target,
        runtime_modifier_registry=bundle.runtime_modifier_registry,
    )


def _exact_restore(session: LocalGameSession) -> LocalGameSession:
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    return restored


def _assert_replay(session: LocalGameSession, name: str) -> None:
    artifact = session.replay_artifact(artifact_id=name)
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly


def _advance_to_shooter(session: LocalGameSession, prefix: str) -> None:
    for index in range(32):
        request = begin(session)
        kind = request.decision_type
        if kind == "select_shooting_unit":
            return
        result_id = f"{prefix}:decline:{index}"
        if kind == "resolve_sequencing_order":
            choose(session, request.options[0].option_id, result_id=result_id)
        elif kind == "select_faction_rule_shooting_phase_start_option":
            option = next(o for o in request.options if o.option_id.endswith("_lethal_hits"))
            choose(session, option.option_id, result_id=result_id)
        elif kind == "select_psychic_attack_modifier_ignores":
            choose(session, "keep-all-modifiers", result_id=result_id)
        elif kind == "select_lethal_hit_wound":
            choose(session, "auto-wound", result_id=result_id)
        elif kind == "start_mission_action":
            choose(session, "continue_to_shooting", result_id=result_id)
        elif kind == "use_stratagem":
            choose(session, "decline_stratagem_window", result_id=result_id)
        elif kind == "resolve_reaction_window":
            choose(session, "decline", result_id=result_id)
        elif kind == "submit_stratagem_target_proposal":
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                payload=stratagem_decline_payload(),
                result_id=result_id,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status
        elif kind in (
            "select_resolve_target_unit",
            "select_attack_weapon_group",
            "select_attack_allocation_order",
            "select_damage_allocation_model",
        ):
            choose(session, request.options[0].option_id, result_id=result_id)
        else:
            raise AssertionError(request.to_payload())
    raise AssertionError("Shooting continuation exceeded the fixture bound.")


def test_v1008_retires_only_the_old_ranged_clause() -> None:
    predecessor = default_faction_rule_ir_resolver(puppetry.COVERAGE_ID)
    candidate = puppetry.resolve_rule_ir(puppetry.COVERAGE_ID)
    assert [clause.clause_id.rsplit(":", 1)[-1] for clause in candidate.clauses] == [
        "001",
        "003",
        "004",
        "005",
        "006",
        "007",
    ]
    assert candidate.clauses == predecessor.clauses[:1] + predecessor.clauses[2:]


def test_formation_materializes_melee_and_retires_ranged_only_for_overlay() -> None:
    for overlay in (False, True):
        s = _case(overlay=overlay, setup=True)
        lifecycle = s.session.lifecycle
        bundle = lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
        context = BattleFormationRequestContext(
            s.state, lifecycle.decision_controller, lifecycle.config
        )
        bundle.battle_formation_hook_registry.next_request_for(context)
        records = events(s.session, "generic_detachment_rule_effects_applied")
        effects = next(
            row["persisting_effects"]
            for row in records
            if row["coverage_descriptor_id"] == puppetry.COVERAGE_ID
        )
        assert isinstance(effects, list)
        suffixes: set[str] = set()
        for effect in effects:
            assert isinstance(effect, dict)
            payload = effect["effect_payload"]
            assert isinstance(payload, dict)
            clause_id = payload["clause_id"]
            assert isinstance(clause_id, str)
            suffixes.add(clause_id.rsplit(":", 1)[-1])
        assert suffixes == (
            {"001", "003", "004", "005", "006", "007"}
            if overlay
            else {"001", "002", "003", "004", "005", "006", "007"}
        )


@pytest.mark.parametrize(("current", "overlay"), [(False, True), (True, False), (True, True)])
def test_declare_and_shoot_far_target_through_native_cover_with_exact_restore_and_replay(
    current: bool, overlay: bool
) -> None:
    s = _case(current=current, overlay=overlay)
    session = s.session
    _advance_to_shooter(session, "start")
    assert _stealth(session, FAR) is None
    choose(session, SHOOTER, result_id="select-shooter")
    assert _stealth(session, FAR) is not None
    assert _stealth(session, BOUNDARY) is None
    assert _stealth(session, NON_TZEENTCH) is None
    assert _stealth(session, NEXT_SHOOTER) is None
    grants = events(session, "shooting_unit_selected_effect_granted")
    assert len(grants) == 1
    grant = grants[0]["persisting_effect"]
    assert isinstance(grant, dict)
    assert grant["target_unit_instance_ids"] == [FAR]
    assert grant["source_rule_id"] == puppetry.SOURCE_ID
    assert grant["owner_player_id"] == "owner"

    session = _exact_restore(session)
    assert _stealth(session, FAR) is not None
    choose(session, "normal", result_id="choose-normal")
    request = pending(session)
    assert request.decision_type == "submit_shooting_declaration"
    proposal = body(request)["proposal_request"]
    assert isinstance(proposal, dict)
    candidates = cast(list[dict[str, JsonValue]], proposal["target_candidates"])
    assert {FAR, BOUNDARY}.issubset(
        c["target_unit_instance_id"] for c in candidates if c["is_legal"]
    )
    rows = weapon_rows(request)
    row = next(r for r in rows if r["weapon_profile_id"] == f"{LOC}:bolt-of-change:witchfire")
    status = submit(session, [row], [FAR], "normal", result_id="declare-far-target")
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    pool = accepted_pools(session)[0]
    assert pool["target_unit_instance_id"] == FAR
    profile = pool["weapon_profile"]
    assert isinstance(profile, dict)
    keywords = profile["keywords"]
    assert isinstance(keywords, list)
    assert "Lethal Hits" in keywords
    assert _stealth(session, FAR) is not None
    session = _exact_restore(session)
    assert _stealth(session, FAR) is not None
    _advance_to_shooter(session, "accepted")
    assert _stealth(session, FAR) is None
    hit_steps = [e for e in events(session, "attack_sequence_step") if e["step"] == "hit"]
    assert len(hit_steps) == 9
    for step in hit_steps:
        hit = step["payload"]
        assert isinstance(hit, dict)
        assert hit["target_number"] == 3
        assert hit["modifier"] == 0
    choose(session, NEXT_SHOOTER, result_id="select-next-shooter")
    assert _stealth(session, FAR) is None
    _assert_replay(session, "penumbral-accept")


def test_declining_shooting_leaves_no_grant_and_replays() -> None:
    session = _case().session
    _advance_to_shooter(session, "start")
    choose(session, "complete_shooting_phase", result_id="decline-phase")
    assert not events(session, "shooting_unit_selected_effect_granted")
    assert _stealth(session, FAR) is None
    _assert_replay(_exact_restore(session), "penumbral-decline")


def test_selected_shooter_with_no_legal_declaration_expires_grant() -> None:
    session = _case(targetless=True).session
    _advance_to_shooter(session, "start")
    choose(session, SHOOTER, result_id="select-targetless-shooter")
    assert _stealth(session, FAR) is not None
    choose(session, "normal", result_id="targetless-normal")
    _advance_to_shooter(session, "targetless")
    assert events(session, "shooting_without_attacks_completed")
    assert _stealth(session, FAR) is None
    _assert_replay(_exact_restore(session), "penumbral-targetless")


def test_default_shooting_has_no_candidate_grant() -> None:
    session = _case(overlay=False).session
    _advance_to_shooter(session, "start")
    choose(session, SHOOTER, result_id="select-default-shooter")
    assert not events(session, "shooting_unit_selected_effect_granted")
    assert _stealth(session, FAR) is None
