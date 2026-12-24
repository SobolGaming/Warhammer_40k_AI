"""December Great Unclean One on ordinary Tournament Companion catalogs."""

from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256
from math import hypot

import pytest

from tests.epic_challenge_helpers import epic_proposal, submit_epic
from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    before_deployment,
    formation_model_scene,
    formation_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import december_config
from tests.factions.chaos_daemons.movement import move_formation
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section04_fixtures import body, pending, weapon_rows
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import decline_moves, melee_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.weapon_profiles import WeaponKeyword
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.battlefield_state import ModelPlacement, UnitPlacement
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.event_log import EventRecord, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.army_rule import (
    unit_within_shadow_of_chaos,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.runtime_modifiers import UnitCharacteristicModifierContext
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

SHEET = "000001130"
PROFILE = f"{SHEET}:great-unclean-one"
PAGE = "faction-app:chaos-daemons:datasheet:great-unclean-one"


def _single(
    key: str, profile: str, points: int, gear: tuple[WargearSelection, ...] = ()
) -> PlayerArmyListUnit:
    return PlayerArmyListUnit(
        declared_points=points,
        selection=UnitMusterSelection(
            unit_selection_id=key,
            datasheet_id=profile.split(":")[0],
            model_profile_selections=(ModelProfileSelection(profile, 1),),
            wargear_selections=gear,
        ),
    )


def _config(
    *,
    gear: tuple[WargearSelection, ...] = (),
    count: int = 1,
    escorts: bool = False,
    fight: bool = False,
) -> GameConfig:
    base = december_config()
    alpha, beta = base.army_muster_requests
    original = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    assert original.warlord_selection is not None
    units = tuple(
        _single("guo" if not i else f"guo-{i + 1}", PROFILE, 255 if i < 2 else 270, gear)
        for i in range(count)
    )
    if escorts:
        units += (
            _single("near", "000001134:beasts-of-nurgle", 80),
            _single("far", "000001134:beasts-of-nurgle", 80),
            _single("caster", "000001462:changecaster", 60),
        )
    if fight:
        units += tuple(
            u for u in original.units if u.selection.unit_selection_id == "plaguebearers"
        )
    ours = replace(
        original,
        army_list_id="greater-daemon",
        provenance=replace(
            original.provenance, source_format="test-variant-of-december-monster-mash"
        ),
        detachment_selection=replace(alpha.detachment_selection, enhancement_ids=()),
        units=units,
        declared_total_points=sum(u.declared_points for u in units),
        warlord_selection=replace(
            original.warlord_selection,
            unit_selection_id="guo",
            model_profile_id=PROFILE,
            source_id="player-army-list:greater-daemon:warlord",
        ),
        enhancement_assignments=(),
        attachment_declarations=(),
    )
    cavalry = player_army_list_from_json_bytes(
        prices.roster_bytes("cavalcade-shadow-bloodthirster")
    )
    (keeper,) = (u for u in cavalry.units if u.selection.unit_selection_id == "belakor")
    enemies: tuple[PlayerArmyListUnit, ...] = (keeper,)
    if fight:
        enemies += (
            PlayerArmyListUnit(
                declared_points=90,
                selection=UnitMusterSelection(
                    unit_selection_id="claws",
                    datasheet_id="000001142",
                    model_profile_selections=(
                        ModelProfileSelection("000001142:alluress", 1),
                        ModelProfileSelection("000001142:daemonettes", 9),
                    ),
                ),
            ),
        )
    theirs = replace(
        cavalry,
        army_list_id="opponent",
        provenance=replace(cavalry.provenance, source_format="test-variant-of-cavalcade"),
        detachment_selection=replace(beta.detachment_selection, enhancement_ids=()),
        units=enemies,
        declared_total_points=sum(u.declared_points for u in enemies),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=base.army_catalog, army_list=roster, army_id=aid, player_id=pid
        )
        for roster, aid, pid in (
            (ours, "army-alpha", "player-a"),
            (theirs, "army-beta", "player-b"),
        )
    )
    return replace(base, army_muster_requests=requests)


@pytest.mark.parametrize(
    ("blade", "bell"), [(False, False), (True, False), (False, True), (True, True)]
)
def test_great_unclean_one_ordinary_loadout_and_price(blade: bool, bell: bool) -> None:
    options = (("plague-flail", "bileblade", blade), ("bilesword", "doomsday-bell", bell))
    gear = tuple(
        WargearSelection(f"{SHEET}:{slot}:replacement", PROFILE, (f"{SHEET}:{choice}",))
        for slot, choice, on in options
        if on
    )
    cfg = _config(gear=gear, count=3 if blade and bell else 1)
    req = cfg.army_muster_requests[0]
    army = muster_army(catalog=cfg.army_catalog, request=req, model_geometries=cfg.model_geometries)
    assert army.roster_legality_report.is_legal
    assert [p.points for p in req.unit_points] == ([255, 255, 270] if blade and bell else [255])
    sheet = cfg.army_catalog.datasheet_by_id(SHEET)
    assert sheet.source_ids == (PAGE,)
    assert sheet.model_profiles[0].base_size.diameter_mm == 130
    (damage,) = sheet.damaged_effects
    assert damage.source_id == PAGE + ":damaged"
    assert damage.modifier == -1
    assert [w for w in range(1, 21) if damage.applies_to_wounds(w)] == list(range(1, 8))
    for u in army.units:
        (model,) = u.own_models
        assert set(model.wargear_ids) == {
            f"{SHEET}:putrid-vomit",
            *(f"{SHEET}:{new if enabled else slot}" for slot, new, enabled in options),
        }


def test_greater_daemon_shadow_and_toughness_at_six_inches() -> None:
    cfg = _config(escorts=True)
    assert cfg.mission_setup is not None
    assert len(cfg.mission_setup.terrain_features) == 30
    xs = {"guo": 19.0, "near": 28.73, "far": 9.25, "caster": 14.0, "belakor": 36.0}
    y = 3.0
    profiles = {
        "guo": SHEET,
        "near": "000001134",
        "far": "000001134",
        "caster": "000001462",
        "belakor": "000001148",
    }
    for key, x in xs.items():
        diameter = (
            cfg.army_catalog.datasheet_by_id(profiles[key]).model_profiles[0].base_size.diameter_mm
        )
        assert diameter is not None
        radius = diameter / 50.8
        assert radius < min(x, y, 44 - x, 60 - y)
        for feature in cfg.mission_setup.terrain_features:
            dx = abs(x - feature.footprint_center_x_inches) - feature.footprint_width_inches / 2
            dy = abs(y - feature.footprint_center_y_inches) - feature.footprint_depth_inches / 2
            assert hypot(max(0, dx), max(0, dy)) > radius
    life, units = formation_scene(
        config=cfg,
        origins={key: Pose.at(x, y) for key, x in xs.items()},
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    reg = runtime_content_bundle(life).runtime_modifier_registry
    (source,) = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=units["guo"].unit_instance_id
    )
    for key, unit in units.items():
        (model,) = unit.own_models
        base = model.characteristic(Characteristic.TOUGHNESS).final
        adj = reg.modified_unit_characteristic(
            UnitCharacteristicModifierContext(
                state,
                unit.unit_instance_id,
                Characteristic.TOUGHNESS,
                base,
                base,
                model.model_instance_id,
            )
        )
        assert adj == base + int(key in {"guo", "near"}), key
        if key not in {"near", "far", "caster"}:
            continue
        (placed,) = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=unit.unit_instance_id
        )
        distance = source.range_to(placed)
        if key == "near":
            assert 5.98 < distance < 6
        elif key == "far":
            assert 6 < distance < 6.02
        else:
            assert 0 < distance < 6
        assert unit_within_shadow_of_chaos(
            state=state, player_id="player-a", unit_instance_id=unit.unit_instance_id
        ) is (key == "near"), key


def test_shadow_opponent_requires_formation_installation() -> None:
    life = before_deployment(_config(escorts=True))
    request = life.advance_until_decision_or_terminal().decision_request
    assert request is not None
    assert request.decision_type == "select_deployment_unit"
    original = life.to_payload()
    assert GameLifecycle.from_payload(original).to_payload() == original
    altered = life.to_payload()
    (grant,) = (
        event
        for event in altered["decisions"]["event_log"]
        if event["event_type"] == "generic_detachment_rule_effects_applied"
        and isinstance(event["payload"], dict)
        and event["payload"].get("execution_id")
        == "phase17f:phase17e:chaos-daemons:shadow-legion:rule"
    )
    # Preserve journal numbering and the entire installed inventory.
    grant["event_type"] = "unused"
    grant["payload"] = {}
    with pytest.raises(
        GameLifecycleError, match="Formation grant installation history missing or ambiguous"
    ):
        GameLifecycle.from_payload(altered)


GUO = "army-alpha:guo"
SOURCE = f"{GUO}:{PROFILE}:001"
BEARERS = "army-alpha:plaguebearers"
CLAWS = "army-beta:claws"
BELL = f"{SHEET}:doomsday-bell:standard"
SWEEP = f"{SHEET}:bilesword:sweep"


def _fight_scene(bell: bool) -> tuple[LocalGameSession, ModelPlacement]:
    gear = (
        (WargearSelection(f"{SHEET}:bilesword:replacement", PROFILE, (f"{SHEET}:doomsday-bell",)),)
        if bell
        else ()
    )
    cfg = _config(gear=gear, fight=True)
    poses = {
        "guo": (Pose.at(19, 57),),
        "belakor": (Pose.at(36, 57),),
        "plaguebearers": tuple(
            Pose.at(22.4 + i * 1.30, y) for y in (55.58, 54.28) for i in range(5)
        ),
        "claws": tuple(Pose.at(22.35 + i * 1.1, y) for y in (57, 58.06) for i in range(5)),
    }
    life, _ = formation_model_scene(
        config=cfg, poses=poses, battle_phase=BattlePhase.FIGHT, turn_player_id="player-a"
    )
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    casualty = state.battlefield_state.model_placement_by_id(
        f"{BEARERS}:000001132:plaguebearers:002"
    )
    assert casualty is not None
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    return formation_session(life), casualty


def _advance_fight(session: LocalGameSession, tag: str) -> DecisionRequest:
    for i in range(38):
        r = pending(session)
        kind = r.decision_type
        if kind == "submit_movement_proposal":
            decline_moves(session)
            continue
        if kind == "use_stratagem":
            choose(session, "decline_stratagem_window", result_id=f"{tag}-decline-{i}")
            continue
        if kind == "select_lethal_hit_wound":
            option = "auto-wound"
        elif kind in (
            "select_attack_weapon_group",
            "select_damage_allocation_model",
            "select_mortal_wound_model",
        ):
            option = r.options[0].option_id
            if kind != "select_attack_weapon_group":
                assert option.startswith((CLAWS if tag == "bell" else BEARERS) + ":")
                assert r.actor_id == ("player-b" if tag == "bell" else "player-a")
        else:
            return r
        choose(session, option, result_id=f"{tag}-step-{i}")
    raise AssertionError("Fight did not reach the next expected decision")


def _declare(session: LocalGameSession, unit: str, target: str, profile: str) -> None:
    r = pending(session)
    assert r.decision_type == "submit_melee_declaration"
    proposal = melee_payload(r, attack=False)
    assert isinstance(proposal, dict)
    rows = [row for row in weapon_rows(r) if row["weapon_profile_id"] == profile]
    assert len(rows) == (1 if unit == GUO else 10)
    if profile == BELL:
        raw = rows[0]["weapon_profile"]
        assert isinstance(raw, dict)
        assert raw["source_ids"] == [PAGE]
        assert (
            sha256(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            == "7c3213ee514e5d887470c4d44ef1c96c2061ea859d7b5b67ce5ffebae7e29898"
        )
    proposal["declarations"] = validate_json_value(
        [
            {
                "attacker_model_instance_id": row["model_instance_id"],
                "wargear_id": row["wargear_id"],
                "weapon_profile_id": profile,
                "weapon_instance_id": row["weapon_instance_id"],
                "selected_weapon_ability_ids": [],
                "target_allocations": [{"target_unit_instance_id": target}],
            }
            for row in rows
        ]
    )
    result = session.submit_parameterized_payload(
        request_id=r.request_id, result_id="attack-" + unit, payload=proposal
    )
    assert result.status_kind.value == "waiting_for_decision", result.message


def _cold(session: LocalGameSession) -> LocalGameSession:
    snapshot = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(snapshot)
    assert restored.to_persistence_payload() == snapshot
    return restored


def _revive(session: LocalGameSession, pose: ModelPlacement, death: EventRecord) -> None:
    r = choose(session, "return:" + BEARERS, result_id="summon-0")
    assert r.actor_id == "player-a"
    assert r.decision_type == "select_healing_model"
    (option,) = (
        o
        for o in r.options
        if isinstance(o.payload, dict)
        and o.payload.get("model_instance_id") == pose.model_instance_id
    )
    assert isinstance(option.payload, dict)
    context = option.payload["source_context"]
    assert isinstance(context, dict)
    cause = context["destruction"]
    assert isinstance(cause, dict)
    assert cause["model_destroyed_event_id"] == death.event_id
    r = choose(session, option.option_id, result_id="restore-second-plaguebearer")
    assert r.decision_type == "submit_healing_revival_placement"
    assert r.actor_id == "player-a"
    unit = UnitPlacement(
        army_id=pose.army_id,
        player_id=pose.player_id,
        unit_instance_id=pose.unit_instance_id,
        model_placements=(pose,),
    )
    result = session.submit_parameterized_payload(
        request_id=r.request_id,
        result_id="return-to-former-position",
        payload=validate_json_value(
            {
                "proposal_request_id": r.request_id,
                "proposal_kind": "healing_revival_placement",
                "unit_instance_id": pose.unit_instance_id,
                "placement_kind": "return_to_battlefield",
                "attempted_placement": unit.to_payload(),
            }
        ),
    )
    assert result.status_kind.value == "waiting_for_decision", result.message


@pytest.mark.parametrize("profile", [BELL, SWEEP], ids=["bell", "bilesword"])
def test_epic_challenge_summons_only_for_the_equipped_bell(profile: str) -> None:
    bell = profile == BELL
    s, pose = _fight_scene(bell)
    decline_moves(s)
    r = _advance_fight(s, "opening")
    assert r.decision_type == "select_fight_activation"
    assert r.actor_id == "player-b"
    choose(s, "fight:normal:" + CLAWS, result_id="activate-" + CLAWS)
    decline_moves(s)
    _declare(s, CLAWS, BEARERS, "000001142:slashing-claws:standard")
    r = _advance_fight(s, "claws")
    assert r.decision_type == "select_fight_activation"
    assert r.actor_id == "player-a"
    state = s.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert pose.model_instance_id in state.battlefield_state.removed_model_ids
    assert state.command_point_total("player-a") == 1
    choose(s, "fight:normal:" + GUO, result_id="activate-" + GUO)
    r = decline_moves(s)
    assert r.decision_type == "submit_stratagem_target_proposal"
    submit_epic(s, r, epic_proposal(r, model_id=SOURCE))
    state = s.lifecycle.state
    assert state is not None
    (use,) = state.stratagem_use_records
    assert use.stratagem_id == "epic-challenge"
    assert use.effects_resolved
    assert use.targeted_unit_instance_ids == (GUO,)
    assert use.player_id == "player-a"
    assert use.command_point_cost == 1
    assert state.command_point_total("player-a") == 0
    _advance_fight(s, "declaration")
    _declare(s, GUO, CLAWS, profile)
    _advance_fight(s, "bell")
    kills = [
        e
        for e in s.lifecycle.decision_controller.event_log.records
        if e.event_type == "model_destroyed"
        and isinstance(e.payload, dict)
        and e.payload["target_unit_instance_id"] == CLAWS
    ]
    assert len(kills) > 1
    if bell:
        s = _cold(s)
    for i, death in enumerate(kills):
        attr = ModelDestructionAttribution.from_model_destroyed_payload(death.payload)
        assert attr.attacking_model_instance_id == SOURCE
        assert attr.attacking_unit_instance_id == GUO
        origin = attr.destruction_provenance
        weapon = origin.source_weapon_profile
        assert weapon is not None
        assert weapon.profile_id == profile
        assert WeaponKeyword.PRECISION in weapon.keywords
        assert set(weapon.source_ids) == {
            PAGE,
            use.source_id,
        }
        if bell:
            r = pending(s)
            assert r.decision_type == "select_model_destroyed_rule_option"
            assert r.actor_id == "player-a"
            assert isinstance(death.payload, dict)
            assert body(r)["cause_id"] == death.payload["model_destruction_cause_id"]
            assert body(r)["source_model_instance_id"] == SOURCE
            rule_id = body(r)["source_rule_id"]
            assert isinstance(rule_id, str)
            assert rule_id.endswith(":reverberating-summons")
            assert body(r)["attack_context_id"] == origin.attack_context_id
            assert body(r)["model_destroyed_event_id"] == death.event_id
            assert body(r)["source_weapon_profile_id"] == BELL
            assert {o.option_id for o in r.options} == {"decline", "return:" + BEARERS}
            if i == 0:
                _revive(s, pose, death)
            else:
                choose(s, "decline", result_id=f"summon-{i}")
    assert pending(s).decision_type == "select_fight_activation"
    s = _cold(s)
    state = s.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert (pose.model_instance_id in state.battlefield_state.removed_model_ids) != bell
    if bell:
        assert state.battlefield_state.model_placement_by_id(pose.model_instance_id) == pose
    assert sum(
        e.event_type == "healing_step_resolved"
        for e in s.lifecycle.decision_controller.event_log.records
    ) == int(bell)
    replay = ReplayRunner.from_payload(s.replay_artifact(artifact_id="paid-precision")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == s.decision_record_count() - FORMATION_DECISIONS > 0


def test_two_greater_daemons_only_warlord_gains_cp() -> None:
    life, units = formation_scene(
        config=_config(count=2),
        origins={"guo": Pose.at(19, 3), "guo-2": Pose.at(9, 3), "belakor": Pose.at(36, 3)},
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    source = PAGE + ":strategic-commander"
    opponent = "faction-app:chaos-daemons:datasheet:belakor:strategic-commander"
    for key in ("guo", "guo-2"):
        unit = units[key]
        (model,) = unit.own_models
        assert ("WARLORD" in model.keyword_assignment.keywords) == (key == "guo")
        (descriptor,) = (a for a in unit.datasheet_abilities if a.source_id == source)
        assert descriptor.ability_id == SHEET + ":strategic-commander"
        assert descriptor.effect_description == (
            "At the start of the battle round, if a model with this ability "
            "is your WARLORD, gain 1CP."
        )
    session = formation_session(life)
    request = begin(session)
    assert request.decision_type == "resolve_sequencing_order"
    assert request.actor_id == "player-b"
    (order,) = (
        o.option_id for o in request.options if o.option_id.startswith("next:" + opponent + ":")
    )
    request = choose(session, order, result_id="commander")
    assert request.decision_type == "select_faction_rule_battle_round_option"
    assert request.actor_id == "player-b"
    (aura,) = (
        o.option_id for o in request.options if o.label == "Wreathed in Shadows (Aura, Psychic)"
    )
    choose(session, aura, result_id="aura")
    restored = _cold(session)
    state = restored.lifecycle.state
    assert state is not None
    assert state.battle_round == 2
    records = restored.lifecycle.decision_controller.event_log.records
    for player, expected in (("player-a", source), ("player-b", opponent)):
        ledger = state.command_point_ledger_for_player(player)
        (tx,) = (t for t in ledger.transactions if not t.cap_exempt)
        assert tx.source_id == expected
        assert tx.amount == 1
        assert tx.source_kind is CommandPointSourceKind.OTHER
        assert ledger.non_command_points_gained_in_round(2) == 1
        (gain,) = (
            r
            for r in records
            if r.event_type in {"command_points_gained", "command_points_gain_capped"}
            and isinstance(r.payload, dict)
            and r.payload.get("source_id") == expected
        )
        assert gain.event_type == "command_points_gained"
        assert isinstance(gain.payload, dict)
        assert gain.payload["player_id"] == player
        assert gain.payload["battle_round"] == 2
        assert gain.payload["applied_amount"] == 1
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="commander")).run()
    assert replay.reproduced_exactly
    assert (
        replay.reproduced_decision_count
        == restored.decision_record_count() - FORMATION_DECISIONS
        == 2
    )


def test_overlapping_toughness_auras_follow_each_bearer() -> None:
    cfg = _config(count=2, escorts=True)
    origins = {
        k: Pose.at(x, 3)
        for k, x in {"guo": 9.27, "guo-2": 28.73, "near": 19, "far": 39, "caster": 14}.items()
    }
    origins["belakor"] = Pose.at(36, 57)
    life, units = formation_scene(
        config=cfg, origins=origins, battle_phase=BattlePhase.MOVEMENT, turn_player_id="player-a"
    )
    for key in ("guo", "guo-2"):
        (aura,) = (
            a
            for a in units[key].datasheet_abilities
            if a.source_id == PAGE + ":daemon-lord-of-nurgle-aura"
        )
        assert aura.effect_description == (
            'While a friendly NURGLE LEGIONES DAEMONICA unit is within 6" of this model, '
            "add 1 to the Toughness characteristic of models in that unit."
        )
    recipient = units["near"]
    (beast,) = recipient.own_models
    base = beast.characteristic(Characteristic.TOUGHNESS).final

    def check(session: LocalGameSession, active: set[str]) -> None:
        state = session.lifecycle.state
        assert state is not None
        (target,) = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=recipient.unit_instance_id
        )
        for key in ("guo", "guo-2"):
            (source,) = placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=units[key].unit_instance_id
            )
            assert (source.range_to(target) <= 6) == (key in active)
        registry = runtime_content_bundle(session.lifecycle).runtime_modifier_registry
        adjusted = registry.modified_unit_characteristic(
            UnitCharacteristicModifierContext(
                state,
                recipient.unit_instance_id,
                Characteristic.TOUGHNESS,
                base,
                base,
                beast.model_instance_id,
            )
        )
        assert adjusted == base + int(bool(active))

    session = formation_session(life)
    check(session, {"guo", "guo-2"})
    for key, dx, active in (("guo", -0.2, {"guo-2"}), ("guo-2", 0.2, set[str]())):
        assert begin(session).decision_type == "select_movement_unit"
        select = choose(session, units[key].unit_instance_id, result_id=f"move-{key}")
        assert select.decision_type == "select_movement_action"
        proposal = choose(session, "normal_move", result_id=f"normal-{key}")
        assert proposal.decision_type == "submit_movement_proposal"
        status = move_formation(session, proposal, dx)
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
        check(session, active)
        session = _cold(session)
        check(session, active)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="two-auras")).run()
    assert replay.reproduced_exactly
    assert (
        replay.reproduced_decision_count
        == session.decision_record_count() - FORMATION_DECISIONS
        == 6
    )
