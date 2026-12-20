"""Closed December descriptors, with analytical native scenes on retained geometry.

Registration probes exercise typed grants only. The historical fight fixture and
Berzerkers roster provide models, not December roster or board qualification.
"""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from tests.epic_challenge_helpers import epic_checkpoint, epic_proposal, epic_request, submit_epic
from tests.phase15c_fight_order_helpers import fight_config, fight_lifecycle
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section07_fixtures import boundary_state
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyDefinition, WarlordSelection, muster_army
from warhammer40k_core.engine.battle_round_hooks import (
    BattleRoundStartHookRegistry,
    BattleRoundStartRequestContext,
)
from warhammer40k_core.engine.command_points import (
    CommandPointSourceKind,
    initial_command_point_ledgers,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.faction_content.bundle import COMMAND_POLICY
from warhammer40k_core.engine.faction_resources import initial_faction_resource_ledgers
from warhammer40k_core.engine.game_state import (
    GameState,
)
from warhammer40k_core.engine.phase import GameLifecycleError, GameLifecycleStage
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.scoring import initial_victory_point_ledgers
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11 as daemons,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08 as court,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    december_command_grants_2026 as owner,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
    mfm_2026_12,
)

WAYLEAPER, KAIROS, EXULTANT, ANGRON = "000002759", "000001117", "000004078", "000002621"
SOURCE = Path(owner.__file__).with_suffix(".json").read_bytes()
GRANTS = {
    sheet: {key: DatasheetAbilityDescriptor.from_payload(row) for key, row in entries.items()}
    for sheet, entries in json.loads(SOURCE)["grants"].items()
}


def test_exact_command_source_join() -> None:
    assert (
        sha256(SOURCE).hexdigest()
        == "670d5574371d45d095f17a728ead27ba430e8a78c58e53f4447202a2c53d9652"
    )
    assert (
        json.loads(SOURCE)["source_catalog"]
        == "8358782503e0cc0c7e16b15de4e3ca6f3e37050b0da0b19d350b6184cb0e36cb"
    )
    assert len(COMMAND_POLICY.strategic_commander) == len(GRANTS) == 19
    assert set(GRANTS["000001130"]) == {"strategic_commander"}
    assert set(json.loads(SOURCE)["links"]["000001130"]) == {
        "faction-app:chaos-daemons:army-rules",
        "faction-app:chaos-daemons:datasheet:great-unclean-one",
    }
    legacy = tuple(row["tactical_leader"] for row in GRANTS.values() if "tactical_leader" in row)
    assert len(legacy) == 5
    assert COMMAND_POLICY.tactical_leader[:5] == legacy
    assert len(COMMAND_POLICY.tactical_leader) == 8
    assert COMMAND_POLICY.tactical_source_rule_id == "gw-11e-december-errata-2026:tactical-leader"
    observations = {o.source_id: o for o in mfm_2026_12.source_audit().observations}
    for sheet, links in json.loads(SOURCE)["links"].items():
        for source_id, fingerprint in links.items():
            observation = observations[source_id]
            assert observation.app_version == "1008"
            assert observation.source_observation_sha256 == fingerprint
            if source_id.endswith(":army-rules"):
                assert (
                    GRANTS[sheet]["strategic_commander"].effect_description
                    in observation.operative_text
                )
            else:
                assert "STRATEGIC COMMANDER" in observation.operative_text.splitlines()


@pytest.mark.parametrize(
    ("sheet", "key"), [(sheet, key) for sheet, entries in GRANTS.items() for key in entries]
)
def test_only_exact_grant_registers(
    section08_definitions: Section02Definitions, sheet: str, key: str
) -> None:
    # An isolated Warlord carrier tests recognition, not fieldability of the source sheet.
    state = boundary_state(section08_definitions)
    army = next(a for a in state.army_definitions if a.player_id == "owner")
    (unit,) = army.units
    (model,) = unit.own_models
    keys = model.keyword_assignment
    bearer = replace(
        model, keyword_assignment=replace(keys, keywords=tuple(sorted({*keys.keywords, "WARLORD"})))
    )
    bind = (
        COMMAND_POLICY.round_bindings
        if key == "strategic_commander"
        else COMMAND_POLICY.cost_bindings
    )

    def count(grant: DatasheetAbilityDescriptor) -> int:
        carrier = replace(unit, own_models=(bearer,), datasheet_abilities=(grant,))
        return len(bind((replace(army, units=(carrier,)),)))

    grant = GRANTS[sheet][key]
    assert count(grant) == 1
    assert count(replace(grant, ability_id=grant.ability_id + ":wrong")) == 0
    assert count(replace(grant, source_id=grant.source_id + ":wrong")) == 0
    with pytest.raises(GameLifecycleError, match="descriptor drift"):
        count(replace(grant, effect_description="Altered effect."))


def _bind(catalog: ArmyCatalog, sheet: str) -> ArmyCatalog:
    before = catalog.datasheet_by_id(sheet)
    old = {
        WAYLEAPER: WAYLEAPER + ":path-of-command",
        KAIROS: KAIROS + ":one-head-looks-forward",
    }.get(sheet)
    retained = tuple(d for d in before.abilities if d.ability_id != old)
    assert len(retained) == len(before.abilities) - int(old is not None)
    after = replace(before, abilities=(*retained, *GRANTS[sheet].values()))
    return replace(
        catalog, datasheets=tuple(after if s == before else s for s in catalog.datasheets)
    )


@pytest.mark.parametrize(
    ("sheet", "faction", "detachment", "cost"),
    [
        pytest.param(WAYLEAPER, "aeldari", "path-of-the-outcast", 0, id="wayleaper"),
        pytest.param(KAIROS, "chaos-daemons", "daemonic-incursion", 0, id="kairos"),
        pytest.param(
            EXULTANT, "emperors-children", "court-of-the-phoenician", 1, id="lord-exultant"
        ),
    ],
)
def test_native_commander_and_epic_challenge_accounting(
    sheet: str, faction: str, detachment: str, cost: int
) -> None:
    package = daemons.catalog_package() if sheet == KAIROS else court.catalog_package()
    catalog = _bind(package.army_catalog, sheet)
    subject = catalog.datasheet_by_id(sheet)
    # A second Kairos would introduce the opposing One Head Looks Back aura.
    enemy = (
        next(
            s
            for s in catalog.datasheets
            if s.model_profiles[0].model_profile_id.endswith(":lord-of-change")
        )
        if sheet == KAIROS
        else subject
    )
    config = fight_config(
        game_id=f"command:{sheet}",
        alpha_unit_ids=("leader",),
        enemy_unit_ids=("enemy",),
        enemy_unit_specs={
            "enemy": (enemy.datasheet_id, enemy.model_profiles[0].model_profile_id, 1)
        },
        datasheet_id=sheet,
        model_profile_id=subject.model_profiles[0].model_profile_id,
        model_count=1,
        catalog=catalog,
        alpha_faction_id=faction,
        alpha_detachment_ids=(detachment,),
        enemy_faction_id=faction,
        enemy_detachment_ids=(detachment,),
    )
    mission = config.mission_setup
    assert mission is not None
    disposition = next(
        d for d in catalog.detachments if d.detachment_id == detachment
    ).force_disposition_ids[0]
    pack = warhammer_event_companion_2026_07_mission_pack()
    entry = next(
        e
        for e in pack.mission_pool_entries
        if e.player_force_disposition_id == disposition == e.opponent_force_disposition_id
    )
    primary = pack.primary_mission_matrix_cell(
        player_force_disposition_id=disposition, opponent_force_disposition_id=disposition
    )
    alpha, other = config.army_muster_requests
    selection = WarlordSelection(
        subject.model_profiles[0].model_profile_id, 1, "leader", "command:selection"
    )
    config = replace(
        config,
        model_geometries=package.model_geometries,
        army_muster_requests=(
            replace(alpha, force_disposition_id=disposition, warlord_selection=selection),
            replace(other, force_disposition_id=disposition),
        ),
        mission_setup=replace(
            mission,
            mission_pool_entry_id=entry.mission_pool_entry_id,
            primary_mission_assignments=tuple(
                replace(
                    a,
                    force_disposition_id=disposition,
                    primary_mission_id=primary.primary_mission_id,
                )
                for a in mission.primary_mission_assignments
            ),
        ),
    )
    lifecycle, units = fight_lifecycle(
        config=config,
        game_id=config.game_id,
        alpha_unit_ids=("leader",),
        enemy_unit_ids=("enemy",),
        origins={
            "leader": Pose.at(10, 21.3),
            "enemy": Pose.at(14.3 if sheet == KAIROS else 11.9, 21.3),
        },
        record_deployment=True,
    )
    assert lifecycle.state is not None
    army = next(a for a in lifecycle.state.army_definitions if a.player_id == "player-a")
    # Reuse the same mustered models on a separate round-start ledger.
    _check_commander(army, sheet, "army-alpha:leader")
    if cost:
        lifecycle.state.gain_command_points(
            player_id="player-a",
            amount=cost,
            source_id="fixture:initial",
            source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
            cap_exempt=True,
        )
    session = LocalGameSession(lifecycle)
    request = epic_request(session, player="player-a")
    proposal = epic_proposal(request, model_id=units["leader"].own_models[0].model_instance_id)
    assert session.lifecycle.state is not None
    assert session.lifecycle.state.command_point_total("player-a") == cost
    if sheet == WAYLEAPER:
        session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    submit_epic(session, request, proposal)
    state = session.lifecycle.state
    assert state is not None
    use = state.stratagem_use_records[-1]
    assert use.stratagem_id == "epic-challenge"
    assert use.effects_resolved
    assert use.command_point_cost == cost
    assert tuple(use.command_point_modifier_ids) == (
        () if cost else (COMMAND_POLICY.tactical_source_rule_id + ":player-a",)
    )
    assert state.command_point_total("player-a") == 0
    if sheet == WAYLEAPER:
        epic_checkpoint(session)


def test_angron_living_warlord_once_then_destroyed() -> None:
    roster = load_player_army_list(ROSTER_PATH)
    package = build_catalog_package(roster, retained_source_rows(roster))
    catalog = _bind(package.army_catalog, ANGRON)
    request = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        points_source_package=mfm_2026_10.source_package(),
        army_id="berzerkers",
        player_id="player-a",
    )
    army = muster_army(catalog=catalog, request=request, model_geometries=package.model_geometries)
    _check_commander(army, ANGRON, "berzerkers:angron")


@pytest.mark.parametrize(
    ("name", "sheet", "unit", "carriers"),
    [
        ("cavalcade-shadow-bloodthirster", "000001148", "belakor", 3),
        ("monster-mash", "000001148", "belakor", 5),
        ("berzerkers", ANGRON, "angron", 2),
    ],
)
def test_december_warlord_command_grant(name: str, sheet: str, unit: str, carriers: int) -> None:
    current = current_tournament_muster(name, army_id="active", player_id="player-a")
    army = muster_army(
        catalog=current.catalog, request=current.request, model_geometries=current.model_geometries
    )
    assert army.roster_legality_report.is_legal
    assert (
        sum(
            ability in COMMAND_POLICY.strategic_commander
            for bearer in army.units
            for ability in bearer.datasheet_abilities
        )
        == carriers
    )
    _check_commander(army, sheet, f"active:{unit}")


def _check_commander(army: ArmyDefinition, sheet: str, unit_id: str) -> None:
    unit = army.unit_by_id(unit_id)
    (model,) = unit.own_models
    assert "WARLORD" in model.keyword_assignment.keywords
    (hook,) = COMMAND_POLICY.round_bindings((army,))
    assert hook.source_id == GRANTS[sheet]["strategic_commander"].source_id
    assert hook.hook_id.endswith(":" + model.model_instance_id)
    rules = RulesetDescriptor.warhammer_40000_eleventh(descriptor_version=f"command:{sheet}")
    players = ("player-a", "player-b")
    state = GameState(
        game_id=f"command:{sheet}",
        ruleset_descriptor_hash=rules.descriptor_hash,
        stage=GameLifecycleStage.SETUP,
        setup_sequence=tuple(rules.setup_sequence.steps),
        battle_phase_sequence=tuple(rules.battle_phase_sequence.phases),
        player_ids=players,
        turn_order=players,
        tactical_secondary_draw_count=2,
        private_rng_seed="d4" * 32,
        command_point_ledgers=initial_command_point_ledgers(players),
        victory_point_ledgers=initial_victory_point_ledgers(players),
        faction_resource_ledgers=initial_faction_resource_ledgers(players),
    )
    state.record_army_definition(army)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.active_player_id = "player-a"
    state.battle_phase_index = 0
    state.battle_round = 1
    decisions = DecisionController()
    registry = BattleRoundStartHookRegistry.from_bindings((hook,))
    # Replay the round-start boundary from the same pre-gain state, without deployment.
    prior = state.to_payload()
    assert registry.next_request_for(BattleRoundStartRequestContext(state, decisions)) is None
    (transaction,) = state.command_point_ledger_for_player("player-a").transactions
    assert transaction.source_id == hook.source_id
    assert transaction.amount == 1
    assert transaction.source_kind is CommandPointSourceKind.OTHER
    assert not transaction.cap_exempt
    replay = GameState.from_payload(prior)
    events = DecisionController()
    assert registry.next_request_for(BattleRoundStartRequestContext(replay, events)) is None
    assert (replay.to_payload(), events.to_payload()) == (
        state.to_payload(),
        decisions.to_payload(),
    )
    state = GameState.from_payload(state.to_payload())
    decisions = DecisionController.from_payload(decisions.to_payload())
    assert registry.next_request_for(BattleRoundStartRequestContext(state, decisions)) is None
    assert (state.to_payload(), decisions.to_payload()) == (
        replay.to_payload(),
        events.to_payload(),
    )
    assert state.command_point_total("player-a") == 1
    assert state.command_point_total("player-b") == 0
    registry.validate_history(state=state, decisions=decisions)
    capped = GameState.from_payload(prior)
    capped.gain_command_points(
        player_id="player-a", amount=1, source_id="prior", source_kind=CommandPointSourceKind.OTHER
    )
    capped_events = DecisionController()
    for _ in range(2):
        assert (
            registry.next_request_for(BattleRoundStartRequestContext(capped, capped_events)) is None
        )
    (event,) = (
        row
        for row in capped_events.event_log.records
        if row.event_type in {"command_points_gained", "command_points_gain_capped"}
    )
    assert event.event_type == "command_points_gain_capped"
    assert isinstance(event.payload, dict)
    assert event.payload["source_id"] == hook.source_id
    assert event.payload["applied_amount"] == 0
    assert capped.command_point_total("player-a") == 1
    registry.validate_history(state=capped, decisions=capped_events)
    keys = model.keyword_assignment
    ordinary = replace(
        model,
        keyword_assignment=replace(
            keys, keywords=tuple(k for k in keys.keywords if k != "WARLORD")
        ),
    )
    non_warlord = replace(unit, own_models=(ordinary,))
    assert not COMMAND_POLICY.round_bindings(
        (replace(army, units=tuple(non_warlord if u == unit else u for u in army.units)),)
    )
    state.battle_round = 2
    destroyed = replace(unit, own_models=(replace(model, wounds_remaining=0),))
    state.army_definitions[0] = replace(
        army, units=tuple(destroyed if u == unit else u for u in army.units)
    )
    assert registry.next_request_for(BattleRoundStartRequestContext(state, decisions)) is None
    assert state.command_point_total("player-a") == 1
    registry.validate_history(state=state, decisions=decisions)
