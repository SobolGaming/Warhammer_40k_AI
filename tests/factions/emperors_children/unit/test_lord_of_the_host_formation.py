"""December Lord of the Host grants are personal. Unit eligibility uses all models."""

import json
from dataclasses import replace
from hashlib import sha256
from math import isclose

import pytest

from tests.deployment_submission_helpers import deployment_proposal_for_request
from tests.factions.emperors_children.court_spectacle_v995 import submit_standard_smoke_decision
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.weapon_ability_sources import weapon_ability_sources
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusterRequest,
    WarlordSelection,
    muster_army,
)
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldRuntimeState,
    BattlefieldScenario,
    ModelPlacement,
    PlacedArmy,
    UnitPlacement,
)
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_granted_ability_distance_inches,
    conditional_granted_ability_effects_for_unit,
)
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementRequest,
    DeploymentPlacementViolationCode,
    resolve_deployment_placement,
)
from warhammer40k_core.engine.deployment_ability_queries import (
    rules_unit_has_infiltrators,
    rules_unit_has_mixed_infiltrators,
)
from warhammer40k_core.engine.event_log import canonical_json, validate_json_value
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.list_validation import DetachmentSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.scout_abilities import scout_ability_instances_for_rules_unit
from warhammer40k_core.engine.weapon_abilities import lethal_hits_applies
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as december

PACK = "court-of-slaughter"
LORD = "lord-exultant"
RULE = (
    "gw-11e-emperors-children-lord-exultant-maulerfiend-chaos-spawn-datasheets-2026-08:"
    "datasheet:000004078:5"
)
INFRACTOR_SCOUT = (
    "data-package:core-v2:court-of-slaughter-anvanth-bridge:2026-08:"
    "Datasheets_abilities:000004080:1"
)


def _request(catalog: ArmyCatalog, *, tag: str, guard: str) -> ArmyMusterRequest:
    raw = december.roster_bytes(PACK)
    assert sha256(raw).hexdigest() == (
        "c500628faf24d5178f74b3b8e491747839f9704d824f7439f28d28a12d46510c"
    )
    base = player_army_list_from_json_bytes(raw)
    units = {u.selection.unit_selection_id: u for u in base.units}
    leader, bodyguard = units[LORD], units[guard]
    (assignment,) = (a for a in base.enhancement_assignments if a.target_unit_selection_id == LORD)
    (entry,) = (e for e in catalog.enhancements if e.enhancement_id == assignment.enhancement_id)
    assert assignment.enhancement_id == "000010654002"
    assert entry.points == 25
    assert leader.declared_points == 120
    bare = replace(leader, declared_points=leader.declared_points - entry.points)
    assert bare.declared_points == 95
    assert bodyguard.declared_points == {"infractors": 90, "tormentors": 85}[guard]
    (link,) = (a for a in base.attachment_declarations if a.source_unit_selection_id == LORD)
    army = replace(
        base,
        army_list_id=f"ec-host-{tag}",
        name="EC Battleline formation",
        detachment_selection=DetachmentSelection(
            faction_id="emperors-children", detachment_ids=("spectacle-of-slaughter",)
        ),
        force_disposition_id="disruption",
        declared_total_points=bare.declared_points + bodyguard.declared_points,
        units=(bare, bodyguard),
        warlord_selection=WarlordSelection(
            unit_selection_id=LORD,
            model_profile_id="000004078:lord-exultant",
            model_index=1,
            source_id=f"player-army-list:ec-host-{tag}:warlord",
        ),
        attachment_declarations=(replace(link, bodyguard_unit_selection_id=guard),),
        enhancement_assignments=(),
        dedicated_transport_manifests=(),
    )
    imported = player_army_list_from_json_bytes(json.dumps(army.to_payload()).encode())
    assert imported == army
    return army_muster_request_from_player_army_list(
        catalog=catalog, army_list=imported, player_id=f"player-{tag}", army_id=f"ec-{tag}"
    )


def _config() -> GameConfig:
    catalog, geometries = december.roster_catalog(PACK)
    first = _request(catalog, tag="a", guard="infractors")
    second = _request(catalog, tag="b", guard="tormentors")
    setup = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-disruption-vs-disruption-layout-3",
        attacker_player_id=first.player_id,
        defender_player_id=second.player_id,
        attacker_force_disposition_id=first.force_disposition_id,
        defender_force_disposition_id=second.force_disposition_id,
    )
    return GameConfig(
        game_id="ec-host-formation",
        private_rng_seed="c7" * 32,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            setup, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=(first, second),
        player_ids=(first.player_id, second.player_id),
        turn_order=(first.player_id, second.player_id),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=geometries,
        mission_setup=setup,
    )


def _assert_formation(session: LocalGameSession) -> None:
    state = session.lifecycle.state
    assert state is not None
    assert len(state.army_definitions) == 2
    config = session.lifecycle.config
    for tag, guard, enemy in (("a", "infractors", "b"), ("b", "tormentors", "a")):
        army = state.army_definition_for_player(f"player-{tag}")
        assert army is not None
        army.roster_legality_report.assert_legal()
        (formation,) = army.attached_units
        lead_id, guard_id = f"ec-{tag}:{LORD}", f"ec-{tag}:{guard}"
        view = rules_unit_view_by_id(state=state, unit_instance_id=lead_id)
        assert view.unit_instance_id == formation.attached_unit_instance_id
        assert view.owner_player_id == army.player_id
        assert {c.unit.unit_instance_id for c in view.rules_present_components} == {
            lead_id,
            guard_id,
        }
        (bearer,) = army.unit_by_id(lead_id).own_models
        assert bearer.is_alive
        assert bearer.model_instance_id in {
            model.model_instance_id for model in view.own_models if model.is_alive
        }
        guards = army.unit_by_id(guard_id).alive_own_models()
        assert len(guards) == 5
        assert all("BATTLELINE" in model.keywords for model in guards)
        for ability in ("scouts", "infiltrators"):
            (effect,) = conditional_granted_ability_effects_for_unit(
                state=state,
                rules_unit_instance_id=view.unit_instance_id,
                component_unit_instance_id=lead_id,
                ability=ability,
            )
            assert effect.source_rule_id == RULE
            assert effect.owner_player_id == army.player_id
            payload = effect.effect_payload
            assert isinstance(payload, dict)
            context = payload["context"]
            assert isinstance(context, dict)
            assert context["source_unit_instance_id"] == lead_id
            assert context["source_model_instance_id"] == bearer.model_instance_id
            if ability == "scouts":
                assert conditional_granted_ability_distance_inches(effect) == 6
            for unrelated in (guard_id, f"ec-{enemy}:{LORD}"):
                assert (
                    conditional_granted_ability_effects_for_unit(
                        state=state,
                        rules_unit_instance_id=view.unit_instance_id,
                        component_unit_instance_id=unrelated,
                        ability=ability,
                    )
                    == ()
                )
        can_infiltrate = guard == "tormentors"
        assert rules_unit_has_infiltrators(state=state, view=view) is can_infiltrate
        assert rules_unit_has_mixed_infiltrators(state=state, view=view) is (not can_infiltrate)
        scouts = scout_ability_instances_for_rules_unit(
            state=state, view=view, army_catalog=config.army_catalog
        )
        if can_infiltrate:
            assert scouts == ()
        else:
            assert len(scouts) == 6
            expected = {m.model_instance_id: INFRACTOR_SCOUT for m in guards}
            expected[bearer.model_instance_id] = RULE
            assert {s.model_instance_id: s.source_id for s in scouts} == expected
            assert all(s.distance_inches == 6 for s in scouts)


def _assert_lord_source() -> None:
    (record,) = (
        r
        for r in december.source_audit().observations
        if r.source_id == "faction-app:emperors-children:datasheet:lord-exultant"
    )
    assert record.app_version == "1008"
    assert record.source_observation_sha256 == (
        "f49e41ce35de7ef75943c6668d05a522801481651e747893b3bd7b6449a2f4df"
    )
    assert record.capture_sha256 == (
        "becf1ae6d7b60f7c0fe0fc2356dcc6cfa96323e89291d0adcd329987f80a9f9b"
    )


def test_lord_of_the_host_uses_every_model_at_deployment() -> None:
    _assert_lord_source()
    session = LocalGameSession()
    session.start(_config())
    for _ in range(8):
        status = session.advance_until_decision_or_terminal()
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        if request.decision_type in {"select_deployment_unit", "submit_deployment_placement"}:
            break
        assert request.decision_type in {"select_secondary_missions", "select_reserve_declaration"}
        result = submit_standard_smoke_decision(session, status, request)
        assert result.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }
    else:
        raise AssertionError("Deployment decision did not open")
    saved = canonical_json(session.to_persistence_payload())
    _assert_formation(session)
    assert canonical_json(session.to_persistence_payload()) == saved
    restored = LocalGameSession.from_persistence_payload(json.loads(saved))
    _assert_formation(restored)
    assert canonical_json(restored.to_persistence_payload()) == saved
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ec-host-setup")).run()
    assert replay.reproduced_exactly, replay.diagnostics

    _deploy_host_pair(restored)


def _deploy_host_pair(session: LocalGameSession) -> None:
    code = DeploymentPlacementViolationCode
    expected: dict[str, Pose] = {}
    for tag, guard in (("b", "tormentors"), ("a", "infractors")):
        root = f"attached-unit:ec-{tag}:{guard}"
        assert begin(session).actor_id == f"player-{tag}"
        request = choose(session, "deploy:" + root, result_id=f"select-{tag}")
        ctx = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
        state = session.lifecycle.state
        assert state is not None
        army = state.army_definition_for_player(f"player-{tag}")
        assert army is not None
        (lord,) = army.source_unit_by_id(f"ec-{tag}:{LORD}").own_models
        assert lord.base_size.diameter_mm == 40
        lead = lord.model_instance_id
        guards = army.source_unit_by_id(f"ec-{tag}:{guard}").own_models
        ids = [lead, *(m.model_instance_id for m in guards)]
        assert set(ids) == set(ctx.model_instance_ids)
        assert all(isclose(m.base_size.diameter_mm or 0, 32) for m in guards)
        saved = session.to_persistence_payload()
        for illegal in (True, False):
            # The attacker zone ends at x=8 on the lower half. Only the
            # Lord's 40 mm rim touches the eight-inch exclusion boundary.
            x, y = (16.8, 2.0) if tag == "b" else ((22.8, 56.0) if illegal else (2.0, 2.0))
            poses = {
                mid: Pose.at(x + 1.6 * (i % 3), y + 1.6 * (i // 3)) for i, mid in enumerate(ids)
            }
            if tag == "b" and illegal:
                poses[lead] = Pose.at(16 + 20 / 25.4, y)

            def pose_for(
                _index: int, _actor: str, mid: str, positions: dict[str, Pose] = poses
            ) -> Pose:
                return positions[mid]

            proposal = deployment_proposal_for_request(
                session.lifecycle,
                request=request,
                pose_factory=pose_for,
            )
            result = resolve_deployment_placement(
                state=state,
                ruleset_descriptor=session.lifecycle.config.ruleset_descriptor,
                request=ctx,
                proposal=proposal,
            )
            if illegal and tag == "b":
                (problem,) = result.violations
                assert problem.violation_code == code.INFILTRATORS_ENEMY_ZONE_DISTANCE
                assert problem.model_instance_id == lead
            elif illegal:
                assert {v.violation_code for v in result.violations} == {
                    code.DEPLOYMENT_ZONE_VIOLATION,
                    code.INFILTRATORS_KEYWORD_REQUIRED,
                }, result.violations
            else:
                assert result.is_valid, result.violations
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"place-{tag}-{illegal}",
                payload=validate_json_value(proposal.to_payload()),
            )
            if illegal:
                assert status.status_kind == LifecycleStatusKind.INVALID
                assert session.to_persistence_payload() == saved
                assert begin(session) == request
            else:
                assert status.status_kind not in {
                    LifecycleStatusKind.INVALID,
                    LifecycleStatusKind.UNSUPPORTED,
                }
                expected.update(poses)
    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    state = restored.lifecycle.state
    assert state is not None
    board = state.battlefield_state
    assert board is not None
    assert len(expected) == 12
    assert set(board.placed_model_ids()) == set(expected)
    for mid, pose in expected.items():
        assert board.model_placement_by_id(mid).pose == pose
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="ec-host-placement")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == 6
    assert isinstance(checkpoint, dict)
    assert replay.final_event_log_hash == checkpoint["event_log_hash"]


def _placed(army: ArmyDefinition, poses: dict[str, tuple[Pose, ...]]) -> PlacedArmy:
    placements: list[UnitPlacement] = []
    for unit in army.units:
        models = tuple(
            ModelPlacement(
                army_id=army.army_id,
                player_id=army.player_id,
                unit_instance_id=unit.unit_instance_id,
                model_instance_id=model.model_instance_id,
                pose=pose,
            )
            for model, pose in zip(unit.own_models, poses[unit.unit_instance_id], strict=True)
        )
        placements.append(
            UnitPlacement(
                army_id=army.army_id,
                player_id=army.player_id,
                unit_instance_id=unit.unit_instance_id,
                model_placements=models,
            )
        )
    return PlacedArmy(
        army_id=army.army_id, player_id=army.player_id, unit_placements=tuple(placements)
    )


def test_perfectionists_profiles_require_a_leading_lord() -> None:
    """Profile component only. No hit, critical or automatic wound is submitted."""
    _assert_lord_source()
    template = _config()
    first, _ = template.army_muster_requests
    second = _request(template.army_catalog, tag="b", guard="infractors")
    assert len(first.attachment_declarations) == len(second.attachment_declarations) == 1
    config = replace(
        template,
        army_muster_requests=(first, replace(second, attachment_declarations=())),
    )
    config = GameConfig.from_payload(config.to_payload())
    assert config.model_geometries is not None
    state = GameState.from_config(config)
    for request in config.army_muster_requests:
        army = muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        army.roster_legality_report.assert_legal()
        state.record_army_definition(army)
    mission = config.mission_setup
    assert mission is not None
    sides: list[PlacedArmy] = []
    for army in state.army_definitions:
        tag = army.player_id[-1]
        assert tag in ("a", "b")
        assert len(army.attached_units) == int(tag == "a")
        poses = ((5.0, 55.1), (5.0, 56.8), (5.0, 58.5), (3.0, 56.0), (3.0, 57.7))
        x = 7.0 if tag == "a" else mission.battlefield_width_inches - 7.0
        sides.append(
            _placed(
                army,
                {
                    f"ec-{tag}:{LORD}": (Pose.at(x, 56.8),),
                    f"ec-{tag}:infractors": tuple(
                        Pose.at(u if tag == "a" else mission.battlefield_width_inches - u, v)
                        for u, v in poses
                    ),
                },
            )
        )
    board = BattlefieldRuntimeState(
        battlefield_id="ec-perfectionists",
        battlefield_width_inches=mission.battlefield_width_inches,
        battlefield_depth_inches=mission.battlefield_depth_inches,
        terrain_features=mission.terrain_features,
        placed_armies=tuple(sides),
    )
    BattlefieldScenario(
        armies=tuple(state.army_definitions), battlefield_state=board
    ).assert_all_mustered_models_placed()
    state.record_battlefield_state(board)
    gear = {g.wargear_id: g for g in config.army_catalog.wargear}
    frozen = state.to_payload()
    for current in (state, GameState.from_payload(frozen)):
        registry = build_runtime_content_bundle_for_armies(
            config=config, armies=tuple(current.army_definitions)
        ).runtime_modifier_registry
        assert (
            sum(
                binding.modifier_id == "catalog-ir:weapon-keyword-grant"
                for binding in registry.all_weapon_profile_bindings()
            )
            == 1
        )
        for tag, other in (("a", "b"), ("b", "a")):
            attached = tag == "a"
            own = current.army_definition_for_player(f"player-{tag}")
            assert own is not None
            leader_id = f"ec-{tag}:{LORD}"
            (leader,) = own.unit_by_id(leader_id).alive_own_models()
            assert leader.model_instance_id in board.placed_model_ids()
            enemy = rules_unit_view_by_id(state=current, unit_instance_id=f"ec-{other}:{LORD}")
            for key, sheet, melee in (
                (LORD, "000004078", "close-combat-weapon"),
                ("infractors", "000004080", "duelling-sabre"),
            ):
                uid = f"ec-{tag}:{key}"
                attacker = rules_unit_view_by_id(state=current, unit_instance_id=uid)
                assert attacker.is_attached_rules_unit is attached
                for phase, suffix in (
                    (BattlePhase.SHOOTING, "bolt-pistol"),
                    (BattlePhase.FIGHT, melee),
                ):
                    weapon = f"{sheet}:{suffix}"
                    model = next(
                        m for m in own.unit_by_id(uid).alive_own_models() if weapon in m.wargear_ids
                    )
                    assert model.model_instance_id in board.placed_model_ids()
                    (raw,) = gear[weapon].weapon_profiles
                    assert not lethal_hits_applies(raw, target_keywords=enemy.keywords)
                    context = WeaponProfileModifierContext(
                        state=current,
                        source_phase=phase,
                        attacking_unit_instance_id=attacker.unit_instance_id,
                        attacker_model_instance_id=model.model_instance_id,
                        target_unit_instance_id=enemy.unit_instance_id,
                        weapon_profile=raw,
                    )
                    modified = registry.modified_weapon_profile(context)
                    assert lethal_hits_applies(modified, target_keywords=enemy.keywords) is attached
                    added = tuple(
                        s
                        for s in weapon_ability_sources(modified)
                        if s not in weapon_ability_sources(raw)
                    )
                    if attached:
                        (grant,) = added
                        assert grant.source_instance_id == leader_id
                        assert grant.source_id.endswith(
                            "Datasheets_abilities:000004078:3:description:clause:001:"
                            "effect-000:weapon-keyword"
                        )
                    else:
                        assert added == ()
                    assert not lethal_hits_applies(raw, target_keywords=enemy.keywords)
                    with pytest.raises(GameLifecycleError, match="is not in the rules unit"):
                        registry.modified_weapon_profile(
                            replace(
                                context,
                                attacker_model_instance_id=enemy.own_models[0].model_instance_id,
                            )
                        )
        assert current.to_payload() == frozen
