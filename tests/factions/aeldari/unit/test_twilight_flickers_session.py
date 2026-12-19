"""Twilight Flickers stratagems through the live session, including CP spend.

Troupe and Starweaver are the v1008 40k.app datasheets.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from tests.support.faction_batch01 import (
    Scene,
    anchor,
    events,
    locate,
    request,
    scene,
    selection,
    submit_translation,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section03_fixtures import grid
from tests.support.section04_fixtures import (
    body,
    declare_shooting,
    finish_attacks,
    weapon_rows,
)
from tests.support.section12_fixtures import submit_move
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.weapon_profiles import WeaponKeyword
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.list_validation import DetachmentSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_harlequins_v1008 as harlequins,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08,
    mfm_2026_12,
)

RANGERS = "000000592"
INFRACTORS = "000004080"
WAYLEAPER = "000002759"
OWNER = "own:body"
ENEMY = "foe:enemy"


@pytest.mark.parametrize("accept", [True, False])
def test_presaged_rehearsal_spends_one_cp_and_decline_does_not(accept: bool) -> None:
    battle = _battle(BattlePhase.FIGHT, troupe=True)
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="twilight:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    pending = _advance_to_stratagem(battle.session)
    (option,) = (row for row in pending.options if ":presaged-rehearsal:" in row.option_id)
    assert option.option_id.endswith(f":target:{OWNER}")
    session = _spend_or_decline(battle.session, pending, "presaged-rehearsal", accept, "Lance")
    melee = request(session.advance_until_decision_or_terminal(), "submit_melee_declaration")
    blades = [row for row in weapon_rows(melee) if row.get("wargear_id") == harlequins.BLADE]
    assert blades
    keywords = _melee_keywords(blades[0])
    assert ("Lance" in keywords) is accept
    status = _declare_blades(session, melee)
    assert status.status_kind is not LifecycleStatusKind.INVALID
    finish_attacks(session)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="presaged-fight")).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize("accept", [True, False])
def test_captivating_performance_spends_one_cp_and_decline_does_not(accept: bool) -> None:
    battle = _battle(BattlePhase.MOVEMENT, sheet=harlequins.TROUPE)
    _stand_on_central_objective(battle, OWNER)
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="twilight:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    pending = _until_option(battle.session, "captivating-performance")
    session = _spend_or_decline(
        battle.session, pending, "captivating-performance", accept, "secured"
    )
    state = session.lifecycle.state
    assert state is not None
    if accept:
        (sticky,) = state.sticky_objective_control_states
        assert sticky.originating_unit_instance_id == OWNER
        _leave_secured_objective(session, battle, sticky.objective_id)
    else:
        assert list(state.sticky_objective_control_states) == []


@pytest.mark.parametrize("accept", [True, False])
def test_phantasmal_mirage_spends_one_cp_and_decline_does_not(accept: bool) -> None:
    battle = _battle(BattlePhase.SHOOTING, sheet=harlequins.STARWEAVER)
    locate(battle, ENEMY, grid(battle.units[ENEMY], 18, 10))
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="twilight:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    session = battle.session
    pending = request(session.advance_until_decision_or_terminal())
    while pending.decision_type != "select_shooting_unit":
        _answer(session, pending)
        pending = request(session.advance_until_decision_or_terminal())
    option = next(row for row in pending.options if OWNER in row.option_id)
    status = session.submit_option(
        request_id=pending.request_id,
        option_id=option.option_id,
        result_id="twilight:shoot-unit",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    pending = request(session.advance_until_decision_or_terminal(), "select_shooting_type")
    normal = next(
        (row for row in pending.options if "normal" in row.option_id),
        None,
    )
    assert normal is not None
    status = session.submit_option(
        request_id=pending.request_id,
        option_id=normal.option_id,
        result_id="twilight:shoot-type",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    shot = request(session.advance_until_decision_or_terminal(), "submit_shooting_declaration")
    cannons = [row for row in weapon_rows(shot) if "shuriken-cannon" in str(row.get("wargear_id"))]
    assert len(cannons) == 2
    cannon_ids: set[str] = set()
    for row in cannons:
        cannon_ids.add(_text(row["weapon_instance_id"]))
        profile = row["weapon_profile"]
        assert isinstance(profile, dict)
        keywords = profile["keywords"]
        assert isinstance(keywords, list)
        assert "Lethal Hits" in keywords
    assert len(cannon_ids) == 2
    declare_shooting(session, shot, cannons, (ENEMY, ENEMY))
    finish_attacks(session)
    pending = _until_option(session, "phantasmal-mirage")
    session = _spend_or_decline(
        session, pending, "phantasmal-mirage", accept, "triggered_normal_move"
    )
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    start_x = (
        state.battlefield_state.unit_placement_by_id(OWNER).model_placements[0].pose.position.x
    )
    if accept:
        move = request(session.advance_until_decision_or_terminal(), "select_triggered_movement")
        status = session.submit_option(
            request_id=move.request_id,
            option_id=f"triggered:{OWNER}",
            result_id="phantasmal-move",
        )
        proposal = request(status, "submit_movement_proposal")
        moved = session.lifecycle.state
        assert moved is not None
        status = submit_translation(Scene(session, moved, battle.units), proposal, OWNER, 1.0)
        assert status.status_kind is not LifecycleStatusKind.INVALID
        state = session.lifecycle.state
        assert state is not None
        assert state.battlefield_state is not None
        end_x = (
            state.battlefield_state.unit_placement_by_id(OWNER).model_placements[0].pose.position.x
        )
        assert end_x == start_x + 1.0
        assert not any(
            record.request.decision_type == "select_charging_unit"
            for record in session.lifecycle.decision_controller.records
        )
        assert any(
            event.event_type == "charge_phase_completed"
            for event in session.lifecycle.decision_controller.event_log.records
        )
    else:
        charge = _until_decision(session, "select_charging_unit")
        assert any(OWNER in row.option_id for row in charge.options)
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="phantasmal-move")).run()
    assert replay.reproduced_exactly, replay.to_payload()


def test_presaged_rehearsal_is_not_offered_to_a_non_troupe() -> None:
    battle = _battle(BattlePhase.FIGHT, troupe=False)
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="twilight:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    pending = request(battle.session.advance_until_decision_or_terminal())
    assert not any(":presaged-rehearsal:" in row.option_id for row in pending.options)
    assert battle.state.command_point_total("owner") == 1


def test_v1008_twilight_roster_is_legal_and_plays_two_rounds() -> None:
    definitions = _definitions()
    roster = _legal_roster(definitions)
    army = muster_army(
        catalog=definitions.package.army_catalog,
        request=roster,
        model_geometries=definitions.package.model_geometries,
    )
    assert army.detachment_selection.detachment_ids == ("twilight-flickers",)
    assert sum(row.points for row in roster.unit_points) == 215
    starweaver = next(unit for unit in army.units if unit.datasheet_id == harlequins.STARWEAVER)
    (hull,) = starweaver.own_models
    assert hull.wargear_ids.count(harlequins.CANNON) == 2
    battle = scene(
        definitions,
        (
            selection(definitions, WAYLEAPER, "wayleaper"),
            selection(definitions, harlequins.TROUPE, "troupe"),
            selection(definitions, harlequins.STARWEAVER, "starweaver"),
        ),
        (selection(definitions, INFRACTORS, "enemy"),),
        detachment_id_by_faction={"aeldari": "twilight-flickers"},
        phase=BattlePhase.COMMAND,
        seed="twilight-two-round",
    )
    anchor(battle)
    session = battle.session
    last = "start"
    for index in range(600):
        state = session.lifecycle.state
        assert state is not None
        if state.battle_round >= 3:
            assert index > 0
            assert state.battle_round == 3
            spends = [
                item
                for item in state.command_point_ledger_for_player("owner").transactions
                if item.source_kind is CommandPointSourceKind.STRATAGEM_SPEND
            ]
            assert spends == []
            return
        status = session.advance_until_decision_or_terminal()
        pending = status.decision_request
        assert pending is not None, status
        last = pending.decision_type
        _smoke_answer(session, pending, index)
    raise AssertionError(last)


def test_second_acrobatic_detachment_fails_legal_mustering() -> None:
    definitions = _definitions()
    catalog = definitions.package.army_catalog
    legal = _legal_roster(definitions)
    army = muster_army(
        catalog=catalog,
        request=legal,
        model_geometries=definitions.package.model_geometries,
    )
    assert army.detachment_selection.detachment_ids == ("twilight-flickers",)
    with pytest.raises(ArmyMusteringError, match="construction"):
        muster_army(
            catalog=catalog,
            request=replace(
                legal,
                detachment_selection=DetachmentSelection(
                    "aeldari", ("twilight-flickers", "fateful-performance")
                ),
            ),
            model_geometries=definitions.package.model_geometries,
        )


def _legal_roster(definitions: Section02Definitions) -> ArmyMusterRequest:
    from warhammer40k_core.engine.army_mustering import (
        DedicatedTransportCapacityProfile,
        DedicatedTransportManifest,
        WarlordSelection,
    )
    from warhammer40k_core.engine.army_points import mfm_roster_unit_point_values
    from warhammer40k_core.engine.list_validation import BattleSize
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

    catalog = definitions.package.army_catalog
    wayleaper = selection(definitions, WAYLEAPER, "wayleaper")
    request = ArmyMusterRequest(
        army_id="own",
        player_id="owner",
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection("aeldari", ("twilight-flickers",)),
        force_disposition_id="take-and-hold",
        unit_selections=(
            wayleaper,
            selection(definitions, harlequins.TROUPE, "troupe"),
            selection(definitions, harlequins.STARWEAVER, "starweaver"),
        ),
        warlord_selection=WarlordSelection(
            unit_selection_id="wayleaper",
            source_id="core:muster-warlord-selection",
            model_profile_id=wayleaper.model_profile_selections[0].model_profile_id,
            model_index=1,
        ),
        dedicated_transport_manifests=(
            DedicatedTransportManifest(
                transport_unit_selection_id="starweaver",
                embarked_unit_selection_ids=("troupe",),
                capacity_profile=DedicatedTransportCapacityProfile(
                    transport_datasheet_id=harlequins.STARWEAVER,
                    max_model_count=6,
                    required_keywords=("HARLEQUINS", "INFANTRY"),
                    source_id=harlequins.STARWEAVER_URL,
                ),
                source_id=harlequins.STARWEAVER_URL,
            ),
        ),
        roster_legality_required=True,
        battle_size=BattleSize.INCURSION,
    )
    points = mfm_roster_unit_point_values(
        catalog=catalog,
        request=request,
        source_package=mfm_2026_12.source_package(),
    )
    return replace(
        request,
        points_source_package_id=mfm_2026_12.source_package().source_package_id,
        unit_points=points,
    )


def _smoke_answer(session: LocalGameSession, pending: DecisionRequest, index: int) -> None:
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    if pending.decision_type == "submit_stratagem_target_proposal":
        status = session.submit_parameterized_payload(
            request_id=pending.request_id,
            result_id=f"twilight-smoke:{index}",
            payload=stratagem_decline_payload(),
        )
    elif pending.decision_type == "submit_movement_proposal":
        status = submit_move(session, identity=f"smoke-{index}")
    else:
        preferred = {
            "select_movement_action": "remain_stationary",
            "select_shooting_unit": "complete_shooting_phase",
            "select_charging_unit": "complete_charge_phase",
            "select_fight_activation": "decline",
            "use_stratagem": "decline_stratagem_window",
        }.get(pending.decision_type)
        option_id = next(
            (row.option_id for row in pending.options if row.option_id == preferred),
            pending.options[0].option_id,
        )
        status = session.submit_option(
            request_id=pending.request_id,
            option_id=option_id,
            result_id=f"twilight-smoke:{index}",
        )
    assert status.status_kind is not LifecycleStatusKind.INVALID, (pending.decision_type, status)


def _definitions() -> Section02Definitions:
    catalog, geometries = mfm_2026_12.roster_catalog(
        "anvanth-11th", detachment_id="twilight-flickers"
    )
    twilight = next(row for row in catalog.detachments if row.detachment_id == "twilight-flickers")
    assert twilight.rule_source_ids == (
        "gw-11e-aeldari-faction-pack-2026-12:twilight-flickers:dance-of-distortion",
    )
    assert twilight.enhancement_ids == ("prelude-performer", "shadowfall-masks")
    assert set(twilight.stratagem_ids) == {
        "presaged-rehearsal",
        "captivating-performance",
        "phantasmal-mirage",
    }
    assert catalog.datasheet_by_id(harlequins.TROUPE).name == "Troupe"
    assert catalog.datasheet_by_id(harlequins.STARWEAVER).name == "Starweaver"
    (cannon,) = (
        item.weapon_profiles[0] for item in catalog.wargear if item.wargear_id == harlequins.CANNON
    )
    assert WeaponKeyword.LETHAL_HITS in cannon.keywords
    assert any(ability.ability_kind.value == "lethal_hits" for ability in cannon.abilities)
    package = replace(
        court_of_slaughter_anvanth_2026_08.catalog_package(),
        army_catalog=catalog,
        model_geometries=geometries,
    )
    return Section02Definitions(package, 0.0)


def _battle(phase: BattlePhase, *, troupe: bool = False, sheet: str | None = None) -> Scene:
    definitions = _definitions()
    own = selection(definitions, sheet or (harlequins.TROUPE if troupe else RANGERS), "body")
    battle = scene(
        definitions,
        (own,),
        (selection(definitions, INFRACTORS, "enemy"),),
        detachment_id_by_faction={"aeldari": "twilight-flickers"},
        phase=phase,
        seed="twilight-session",
    )
    locate(battle, OWNER, grid(battle.units[OWNER], 10, 10))
    locate(battle, ENEMY, grid(battle.units[ENEMY], 12, 10))
    return battle


def _stand_on_central_objective(battle: Scene, unit_id: str) -> None:
    assert battle.state.mission_setup is not None
    marker = next(
        row
        for row in battle.state.mission_setup.objective_markers
        if row.objective_role.value == "central"
    )
    models = battle.units[unit_id].own_models
    locate(
        battle,
        unit_id,
        tuple(
            Pose.at(marker.x_inches, marker.y_inches + 1.1 * index) for index in range(len(models))
        ),
    )


def _spend_or_decline(
    session: LocalGameSession,
    pending: DecisionRequest,
    stratagem: str,
    accept: bool,
    effect_token: str,
) -> LocalGameSession:
    (option,) = (row for row in pending.options if f":{stratagem}:" in row.option_id)
    saved = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    status = restored.submit_option(
        request_id=pending.request_id,
        option_id=option.option_id if accept else "decline_stratagem_window",
        result_id=f"{stratagem}:{accept}",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    state = restored.lifecycle.state
    assert state is not None
    spends = [
        item
        for item in state.command_point_ledger_for_player("owner").transactions
        if item.source_kind is CommandPointSourceKind.STRATAGEM_SPEND
    ]
    assert [item.amount for item in spends] == ([-1] if accept else [])
    assert len(events(restored, "stratagem_used")) == int(accept)
    if accept:
        assert effect_token in json.dumps(
            [effect.to_payload() for effect in state.persisting_effects_for_unit(OWNER)]
        )
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id=stratagem)).run()
    assert replay.reproduced_exactly, replay.to_payload()
    return restored


def _declare_blades(session: LocalGameSession, melee: DecisionRequest) -> LifecycleStatus:
    from warhammer40k_core.engine.event_log import validate_json_value

    proposal = body(melee)["proposal_request"]
    assert isinstance(proposal, dict)
    declarations: list[JsonValue] = []
    for row in weapon_rows(melee):
        if row.get("wargear_id") != harlequins.BLADE:
            continue
        targets = row["engaged_target_unit_instance_ids"]
        assert isinstance(targets, list)
        assert targets
        selected_abilities: list[JsonValue] = []
        allocation: dict[str, JsonValue] = {"target_unit_instance_id": _text(targets[0])}
        allocations: list[JsonValue] = [allocation]
        declaration: dict[str, JsonValue] = {
            "attacker_model_instance_id": _text(row["model_instance_id"]),
            "wargear_id": _text(row["wargear_id"]),
            "weapon_profile_id": _text(row["weapon_profile_id"]),
            "weapon_instance_id": _text(row["weapon_instance_id"]),
            "selected_weapon_ability_ids": selected_abilities,
            "target_allocations": allocations,
        }
        declarations.append(declaration)
    assert declarations
    payload: dict[str, JsonValue] = {
        "battle_round": proposal["battle_round"],
        "unit_instance_id": proposal["unit_instance_id"],
        "source_decision_request_id": proposal["source_decision_request_id"],
        "source_decision_result_id": proposal["source_decision_result_id"],
        "player_id": melee.actor_id,
        "proposal_kind": "melee_declaration",
        "proposal_request_id": melee.request_id,
        "declarations": declarations,
    }
    return session.submit_parameterized_payload(
        request_id=melee.request_id,
        result_id="presaged-melee",
        payload=validate_json_value(payload),
    )


def _text(value: JsonValue) -> str:
    assert isinstance(value, str)
    return value


def _melee_keywords(row: dict[str, JsonValue]) -> tuple[str, ...]:
    context = row["weapon_ability_selection_context"]
    assert isinstance(context, dict)
    targets = context["target_profiles"]
    assert isinstance(targets, list)
    assert targets
    profile = targets[0]
    assert isinstance(profile, dict)
    weapon = profile["weapon_profile"]
    assert isinstance(weapon, dict)
    keywords = weapon["keywords"]
    assert isinstance(keywords, list)
    return tuple(str(keyword) for keyword in keywords)


def _until_decision(session: LocalGameSession, decision_type: str) -> DecisionRequest:
    for index in range(24):
        pending = request(session.advance_until_decision_or_terminal())
        if pending.decision_type == decision_type:
            return pending
        _smoke_answer(session, pending, index)
    raise AssertionError(decision_type)


def _leave_secured_objective(session: LocalGameSession, battle: Scene, objective_id: str) -> None:
    for index in range(80):
        state = session.lifecycle.state
        assert state is not None
        phase_index = state.battle_phase_index
        assert phase_index is not None
        phase = state.battle_phase_sequence[phase_index]
        if (
            state.battle_round == 2
            and state.active_player_id == "owner"
            and phase.value == "movement"
        ):
            break
        pending = request(session.advance_until_decision_or_terminal())
        _smoke_answer(session, pending, index)
    else:
        raise AssertionError("owner movement")
    pending = request(session.advance_until_decision_or_terminal(), "select_movement_unit")
    option = next(row for row in pending.options if OWNER in row.option_id)
    status = session.submit_option(
        request_id=pending.request_id,
        option_id=option.option_id,
        result_id="captivating-leave-unit",
    )
    pending = request(status, "select_movement_action")
    status = session.submit_option(
        request_id=pending.request_id,
        option_id="normal_move",
        result_id="captivating-leave-action",
    )
    proposal = request(status, "submit_movement_proposal")
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    start_x = (
        state.battlefield_state.unit_placement_by_id(OWNER).model_placements[0].pose.position.x
    )
    status = submit_translation(Scene(session, state, battle.units), proposal, OWNER, 6.0)
    assert status.status_kind is not LifecycleStatusKind.INVALID
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    end_x = state.battlefield_state.unit_placement_by_id(OWNER).model_placements[0].pose.position.x
    assert end_x == start_x + 6.0
    assert [row.objective_id for row in state.sticky_objective_control_states] == [objective_id]


def _until_option(session: LocalGameSession, token: str) -> DecisionRequest:

    seen: list[str] = []
    pending: DecisionRequest | None = None
    for _ in range(24):
        pending = request(session.advance_until_decision_or_terminal())
        if any(token in row.option_id for row in pending.options):
            return pending
        seen.append(pending.decision_type)
        _answer(session, pending)
    raise AssertionError(seen)


def _answer(session: LocalGameSession, pending: DecisionRequest) -> None:
    if pending.decision_type == "select_core_ability_instance":
        option = next(
            row for row in pending.options if "dance-of-distortion" in json.dumps(row.payload)
        )
        option_id = option.option_id
    elif pending.decision_type == "submit_movement_proposal":
        submit_move(session, identity=pending.request_id)
        return
    elif pending.decision_type == "select_movement_action":
        option_id = "remain_stationary"
    elif pending.decision_type in {
        "select_fight_activation",
        "select_movement_unit",
        "select_shooting_unit",
    }:
        decline = next((row for row in pending.options if "decline" in row.option_id), None)
        option_id = decline.option_id if decline is not None else pending.options[0].option_id
    elif pending.decision_type == "resolve_sequencing_order":
        option_id = pending.options[0].option_id
    else:
        raise AssertionError(pending.decision_type)
    status = session.submit_option(
        request_id=pending.request_id,
        option_id=option_id,
        result_id=f"twilight:skip:{pending.request_id}",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID


def _advance_to_stratagem(session: LocalGameSession) -> DecisionRequest:

    pending: DecisionRequest | None = None
    for _ in range(12):
        pending = request(session.advance_until_decision_or_terminal())
        if any(":presaged-rehearsal:" in row.option_id for row in pending.options):
            return pending
        if pending.decision_type == "select_core_ability_instance":
            option = next(
                row for row in pending.options if "dance-of-distortion" in json.dumps(row.payload)
            )
            status = session.submit_option(
                request_id=pending.request_id,
                option_id=option.option_id,
                result_id=f"twilight:stealth:{pending.request_id}",
            )
        elif pending.decision_type == "submit_movement_proposal":
            status = submit_move(session, identity=pending.request_id)
        elif pending.decision_type == "select_fight_activation":
            option = next(
                row
                for row in pending.options
                if isinstance(row.payload, dict) and row.payload.get("unit_instance_id") == OWNER
            )
            status = session.submit_option(
                request_id=pending.request_id,
                option_id=option.option_id,
                result_id="twilight:fight",
            )
        else:
            raise AssertionError(pending.decision_type)
        assert status.status_kind is not LifecycleStatusKind.INVALID
    raise AssertionError(None if pending is None else pending.decision_type)
