"""December stock units. Only initial positions and phase are staged."""

from dataclasses import replace

import pytest

from tests.epic_challenge_helpers import epic_proposal, epic_request, submit_epic
from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import december_config, events, exact_restore
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import melee_payload, move_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import epidemius
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.runtime_modifiers import SaveOptionModifierContext
from warhammer40k_core.engine.saves import SaveKind, save_options_for_model
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

ATTACHED = "attached-unit:army-alpha:plaguebearers"
BLESSING = "000001129:blessed-by-the-plague-god"
BLADE = "000001148:the-blade-of-shadows:"
PROFILE = "000001129:epidemius"
SOURCE = "40k-app:v1008:chaos-daemons:epidemius:000001129:tally-of-pestilence"


def _unit(key: str, points: int, *profiles: tuple[str, int]) -> PlayerArmyListUnit:
    return PlayerArmyListUnit(
        declared_points=points,
        selection=UnitMusterSelection(
            unit_selection_id=key,
            datasheet_id=profiles[0][0].split(":")[0],
            model_profile_selections=tuple(ModelProfileSelection(p, n) for p, n in profiles),
        ),
    )


def _config(
    seed: str, attached: bool | None = None, *, attacker: str = "guo", commander: bool = False
) -> GameConfig:
    base = december_config()
    original = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    cavalry = player_army_list_from_json_bytes(
        prices.roster_bytes("cavalcade-shadow-bloodthirster")
    )
    assert original.warlord_selection
    leader = _unit("epidemius", 80, (PROFILE, 1))
    (guard,) = (u for u in original.units if u.selection.unit_selection_id == "plaguebearers")
    (monster,) = (u for u in cavalry.units if u.selection.unit_selection_id == "belakor")
    ally = _unit("guo", 255, ("000001130:great-unclean-one", 1)) if attached is None else guard
    if attacker == "shadow":
        ally = _unit("shadow", 390, ("000001148:belakor-epic-hero", 1))
    enemies: tuple[PlayerArmyListUnit, ...] = (monster,)
    if attached is None:
        enemies += (_unit("claws", 90, ("000001142:alluress", 1), ("000001142:daemonettes", 9)),)
    ours = replace(
        original,
        units=(leader, ally),
        declared_total_points=80 + ally.declared_points,
        detachment_selection=replace(original.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        attachment_declarations=(AttachmentDeclaration("epidemius", "plaguebearers"),)
        if attached
        else (),
        warlord_selection=replace(
            original.warlord_selection, unit_selection_id="epidemius", model_profile_id=PROFILE
        ),
    )
    if commander:
        extra = _unit("commander", 390, ("000001148:belakor-epic-hero", 1))
        ours = replace(
            ours, units=(*ours.units, extra), declared_total_points=ours.declared_total_points + 390
        )
    if attacker == "shadow" or commander:
        ours = replace(
            ours,
            warlord_selection=replace(
                original.warlord_selection,
                unit_selection_id="commander" if commander else "shadow",
                model_profile_id="000001148:belakor-epic-hero",
            ),
        )
    theirs = replace(
        cavalry,
        units=enemies,
        declared_total_points=sum(u.declared_points for u in enemies),
        detachment_selection=replace(cavalry.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        attachment_declarations=(),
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
    return replace(base, private_rng_seed=seed * 32, army_muster_requests=requests)


def _targets(row: dict[str, JsonValue]) -> list[JsonValue]:
    offered = row["engaged_target_unit_instance_ids"]
    assert isinstance(offered, list)
    return offered


def _melee(r: DecisionRequest, attacker: str) -> JsonValue:
    payload = melee_payload(r, attack=False)
    assert isinstance(payload, dict)
    rows = [
        row
        for row in weapon_rows(r)
        if row["engaged_target_unit_instance_ids"]
        and (
            (r.actor_id == "player-b" and row["weapon_profile_id"] != BLADE + "sweep")
            or row["weapon_profile_id"]
            == ("000001130:bilesword:sweep" if attacker == "guo" else BLADE + "sweep")
        )
    ]
    assert rows
    (target,) = _targets(rows[0])
    assert isinstance(target, str)
    assert all(_targets(row) == [target] for row in rows)
    payload["declarations"] = validate_json_value(
        [
            {
                "attacker_model_instance_id": row["model_instance_id"],
                "wargear_id": row["wargear_id"],
                "weapon_profile_id": row["weapon_profile_id"],
                "weapon_instance_id": row["weapon_instance_id"],
                "selected_weapon_ability_ids": [],
                "target_allocations": [{"target_unit_instance_id": target}],
            }
            for row in rows
        ]
    )
    return payload


def _fight(
    seed: str,
    turn: str,
    attacker: str,
    *,
    reserve: bool = False,
    commander: bool = False,
    exposed: bool = False,
) -> LocalGameSession:
    life, _ = formation_model_scene(
        config=_config(seed, attacker=attacker, commander=commander),
        poses={
            attacker: (Pose.at(19 if attacker == "guo" else 19.6, 57),),
            **({} if reserve else {"epidemius": (Pose.at(10, 55),)}),
            "belakor": (Pose.at(10, 51.6) if exposed else Pose.at(36, 57),),
            **({"commander": (Pose.at(4, 55),)} if commander else {}),
            "claws": tuple(Pose.at(22.35 + i * 1.1, y) for y in (57, 58.06) for i in range(5)),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id=turn,
        reserve_id="army-alpha:epidemius" if reserve else None,
    )
    session = session_from_casualty_checkpoint(life) if reserve else formation_session(life)
    resumed = False
    for i in range(40):
        r = begin(session)
        k = r.decision_type
        if not resumed and len(events(life, "model_destroyed")) == 7:
            assert life.state
            assert life.state.current_battle_phase is BattlePhase.FIGHT
            assert not any(
                tx.source_id == SOURCE
                for tx in life.state.command_point_ledger_for_player("player-a").transactions
            )
            checkpoint = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(checkpoint)
            assert session.to_persistence_payload() == checkpoint
            life = session.lifecycle
            assert life.pending_decision_request() == r
            resumed = True
        if k == "select_movement_unit" or (
            k == "submit_stratagem_target_proposal"
            and events(life, "command_phase_start_boundary_completed")
        ):
            return session
        if k in {"submit_movement_proposal", "submit_melee_declaration"}:
            data = move_payload(r) if k == "submit_movement_proposal" else _melee(r, attacker)
            status = session.submit_parameterized_payload(
                request_id=r.request_id, result_id=f"ep-{i}", payload=data
            )
        else:
            assert k in {
                "select_fight_unit_grant",
                "select_lethal_hit_wound",
                "use_stratagem",
                "select_fight_activation",
                "select_damage_allocation_model",
                "resolve_sequencing_order",
                "select_faction_rule_battle_round_option",
                "select_attack_weapon_group",
                "select_mortal_wound_model",
            }, k
            option = {
                "select_fight_unit_grant": "decline_fight_unit_grant",
                "select_fight_activation": r.options[-1].option_id,
                "select_lethal_hit_wound": "auto-wound",
                "use_stratagem": "decline_stratagem_window",
            }.get(k, r.options[0].option_id)
            status = session.submit_option(
                request_id=r.request_id, result_id=f"ep-{i}", option_id=option
            )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    raise AssertionError("No following Movement phase")


def _replay(session: LocalGameSession) -> None:
    exact_restore(session.lifecycle)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="epidemius"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize(
    ("seed", "turn", "attacker", "kills", "reward", "remaining"),
    [
        ("01", "player-b", "guo", 7, 1, 0),
        ("07", "player-b", "guo", 6, 0, 6),
        ("04", "player-b", "guo", 8, 1, 0),
        ("01", "player-a", "guo", 8, 0, None),
        ("01", "player-b", "shadow", 7, 0, 0),
    ],
)
def test_tally(
    seed: str, turn: str, attacker: str, kills: int, reward: int, remaining: int | None
) -> None:
    session = _fight(seed, turn, attacker)
    life = session.lifecycle
    deaths = events(life, "model_destroyed")
    assert len(deaths) == kills
    for death in deaths:
        assert payload_object(death.payload)["target_unit_instance_id"] == "army-beta:claws"
        attribution = ModelDestructionAttribution.from_model_destroyed_payload(death.payload)
        assert attribution.destroying_player_id == "player-a"
        assert attribution.attacking_unit_instance_id == "army-alpha:" + attacker
        assert attribution.source_model_instance_id == attribution.attacking_model_instance_id
    state = life.state
    assert state
    assert state.active_player_id != turn
    assert events(life, "command_phase_start_boundary_completed")
    paid = [
        tx
        for tx in state.command_point_ledger_for_player("player-a").transactions
        if tx.source_id == SOURCE
    ]
    assert [tx.amount for tx in paid] == [1] * reward
    assert not any(
        tx.source_id == SOURCE
        for tx in state.command_point_ledger_for_player("player-b").transactions
    )
    records = life.decision_controller.event_log.records
    gains = [
        e
        for e in records
        if e.event_type in {"command_points_gained", "command_points_gain_capped"}
        and payload_object(e.payload).get("source_id") == SOURCE
    ]
    assert len(gains) == reward
    if reward:
        (gain,) = gains
        assert payload_object(gain.payload)["transaction"] == paid[0].to_payload()
        assert paid[0].battle_round == 2
        assert not paid[0].cap_exempt
        assert (
            records.index(deaths[-1])
            < records.index(gain)
            < records.index(events(life, "command_phase_start_boundary_completed")[0])
        )
        result = payload_object(payload_object(records[records.index(gain) + 1].payload)["result"])
        assert payload_object(result["replay_payload"])["count"] == kills
        i = records.index(gain)
        with pytest.raises(GameLifecycleError, match="matching runtime result"):
            epidemius.unspent_command_tally(
                state=state, owner="player-a", records=records[: i + 1] + records[i + 2 :]
            )
        with pytest.raises(GameLifecycleError, match="distinct completed"):
            epidemius.unspent_command_tally(
                state=state, owner="player-a", records=(*records, deaths[0])
            )
    if remaining is not None:
        assert (
            epidemius.unspent_command_tally(state=state, owner="player-a", records=records)
            == remaining
        )
    _replay(session)


@pytest.mark.parametrize("reserve", [True, False], ids=["deep-strike", "capped"])
def test_seven_kills_in_reserves_or_with_previous_extra_cp(reserve: bool) -> None:
    session = _fight(
        "02" if reserve else "07", "player-b", "guo", reserve=reserve, commander=not reserve
    )
    life = session.lifecycle
    state = life.state
    assert state
    assert len(events(life, "model_destroyed")) == 7
    bearer = "army-alpha:epidemius:000001129:epidemius:001"
    assert (bearer in state.unarrived_reserve_model_ids()) == reserve
    assert state.battlefield_state
    assert (state.battlefield_state.model_placement_or_none(bearer) is None) == reserve
    ledger = state.command_point_ledger_for_player("player-a")
    assert ledger.non_command_points_gained_in_round(2) == 1
    assert [t.source_id for t in ledger.transactions if not t.cap_exempt] == [
        SOURCE if reserve else "faction-app:chaos-daemons:datasheet:belakor:strategic-commander"
    ]
    kind = "command_points_gained" if reserve else "command_points_gain_capped"
    (gain,) = (
        payload_object(e.payload)
        for e in events(life, kind)
        if payload_object(e.payload)["source_id"] == SOURCE
    )
    assert gain["applied_amount"] == int(reserve)
    if not reserve:
        assert gain["capped_reason"] == "non_command_cp_gain_cap_reached"
    # Both effects share the threshold. The CP cap limits only the gain.
    assert (
        epidemius.unspent_command_tally(
            state=state, owner="player-a", records=life.decision_controller.event_log.records
        )
        == 0
    )
    _replay(session)


def test_dead_bearer_cannot_claim_seven_kills() -> None:
    session = _fight("04", "player-b", "guo", exposed=True)
    life = session.lifecycle
    state = life.state
    assert state
    assert state.battle_round == 2
    assert state.active_player_id == "player-a"
    assert events(life, "command_phase_start_boundary_completed")
    deaths = events(life, "model_destroyed")
    assert [payload_object(e.payload)["target_unit_instance_id"] for e in deaths] == [
        *(["army-beta:claws"] * 7),
        "army-alpha:epidemius",
    ]
    assert [
        ModelDestructionAttribution.from_model_destroyed_payload(
            e.payload
        ).attacking_unit_instance_id
        for e in deaths
    ] == [*(["army-alpha:guo"] * 7), "army-beta:belakor"]
    assert not any(
        payload_object(e.payload).get("source_id") == SOURCE
        for kind in ("command_points_gained", "command_points_gain_capped")
        for e in events(life, kind)
    )
    assert (
        epidemius.unspent_command_tally(
            state=state, owner="player-a", records=life.decision_controller.event_log.records
        )
        == 7
    )
    _replay(session)


def _guard(attached: bool, *, fight: bool = False) -> tuple[GameLifecycle, dict[str, UnitInstance]]:
    return formation_model_scene(
        config=_config("01", attached),
        poses={
            "epidemius": (Pose.at(27.8, 55),),
            "plaguebearers": tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
            "belakor": (Pose.at(27.8, 51.6) if fight else Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.FIGHT if fight else BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )


def _check_saves(
    life: GameLifecycle, units: dict[str, UnitInstance], attached: bool, *, expired: bool = False
) -> None:
    assert life.state
    registry = runtime_content_bundle(life).runtime_modifier_registry
    for key in ("epidemius", "plaguebearers"):
        if key == "epidemius" and expired:
            continue
        unit = units[key]
        for model in unit.own_models:
            if (
                life.state.battlefield_state
                and model.model_instance_id in life.state.battlefield_state.removed_model_ids
            ):
                continue
            options = save_options_for_model(model=model, armor_penetration=-2)
            context = SaveOptionModifierContext(
                state=life.state,
                target_unit_instance_id=ATTACHED if attached else unit.unit_instance_id,
                allocated_model_instance_id=model.model_instance_id,
                save_options=options,
            )
            modified = registry.modified_save_options(context)
            (inv,) = (s for s in modified if s.save_kind is SaveKind.INVULNERABLE)
            eligible = attached and not expired
            assert inv.target_number == (4 if eligible else 5)
            assert (BLESSING in inv.source_rule_ids) == eligible
            assert registry.modified_save_options(replace(context, save_options=())) == ()


@pytest.mark.parametrize("attached", [True, False])
def test_blessed(attached: bool) -> None:
    life, units = _guard(attached)
    _check_saves(life, units, attached)
    if not attached:
        return
    session = formation_session(life)
    assert begin(session).decision_type == "select_shooting_unit"
    grant = choose(session, units["belakor"].unit_instance_id, result_id="d0")
    assert grant.decision_type == "select_shooting_unit_grant"
    choose(session, "decline_shooting_unit_grant", result_id="decline")
    declaration = choose(session, "normal", result_id="d1")
    row = next(
        r
        for r in weapon_rows(declaration)
        if r["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    )
    assert (
        submit(session, [row], [ATTACHED], "normal").status_kind is not LifecycleStatusKind.INVALID
    )
    request = begin(session)
    assert request.decision_type == "select_damage_allocation_model"
    assert request.actor_id == "player-a"
    assert {o.option_id for o in request.options} == set(units["plaguebearers"].own_model_ids())
    selected = request.options[0].option_id
    restored = exact_restore(life)
    pending = choose(session, selected, result_id="d3")
    assert pending.decision_type == "select_mortal_wound_model"
    assert (
        LocalGameSession(lifecycle=restored)
        .submit_option(request_id=request.request_id, result_id="d3", option_id=selected)
        .decision_request
        == pending
    )
    assert restored.to_payload() == life.to_payload()
    steps = [payload_object(e.payload) for e in events(life, "attack_sequence_step")]
    saves = [payload_object(s["payload"]) for s in steps if s["step"] == "save"]
    (invulnerable,) = tuple(s for s in saves if s["save_kind"] == "invulnerable")
    assert invulnerable["target_number"] == 4
    assert invulnerable["successful"] is True
    assert payload_object(invulnerable["option"])["source_rule_ids"] == [BLESSING]
    # Devastating Wounds still bypass this save.
    damage = [payload_object(s["payload"]) for s in steps if s["step"] == "damage"]
    assert any(
        d["saving_throw"] is None and d["deferred_mortal_wounds"] is not None for d in damage
    )
    _replay(session)


def test_blessing_expires_after_precision_kill() -> None:
    life, units = _guard(True, fight=True)
    _check_saves(life, units, True)
    assert life.state
    life.state.gain_command_points(
        player_id="player-b",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    session = formation_session(life)
    r = epic_request(session, player="player-b")
    submit_epic(
        session, r, epic_proposal(r, model_id=units["belakor"].own_models[0].model_instance_id)
    )
    request = begin(session)
    assert request.decision_type == "submit_melee_declaration"
    payload = payload_object(melee_payload(request))
    declarations = payload["declarations"]
    assert isinstance(declarations, list)
    (declaration,) = declarations
    payload_object(declaration)["weapon_profile_id"] = BLADE + "strike"
    result = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="strike", payload=payload
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    precision = begin(session)
    assert precision.decision_type == "select_precision_allocation"
    bearer = units["epidemius"].own_models[0].model_instance_id
    allocation = choose(session, "allocation-group:character:" + bearer, result_id="precision")
    assert allocation.decision_type == "select_damage_allocation_model"
    assert life.state.battlefield_state
    assert bearer in life.state.battlefield_state.removed_model_ids
    assert allocation.actor_id == "player-a"
    choose(session, allocation.options[0].option_id, result_id="guard")
    _check_saves(exact_restore(life), units, True, expired=True)
    _replay(session)
