"""Two Command choices, the same Havoc, and the same physical target."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from tests.d06_embark_helpers import default_choice
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.reactive_stock import config, poses, stock_control
from tests.support.section04_fixtures import body, choose, declare_shooting, pending, weapon_rows
from tests.support.section12_fixtures import begin, events
from tests.support.selected_target_defence import A, B
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListProvenance,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mfm_source import MfmDetachmentRecord
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import shadow_legion_allies_v1008


def _scenario(name: str, *, firebrand: bool = False) -> tuple[GameConfig, str]:
    raw = (Path(__file__).parents[3] / "data" / "command-targets-v1008.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "2b2085200304e14eb296d21e8a5e69d091bb299aff1c0c8dce29da684ce90db4"
    )
    (entry,) = [item for item in json.loads(raw)["rows"] if item["mfm"]["detachment_id"] == name]
    source = "40k-app:v1008:" + str(entry["owner"])
    d = MfmDetachmentRecord.from_payload(entry["mfm"])
    faction = "chaos-space-marines"
    cat, _, prices = stock_control()
    assert d.force_disposition_ids is not None
    (disp,) = d.force_disposition_ids
    original = config("devotees-of-destruction", "p09-command", second_enemy=True)
    army, opponent = original.army_muster_requests
    leader = army.warlord_selection
    assert leader is not None
    units = tuple(
        PlayerArmyListUnit(unit, cost)
        for unit, cost in zip(army.unit_selections, (125, 95), strict=True)
    )
    geometries = original.model_geometries
    if firebrand:
        allies = shadow_legion_allies_v1008.assemblies().allies
        (caster,) = (x for x in allies if x.cost.unit_id == "cultist-firebrand")
        assert caster.cost.leader_allowance is not None
        # Keep the complete Leader target set even though the Firebrand fights alone.
        links = caster.cost.leader_allowance.allowed_bodyguard_unit_ids
        extra = (caster, *(x for x in allies if x.cost.unit_id in links))
        cat = replace(
            cat,
            datasheets=(*cat.datasheets, *(x.sheet for x in extra)),
            wargear=(*cat.wargear, *(w for x in extra for w in x.wargear)),
            model_keyword_assignments=(
                *cat.model_keyword_assignments,
                *(a for x in extra for a in x.assignments),
            ),
        )
        assert geometries is not None
        geometries = (*geometries, *caster.geometry)
        (profile,) = caster.sheet.composition
        selection = UnitMusterSelection(
            "target",
            caster.sheet.datasheet_id,
            (ModelProfileSelection(profile.model_profile_id, 1),),
        )
        units = (PlayerArmyListUnit(selection, 45), units[1])
    det = DetachmentDefinition(
        detachment_id=name,
        name=d.name,
        faction_id=faction,
        canonical_detachment_id=name,
        detachment_point_cost=d.detachment_point_cost,
        force_disposition_ids=d.force_disposition_ids,
        source_ids=(d.source_id,),
        rule_source_ids=(source,),
        unit_datasheet_ids=tuple(u.selection.datasheet_id for u in units),
    )
    catalog = replace(cat, detachments=(*cat.detachments, det))
    ledger = replace(
        prices,
        factions=tuple(
            replace(x, detachments=(*x.detachments, d)) if x.faction_id == faction else x
            for x in prices.factions
        ),
    )
    roster = PlayerArmyList(
        name,
        name,
        faction,
        DetachmentSelection(faction, (name,)),
        disp,
        BattleSize.STRIKE_FORCE,
        140 if firebrand else 220,
        units,
        PlayerArmyListProvenance("private-p09", "40k.app", "1008", prices.source_package_id),
        warlord_selection=leader,
    )
    request = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        points_source_package=None if firebrand else ledger,
        army_id=army.army_id,
        player_id=A,
    )
    assert request.roster_legality_required
    assert opponent.roster_legality_required
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{disp}-vs-priority-assets-layout-3",
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id=disp,
        defender_force_disposition_id="priority-assets",
    )
    return replace(
        original,
        army_catalog=catalog,
        model_geometries=geometries,
        army_muster_requests=(request, opponent),
        mission_setup=mission,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
    ), source


def _until(session: LocalGameSession, step: str) -> None:
    for _ in range(50):
        request = pending(session)
        if request.decision_type == step:
            return
        default_choice(session, request)
    raise AssertionError(step)


def _fire(
    session: LocalGameSession, attacker: str, enemy: str, source: str, eligible: bool
) -> LocalGameSession:
    _until(session, "select_shooting_unit")
    choose(session, pending(session), attacker)
    _until(session, "select_shooting_type")
    choose(session, pending(session), "normal")
    request = pending(session)
    (profile,) = [
        row
        for row in weapon_rows(request)
        if row["weapon_profile_id"] == "csm-v1008:havocs:plasma-gun:standard"
    ]
    declare_shooting(session, request, [profile], [enemy])
    seen: list[str] = []
    for _ in range(80):
        if events(session, "attack_sequence_completed"):
            break
        request = pending(session)
        permission = (
            body(request).get("permission")
            if request.decision_type == "select_dice_reroll"
            else None
        )
        if isinstance(permission, dict) and permission["source_id"] == source:
            assert eligible
            assert request.actor_id == A
            assert body(request)["roll_type"] == "attack_sequence.hit"
            assert [o.option_id for o in request.options] == ["decline", "reroll:0"]
            session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
            assert pending(session) == request
            choice = "decline" if seen else "reroll:0"
            choose(session, request, choice)
            seen.append(choice)
        else:
            default_choice(session, request)
    else:
        raise AssertionError("Havoc attack did not finish")
    assert len([s for s in events(session, "attack_sequence_step") if s["step"] == "hit"]) == 2
    assert seen == (["reroll:0", "decline"] if eligible else [])
    return session


def _start(
    cfg: GameConfig, *, firebrand: bool = False
) -> tuple[LocalGameSession, dict[str, UnitInstance]]:
    positions = poses("devotees-of-destruction", 6, second_enemy=True)
    # The reactive-movement fixture normally starts the second enemy in engagement.
    positions["enemy2"] = (Pose.at(30, 3),)
    if firebrand:
        positions["target"] = positions["target"][:1]
    life, units = fight_lifecycle(
        game_id=cfg.game_id,
        alpha_unit_ids=("target", "warlord"),
        enemy_unit_ids=("enemy", "enemy2"),
        origins={},
        config=cfg,
        battle_phase=BattlePhase.COMMAND,
        poses_by_unit_key=positions,
        turn_player_id=A,
        record_deployment=True,
    )
    return LocalGameSession(life), units


@pytest.mark.parametrize("name", ["renegade-warband", "veterans-of-the-long-war"])
def test_command_target_hit_rerolls(name: str) -> None:
    cfg, source = _scenario(name)
    session, units = _start(cfg)
    request = begin(session)
    assert request.decision_type == "select_faction_rule_command_phase_start_option"
    assert request.actor_id == A
    assert body(request)["source_rule_id"] == source
    assert {o.option_id for o in request.options} == {
        "target:" + units[t].unit_instance_id for t in ("enemy", "enemy2")
    }
    saved = session.to_persistence_payload()
    attacker = units["target"].unit_instance_id
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id="target:" + attacker,
            result_id="invalid-target",
        )
    assert session.to_persistence_payload() == saved
    for target in ("enemy", "enemy2"):
        branch = LocalGameSession.from_persistence_payload(saved)
        assert branch.to_persistence_payload() == saved
        choose(branch, request, "target:" + units[target].unit_instance_id)
        state = branch.lifecycle.state
        assert state is not None
        (effect,) = [x for x in state.persisting_effects if x.source_rule_id == source]
        assert effect.target_unit_instance_ids == (units[target].unit_instance_id,)
        for player, phase, expected in (
            (B, BattlePhaseKind.COMMAND, False),
            (A, BattlePhaseKind.MOVEMENT, False),
            (A, BattlePhaseKind.COMMAND, True),
        ):
            assert (
                effect.expires_at(
                    EffectExpirationBoundary.phase_start(
                        battle_round=2, player_id=player, phase=phase
                    )
                )
                == expected
            )
        branch = _fire(branch, attacker, units["enemy"].unit_instance_id, source, target == "enemy")
        final = branch.to_persistence_payload()
        assert isinstance(final, dict)
        assert LocalGameSession.from_persistence_payload(final).to_persistence_payload() == final
        result = ReplayRunner.from_payload(branch.replay_artifact(artifact_id=name + target)).run()
        assert result.reproduced_exactly
        assert result.final_event_log_hash == final["event_log_hash"]


@pytest.mark.parametrize("name", ["renegade-warband", "veterans-of-the-long-war"])
def test_damned_model_cannot_use_command_hit_reroll(name: str) -> None:
    cfg, source = _scenario(name, firebrand=True)
    session, units = _start(cfg, firebrand=True)
    target = units["enemy"].unit_instance_id
    choose(session, begin(session), "target:" + target)
    snap = session.to_persistence_payload()
    assert isinstance(snap, dict)
    restored = LocalGameSession.from_persistence_payload(snap)
    assert restored.to_persistence_payload() == snap
    state = restored.lifecycle.state
    bundle = runtime_content_bundle(restored.lifecycle)
    assert state is not None
    for key in ("target", "warlord"):
        unit = units[key]
        (model,) = unit.own_models
        assert model.is_alive
        assert "HERETIC ASTARTES" in model.faction_keywords
        assert ("DAMNED" in model.keywords) == (key == "target")
        context = AttackRerollPermissionContext(
            state,
            A,
            unit.unit_instance_id,
            model.model_instance_id,
            target,
            BattlePhase.SHOOTING,
            "attack_sequence.hit",
            "attack_sequence.hit",
        )
        grants = bundle.runtime_modifier_registry.attack_reroll_permission_contexts(context)
        assert [g.permission.mandatory for g in grants if g.permission.source_id == source] == (
            [] if key == "target" else [False]
        )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id=name + "-damned")).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == snap["event_log_hash"]
