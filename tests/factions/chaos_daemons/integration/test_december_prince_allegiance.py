"""December foot Prince on Tournament Companion layout 1. The retained height is provisional."""

from dataclasses import replace
from math import hypot

import msgspec
import pytest

from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    formation_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import december_config, events
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    WarlordSelection,
    muster_army,
)
from warhammer40k_core.engine.catalog_any_phase_once_per_battle import (
    CATALOG_ANY_PHASE_ONCE_PER_BATTLE_ACTIVATED_EVENT,
    CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECLINED_EVENT,
    invalid_any_phase_once_per_battle_status,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import MusteringOptionSelection, UnitMusterSelection
from warhammer40k_core.engine.movement_budget_modifiers import (
    MovementBudgetModifierContext,
    model_movement_characteristic,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.runtime_modifiers import (
    SaveOptionModifierContext,
    UnitCharacteristicModifierContext,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.saves import (
    SaveKind,
    SaveOption,
    mandatory_save_option,
    save_options_for_model,
)
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    ShootingUnitSelectedContext,
    ShootingUnitSelectedHookRegistry,
)
from warhammer40k_core.engine.stealth import rules_unit_stealth_sources
from warhammer40k_core.engine.stratagems import (
    StratagemTargetBinding,
    StratagemTargetKind,
)
from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionContext
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.engine.weapon_declaration import RangedAttackPool
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model as GeometryModel
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_december as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_prince_allegiance_v1008 as binding,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

GROUP = "000001149:daemonic-allegiance"
GODS = ("khorne", "tzeentch", "nurgle", "slaanesh")


def _config(*choices: str, rival_god: str | None = None) -> GameConfig:
    config = december_config()
    catalog, geometry = source.prince_catalog()
    roster = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    (warlord,) = [u for u in roster.units if u.selection.unit_selection_id == "belakor"]
    prince = PlayerArmyListUnit(
        declared_points=190,
        selection=UnitMusterSelection(
            unit_selection_id="prince",
            datasheet_id=source.PRINCE_ID,
            model_profile_selections=(
                ModelProfileSelection("000001149:daemon-prince-of-chaos", 1),
            ),
            mustering_option_selections=tuple(
                MusteringOptionSelection(f"{GROUP}:{god}") for god in choices
            ),
        ),
    )

    def request(
        side: ArmyMusterRequest, army_id: str, *units: PlayerArmyListUnit
    ) -> ArmyMusterRequest:
        assert roster.warlord_selection
        army = replace(
            roster,
            army_list_id="test-prince-" + side.army_id,
            provenance=replace(
                roster.provenance, source_format="test-variant-of-december-monster-mash"
            ),
            detachment_selection=replace(side.detachment_selection, enhancement_ids=()),
            force_disposition_id=side.force_disposition_id,
            units=units,
            declared_total_points=sum(u.declared_points for u in units),
            warlord_selection=replace(
                roster.warlord_selection, unit_selection_id=units[0].selection.unit_selection_id
            ),
        )
        return army_muster_request_from_player_army_list(
            catalog=catalog,
            army_list=army,
            army_id=army_id,
            player_id=side.player_id,
        )

    own, other = config.army_muster_requests
    enemy = replace(warlord, selection=replace(warlord.selection, unit_selection_id="enemy"))
    mission = config.mission_setup
    opponents: tuple[PlayerArmyListUnit, ...] = (enemy,)
    if rival_god is not None:
        from warhammer40k_core.engine.mission_setup import MissionSetup
        from warhammer40k_core.engine.tournament import current_tournament_muster

        # Mirror Daemonic Incursion on its own registered tournament layout.
        mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
        layout = "take-and-hold-vs-take-and-hold-layout-1"
        mission = MissionSetup.from_mission_pack(
            mission_pack=mash.mission_pack,
            mission_pool_entry_id=f"mission-{layout}",
            terrain_layout_id=layout,
            attacker_player_id=own.player_id,
            attacker_force_disposition_id=own.force_disposition_id,
            defender_player_id=other.player_id,
            defender_force_disposition_id=own.force_disposition_id,
        )
        other = replace(
            other,
            detachment_selection=own.detachment_selection,
            force_disposition_id=own.force_disposition_id,
        )
        rival = replace(
            prince,
            selection=replace(
                prince.selection,
                unit_selection_id="rival",
                mustering_option_selections=(MusteringOptionSelection(f"{GROUP}:{rival_god}"),),
            ),
        )
        opponents = (enemy, rival)
    return replace(
        config,
        army_catalog=catalog,
        mission_setup=mission,
        model_geometries=geometry,
        army_muster_requests=(
            request(own, "army-alpha", warlord, prince),
            request(other, "army-beta", *opponents),
        ),
    )


@pytest.mark.parametrize(
    ("choices", "reason"),
    [
        ((), "missing a required option group"),
        (("khorne", "nurgle"), "multiple options from one group"),
    ],
)
def test_foot_prince_requires_one_allegiance(choices: tuple[str, ...], reason: str) -> None:
    config = _config(*choices)
    with pytest.raises(ArmyMusteringError, match="unit selection is invalid") as err:
        muster_army(
            catalog=config.army_catalog,
            request=config.army_muster_requests[0],
            model_geometries=config.model_geometries,
        )
    cause = err.value.__cause__
    assert cause is not None
    assert cause.__cause__ is not None
    assert reason in str(cause.__cause__)


def test_foot_prince_allegiance_has_december_sources() -> None:
    catalog, _ = source.prince_catalog()
    sheet = catalog.datasheet_by_id(source.PRINCE_ID)
    (page,) = [p for p in prices.source_audit().observations if p.source_id == source.PAGE_ID]
    assert page.app_version == "1008"
    assert (
        page.source_url
        == "https://www.40k.app/1008/factions/chaos-daemons/units/daemon-prince-of-chaos"
    )
    abilities = {a.ability_id: a for a in sheet.abilities}
    for slug in ("daemonic-allegiance", *(f"daemon-prince-of-{g}" for g in GODS)):
        a = abilities[f"000001149:{slug}"]
        assert a.source_id == f"{source.PAGE_ID}:{slug}:v1008"
        assert a.effect_description in page.operative_text
        assert a.rule_ir_payload is not None
        assert a.rule_ir_payload["source_id"] == a.source_id
        assert a.rule_ir_payload["normalized_text"] == a.effect_description
    assert (
        abilities[GROUP].effect_description
        == page.operative_text.split("\nDAEMONIC ALLEGIANCE\n\n")[1].split(
            "\n\nDaemon Prince of Khorne:"
        )[0]
    )
    assert {o.option_id for o in sheet.mustering_options} == {f"{GROUP}:{g}" for g in GODS}
    assert all(o.source_ids == (abilities[GROUP].source_id,) for o in sheet.mustering_options)


def test_same_id_different_infernal_cannon_amount_cannot_authorize_allegiance() -> None:
    (page,) = [p for p in prices.source_audit().observations if p.source_id == source.PAGE_ID]
    edited = page.operative_text.replace("add 3 to the Attacks", "add 4 to the Attacks")
    assert edited != page.operative_text
    with pytest.raises(SourcePackageArtifactError, match="reviewed December page"):
        binding.allegiance(
            page=msgspec.structs.replace(page, operative_text=edited),
            sheet=source.PRINCE_ID,
            profile="000001149:daemon-prince-of-chaos",
        )


@pytest.mark.parametrize("god", GODS)
def test_foot_prince_modifiers_and_cannon_declaration(god: str) -> None:
    config = _config(god)
    own, _ = config.army_muster_requests
    (price,) = [r for r in own.unit_points if r.unit_selection_id == "prince"]
    assert price.points == 190
    assert (
        "gw-11e-mfm-2026-12:faction:chaos-daemons:unit:units-daemon-prince-of-chaos:cost:your-unit-costs:1"
        in price.source_id.split(";")
    )
    life, units = formation_scene(
        config=config,
        origins={"belakor": Pose.at(2.7, 57), "prince": Pose.at(19, 57), "enemy": Pose.at(27, 47)},
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    unit = units["prince"]
    (model,) = unit.own_models
    for keywords in (model.keywords, unit.keywords):
        assert set(keywords).intersection(g.upper() for g in GODS) == {god.upper()}
    assert model.base_size.diameter_mm == 60
    session = formation_session(life)
    for i in range(12):
        req = begin(session)
        if req.decision_type == "select_shooting_unit":
            break
        if req.decision_type == "select_catalog_any_phase_once_per_battle_ability":
            option = next(o.option_id for o in req.options if o.option_id.endswith(":decline"))
        else:
            option = {
                "start_mission_action": "continue_to_shooting",
                "use_stratagem": "decline_stratagem_window",
                "resolve_sequencing_order": req.options[0].option_id,
            }[req.decision_type]
        choose(session, option, result_id=f"decline-{i}")
    else:
        pytest.fail("No native shooting decision after the start-of-phase choices.")
    choose(session, unit.unit_instance_id, result_id="foot")
    declaration = choose(session, "normal", result_id="normal")
    assert declaration.decision_type == "submit_shooting_declaration"
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for current in (session, restored):
        state = current.lifecycle.state
        assert state is not None
        registry = runtime_content_bundle(current.lifecycle).runtime_modifier_registry
        movement = registry.modified_movement_inches(
            MovementBudgetModifierContext(
                state=state,
                unit_instance_id=unit.unit_instance_id,
                model_instance_id=model.model_instance_id,
                movement=model_movement_characteristic(model),
            )
        )
        assert movement == (10 if god == "slaanesh" else 8)
        toughness = model.characteristic(Characteristic.TOUGHNESS)
        assert isinstance(toughness, CharacteristicValue)
        assert toughness.final == 10
        assert registry.modified_unit_characteristic(
            UnitCharacteristicModifierContext(
                state,
                unit.unit_instance_id,
                Characteristic.TOUGHNESS,
                10,
                10,
                model.model_instance_id,
            )
        ) == (11 if god == "nurgle" else 10)
        profiles = {}
        for instance in equipped_weapon_profile_instances_for_model(
            model=model, army_catalog=config.army_catalog
        ):
            weapon = instance.weapon_profile
            applied = registry.modified_weapon_profile(
                WeaponProfileModifierContext(
                    state=state,
                    source_phase=BattlePhase.SHOOTING
                    if weapon.name == "Infernal cannon"
                    else BattlePhase.FIGHT,
                    attacking_unit_instance_id=unit.unit_instance_id,
                    attacker_model_instance_id=model.model_instance_id,
                    target_unit_instance_id=units["enemy"].unit_instance_id,
                    weapon_profile=weapon,
                )
            )
            assert isinstance(applied.strength, CharacteristicValue)
            profiles[weapon.name] = (applied.attack_profile.fixed_attacks, applied.strength.final)
        assert profiles == {
            "Infernal cannon": (6 if god == "tzeentch" else 3, 5),
            "Hellforged weapons - strike": (6, 10 if god == "khorne" else 8),
            "Hellforged weapons - sweep": (14, 8 if god == "khorne" else 6),
        }
    (row,) = weapon_rows(declaration)
    status = submit(
        restored, [row], [units["enemy"].unit_instance_id], "normal", result_id="infernal"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    (pool,) = accepted_pools(restored)
    weapon_payload = payload_object(pool["weapon_profile"])
    assert payload_object(weapon_payload["attack_profile"])["fixed_attacks"] == (
        6 if god == "tzeentch" else 3
    )
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id=god))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize(("god", "limit"), [("slaanesh", 10), ("nurgle", 8)])
def test_foot_prince_normal_move_uses_elected_allegiance(god: str, limit: int) -> None:
    from tests.support.section09_fixtures import propose

    config = _config(god)
    life, units = formation_scene(
        config=config,
        origins={"belakor": Pose.at(2.7, 57), "prince": Pose.at(19, 57), "enemy": Pose.at(27, 47)},
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    prince = units["prince"]
    session = formation_session(life)
    request = begin(session)
    if request.decision_type == "select_catalog_any_phase_once_per_battle_ability":
        decline = next(o.option_id for o in request.options if o.option_id.endswith(":decline"))
        request = choose(session, decline, result_id="decline-vigour")
    assert request.decision_type == "select_movement_unit", request.decision_type
    choose(session, prince.unit_instance_id, result_id="select-prince")
    move = choose(session, "normal_move", result_id="normal-move")
    assert move.decision_type == "submit_movement_proposal"
    saved = session.to_persistence_payload()
    resumed = LocalGameSession.from_persistence_payload(saved)
    assert resumed.to_persistence_payload() == saved

    # Both models use the same open lane. Only Slaanesh can reach x=29.
    for distance in (10.25,) if limit == 10 else (10, 8.25):
        invalid = propose(
            resumed, move, prince, (Pose.at(19 + distance, 57),), result_id=f"too-far-{distance}"
        )
        assert invalid.status_kind is LifecycleStatusKind.INVALID, invalid
        assert isinstance(invalid.payload, dict)
        assert invalid.payload["violation_code"] == "movement_distance_exceeded"
        retry = begin(resumed)
        assert retry.decision_type == move.decision_type
        assert retry.actor_id == move.actor_id
        assert retry.request_id == invalid.payload["next_request_id"]
        assert retry.request_id != move.request_id
        move = retry
        current = resumed.lifecycle.state
        assert current is not None
        assert current.battlefield_state is not None
        (start,) = current.battlefield_state.unit_placement_by_id(
            prince.unit_instance_id
        ).model_placements
        assert start.pose == Pose.at(19, 57)
    end = Pose.at(19 + limit, 57)
    accepted = propose(resumed, move, prince, (end,), result_id="exact-budget")
    assert accepted.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, accepted
    after = resumed.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(after)
    assert restored.to_persistence_payload() == after
    state = restored.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    (placement,) = state.battlefield_state.unit_placement_by_id(
        prince.unit_instance_id
    ).model_placements
    assert placement.pose == end
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id=f"move:{god}"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize(
    ("attacker", "defender", "strength", "toughness", "target"),
    [
        ("slaanesh", "slaanesh", 8, 10, 5),
        ("khorne", "slaanesh", 10, 10, 4),
        ("khorne", "nurgle", 10, 11, 5),
    ],
)
def test_foot_prince_strike_wound_boundary(
    attacker: str, defender: str, strength: int, toughness: int, target: int
) -> None:
    from tests.factions.chaos_daemons.december_game import events
    from tests.support.section12_fixtures import decline_moves, melee_payload

    # Both Khorne cases share their seed. The ordered decision history, including
    # the two Unholy Vigour source records, also contributes to every draw.
    seed = "03" if attacker == "khorne" else "a1"
    config = replace(_config(attacker, rival_god=defender), private_rng_seed=seed * 32)
    life, units = fight_lifecycle(
        config=config,
        game_id=config.game_id,
        alpha_unit_ids=(),
        enemy_unit_ids=(),
        origins={
            "belakor": Pose.at(2.7, 57),
            "prince": Pose.at(19, 57),
            "rival": Pose.at(21.5, 57),
            "enemy": Pose.at(35, 57),
        },
        record_deployment=True,
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    session = LocalGameSession(lifecycle=life)
    for i in range(8):
        request = decline_moves(session)
        if request.decision_type == "select_fight_activation":
            break
        if request.decision_type == "select_catalog_any_phase_once_per_battle_ability":
            option = next(o.option_id for o in request.options if o.option_id.endswith(":decline"))
        else:
            assert request.decision_type == "resolve_sequencing_order", request.decision_type
            option = request.options[0].option_id
        choose(session, option, result_id=f"setup-{i}")
    else:
        pytest.fail("No Fight activation for the Prince.")
    prince = units["prince"]
    rival = units["rival"]
    declaration = choose(session, f"fight:normal:{prince.unit_instance_id}", result_id="fight")
    assert declaration.decision_type == "submit_melee_declaration"
    (strike,) = [
        row
        for row in weapon_rows(declaration)
        if row["weapon_profile_id"] == "000001149:hellforged-weapons:strike"
    ]
    assert strike["engaged_target_unit_instance_ids"] == [rival.unit_instance_id]
    proposal = payload_object(melee_payload(declaration, attack=False))
    proposal["declarations"] = [
        {
            "attacker_model_instance_id": strike["model_instance_id"],
            "wargear_id": strike["wargear_id"],
            "weapon_profile_id": strike["weapon_profile_id"],
            "weapon_instance_id": strike["weapon_instance_id"],
            "selected_weapon_ability_ids": [],
            "target_allocations": [{"target_unit_instance_id": rival.unit_instance_id}],
        }
    ]
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    result = restored.submit_parameterized_payload(
        request_id=declaration.request_id, result_id="strike", payload=proposal
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
    steps = [payload_object(e.payload) for e in events(restored.lifecycle, "attack_sequence_step")]
    hits = [payload_object(s["payload"]) for s in steps if s["step"] == "hit"]
    wounds = [payload_object(s["payload"]) for s in steps if s["step"] == "wound"]
    assert len(hits) == 6
    assert len(wounds) == sum(h["successful"] is True for h in hits)
    assert wounds
    declines = [
        payload_object(event.payload)
        for event in events(
            restored.lifecycle, "catalog_any_phase_once_per_battle_ability_declined"
        )
    ]
    assert len(declines) == 2
    for unit in (prince, rival):
        (decline,) = [d for d in declines if d["source_unit_instance_id"] == unit.unit_instance_id]
        assert decline["source_model_instance_id"] == unit.own_models[0].model_instance_id
        assert decline["source_rule_id"] == f"{source.PAGE_ID}:unholy-vigour:v1008"
    for wound in wounds:
        assert (wound["strength"], wound["toughness"], wound["target_number"]) == (
            strength,
            toughness,
            target,
        )
        assert wound["modifier"] == 0
        value = wound["unmodified_roll"]
        assert type(value) is int
        assert 1 <= value <= 6
        assert wound["final_roll"] == value
        assert wound["critical"] is (value == 6)
        assert wound["successful"] is (value >= target)
    after = restored.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(after).to_persistence_payload() == after
    assert (
        ReplayRunner.from_payload(
            restored.replay_artifact(artifact_id=f"strike:{attacker}:{defender}")
        )
        .run()
        .reproduced_exactly
    )

    # Exercise the exact boundary even when this replay contains no natural four.
    # Use the original pre-submit position and the accepted physical strike.
    from tests.support.section02_consumers import scenario
    from warhammer40k_core.engine.decision import DiceRollManager
    from warhammer40k_core.engine.fight_resolution import (
        MeleeDeclarationProposalRequest,
        melee_declaration_proposal_from_payload,
    )
    from warhammer40k_core.engine.fight_rules_unit_melee import (
        rules_unit_melee_attack_sequence_from_proposal,
    )

    state = session.lifecycle.state
    assert state is not None
    (accepted,) = events(restored.lifecycle, "melee_declaration_accepted")
    body = payload_object(accepted.payload)
    accepted_proposal = melee_declaration_proposal_from_payload(body["proposal"])
    assert accepted_proposal == melee_declaration_proposal_from_payload(proposal)
    sequence_id = body["attack_sequence_id"]
    assert isinstance(sequence_id, str)
    registry = runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    sequence = rules_unit_melee_attack_sequence_from_proposal(
        selected_weapon_rows=MeleeDeclarationProposalRequest.from_decision_request(
            declaration
        ).available_weapons,
        scenario=scenario(state),
        ruleset_descriptor=config.ruleset_descriptor,
        proposal=accepted_proposal,
        army_catalog=config.army_catalog,
        dice_manager=DiceRollManager(config.private_rng_seed),
        sequence_id=sequence_id,
        state=state,
        runtime_modifier_registry=registry,
    )
    (pool,) = sequence.attack_pools
    assert pool.weapon_instance_id == strike["weapon_instance_id"]
    assert pool.weapon_profile_id == strike["weapon_profile_id"]
    assert pool.target_unit_instance_id == rival.unit_instance_id
    _assert_strike_faces(pool, sequence.attacker_player_id, strength, toughness, target)
    assert session.to_persistence_payload() == saved
    assert restored.to_persistence_payload() == after


def _assert_strike_faces(
    pool: RangedAttackPool, actor: str, strength: int, toughness: int, target: int
) -> None:
    """Resolve every D6 face in isolation. Neither session supplies or receives these rolls."""
    from warhammer40k_core.engine.attack_sequence import (
        _roll_wound,
        attack_sequence_wound_roll_spec,
    )
    from warhammer40k_core.engine.decision import DiceRollManager
    from warhammer40k_core.engine.interpreted_dice import CriticalRollThreshold
    from warhammer40k_core.engine.phase import GameLifecycleError

    context = "strike-boundary"
    spec = attack_sequence_wound_roll_spec(
        weapon_profile_id=pool.weapon_profile_id,
        attack_context_id=context,
        attacker_player_id=actor,
    )
    for face in range(1, 7):
        manager = DiceRollManager("strike-boundary")
        fixed = manager.roll_fixed(spec, (face,))
        roll = _roll_wound(
            manager=manager,
            pool=pool,
            toughness=toughness,
            attacker_player_id=actor,
            attack_context_id=context,
            critical_threshold=CriticalRollThreshold(),
        )
        assert manager.rng.draw_count == 0
        assert roll.roll_state == fixed
        assert (roll.strength, roll.toughness, roll.target_number) == (strength, toughness, target)
        assert roll.modifier == 0
        assert roll.unmodified_roll == roll.final_roll == face
        assert roll.critical is (face == 6)
        assert roll.successful is (face >= target)
        with pytest.raises(GameLifecycleError, match="success flag does not match roll semantics"):
            replace(roll, successful=not roll.successful)


@pytest.mark.parametrize(("god", "shots"), [("tzeentch", 6), ("khorne", 3)])
def test_foot_prince_cannon_resolves_one_hit_roll_per_attack(god: str, shots: int) -> None:
    from tests.factions.chaos_daemons.december_game import events
    from tests.support.section02_consumers import payload_text

    # Identical target, dice seed and layout. Only the attacker's allegiance changes.
    config = replace(_config(god, rival_god="nurgle"), private_rng_seed="03" * 32)
    life, units = fight_lifecycle(
        config=config,
        game_id=config.game_id,
        alpha_unit_ids=(),
        enemy_unit_ids=(),
        origins={
            "belakor": Pose.at(2.7, 57),
            "prince": Pose.at(19, 57),
            "rival": Pose.at(27, 47),
            "enemy": Pose.at(35, 57),
        },
        record_deployment=True,
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    session = LocalGameSession(lifecycle=life)
    for i in range(12):
        req = begin(session)
        if req.decision_type == "select_shooting_unit":
            break
        if req.decision_type == "select_catalog_any_phase_once_per_battle_ability":
            option = next(o.option_id for o in req.options if o.option_id.endswith(":decline"))
        else:
            option = {
                "start_mission_action": "continue_to_shooting",
                "use_stratagem": "decline_stratagem_window",
                "resolve_sequencing_order": req.options[0].option_id,
            }[req.decision_type]
        choose(session, option, result_id=f"phase-{i}")
    else:
        pytest.fail("No shooting unit selection after start-of-phase choices.")
    choose(session, units["prince"].unit_instance_id, result_id="choose-prince")
    declaration = choose(session, "normal", result_id="shoot")
    assert declaration.decision_type == "submit_shooting_declaration"
    (row,) = weapon_rows(declaration)
    assert row["weapon_profile_id"] == "000001149:infernal-cannon:standard"
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    status = submit(
        restored, [row], [units["rival"].unit_instance_id], "normal", result_id="fire-cannon"
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    steps = [payload_object(e.payload) for e in events(restored.lifecycle, "attack_sequence_step")]
    hits = [s for s in steps if s["step"] == "hit"]
    assert len(hits) == len({payload_text(s["attack_context_id"]) for s in hits}) == shots
    successes = {
        payload_text(s["attack_context_id"])
        for s in hits
        if payload_object(s["payload"])["successful"]
    }
    wounds = [s for s in steps if s["step"] == "wound"]
    assert successes
    assert len(wounds) == len(successes)
    assert {payload_text(s["attack_context_id"]) for s in wounds} == successes
    for wound in wounds:
        roll = payload_object(wound["payload"])
        assert (roll["strength"], roll["toughness"]) == (5, 11)
    assert len(events(restored.lifecycle, "attack_sequence_completed")) == 1
    after = restored.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(after).to_persistence_payload() == after
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id=f"cannon-{god}"))
        .run()
        .reproduced_exactly
    )


def _unit(key: str, profile: str, points: int) -> PlayerArmyListUnit:
    return PlayerArmyListUnit(
        declared_points=points,
        selection=UnitMusterSelection(
            unit_selection_id=key,
            datasheet_id=profile.split(":")[0],
            model_profile_selections=(ModelProfileSelection(profile, 1),),
            mustering_option_selections=(
                (MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),)
                if key == "prince"
                else ()
            ),
        ),
    )


def _defensive_scene(
    *, changecaster_x: float, overwatch: bool = False
) -> tuple[GameLifecycle, dict[str, UnitInstance]]:
    config = december_config()
    catalog = config.army_catalog
    assert catalog == prices.roster_catalog("monster-mash")[0]
    profile = "000001149:daemon-prince-of-chaos"
    ours = replace(
        player_army_list_from_json_bytes(prices.roster_bytes("monster-mash")),
        army_list_id="prince-defenses",
        units=(
            _unit("prince", profile, 190),
            _unit("changecaster", "000001462:changecaster", 60),
            _unit("beast", "000001134:beasts-of-nurgle", 80),
        ),
        declared_total_points=330,
        warlord_selection=WarlordSelection(
            unit_selection_id="prince",
            model_profile_id=profile,
            model_index=1,
            source_id="player-army-list:prince-defenses:warlord",
        ),
        enhancement_assignments=(),
        attachment_declarations=(),
    )
    cav = player_army_list_from_json_bytes(prices.roster_bytes("cavalcade-shadow-bloodthirster"))
    selected = {u.selection.unit_selection_id: u for u in cav.units}
    enemy = (selected["belakor"], selected["lord-of-change-1"])
    assert cav.warlord_selection is not None
    theirs = replace(
        cav,
        army_list_id="enemy-shooter",
        units=enemy,
        declared_total_points=sum(u.declared_points for u in enemy),
        detachment_selection=replace(cav.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        attachment_declarations=(),
        warlord_selection=replace(cav.warlord_selection, unit_selection_id="belakor"),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=catalog, army_list=army, army_id=aid, player_id=pid
        )
        for army, aid, pid in (
            (ours, "army-alpha", "player-a"),
            (theirs, "army-beta", "player-b"),
        )
    )
    config = replace(config, game_id="prince-defenses", army_muster_requests=requests)
    xs = {
        "prince": 22,
        "changecaster": changecaster_x,
        "beast": 26,
        "belakor": 6.9,
        "lord-of-change-1": 37.2,
    }
    y = 57.5
    assert config.mission_setup is not None
    for unit in (*ours.units, *theirs.units):
        x = xs[unit.selection.unit_selection_id]
        sheet = catalog.datasheet_by_id(unit.selection.datasheet_id)
        diameter = sheet.model_profiles[0].base_size.diameter_mm
        assert diameter is not None
        radius = diameter / 50.8
        assert radius < min(x, y, 44 - x, 60 - y)
        for feature in config.mission_setup.terrain_features:
            dx = abs(x - feature.footprint_center_x_inches) - feature.footprint_width_inches / 2
            dy = abs(y - feature.footprint_center_y_inches) - feature.footprint_depth_inches / 2
            assert hypot(max(0, dx), max(0, dy)) > radius
    life, units = formation_scene(
        config=config,
        origins={key: Pose.at(x, y) for key, x in xs.items()},
        battle_phase=BattlePhase.COMMAND if overwatch else BattlePhase.SHOOTING,
        turn_player_id="player-a" if overwatch else "player-b",
    )
    assert life.state is not None
    assert all(a.roster_legality_report.is_legal for a in life.state.army_definitions)
    return life, units


def _vigour_offer(life: GameLifecycle, bearer_id: str) -> LocalGameSession:
    session = formation_session(life)
    q = begin(session)
    if q.decision_type == "select_faction_rule_shooting_phase_start_option":
        assert q.actor_id == "player-b"
        assert payload_object(q.payload)["source_rule_id"] == (
            "data-package:core-v2:chaos-daemons-roster-bridge:2026-07:Datasheets_abilities:000001120:5"
        )
        (spell,) = [o for o in q.options if o.option_id.endswith("_sustained_hits_d3")]
        q = choose(session, spell.option_id, result_id="magicks")
    assert q.decision_type == "select_catalog_any_phase_once_per_battle_ability"
    assert q.actor_id == "player-a"
    assert payload_object(q.payload)["active_player_id"] == "player-b"
    assert payload_object(q.payload)["source_rule_id"] == source.PAGE_ID + ":unholy-vigour:v1008"
    assert payload_object(q.payload)["source_model_instance_id"] == bearer_id
    return session


def _reach_shooter(session: LocalGameSession) -> None:
    for i in range(4):
        q = begin(session)
        if q.decision_type == "select_shooting_unit":
            assert q.actor_id == "player-b"
            return
        option = {
            "start_mission_action": "continue_to_shooting",
            "use_stratagem": "decline_stratagem_window",
        }[q.decision_type]
        assert option in [o.option_id for o in q.options]
        choose(session, option, result_id=f"lead-{i}")
    raise AssertionError("Expected the opponent to select a shooting unit")


def test_daemonic_lord_near_beast_with_infantry_outside_three() -> None:
    life, units = _defensive_scene(changecaster_x=17.15)
    assert life.state is not None
    ids = {key: unit.unit_instance_id for key, unit in units.items()}
    models = {key: unit.own_models[0] for key, unit in units.items()}
    assert all(m.is_alive for m in models.values())
    assert "INFANTRY" in models["changecaster"].keywords
    assert "INFANTRY" not in models["beast"].keywords
    for key in ("changecaster", "beast"):
        assert "LEGIONES DAEMONICA" in models[key].faction_keywords
    positions: dict[str, GeometryModel] = {}
    for key, uid in ids.items():
        (positions[key],) = placed_alive_geometry_models_for_rules_unit(
            state=life.state, unit_instance_id=uid
        )
    gap = {key: positions["prince"].range_to(positions[key]) for key in ids if key != "prince"}
    assert 3 < gap["changecaster"] < 3.05
    assert 0 < gap["beast"] < 3
    assert 12 < gap["lord-of-change-1"] < 12.1
    print("measured", gap)
    session = _vigour_offer(life, models["prince"].model_instance_id)
    q = begin(session)
    (decline,) = [o.option_id for o in q.options if o.option_id.endswith(":decline")]
    choose(session, decline, result_id="decline-vigour")
    _reach_shooter(session)
    data = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(data)
    assert restored.to_persistence_payload() == data
    for current in (session, restored):
        state = current.lifecycle.state
        assert state is not None
        assert state.current_battle_phase == BattlePhase.SHOOTING
        context = ShootingTargetRestrictionContext(
            state=state,
            player_id="player-b",
            battle_round=state.battle_round,
            attacking_unit_instance_id=ids["lord-of-change-1"],
            target_unit_instance_id=ids["prince"],
            attacker_model_instance_id=models["lord-of-change-1"].model_instance_id,
        )
        bundle = runtime_content_bundle(current.lifecycle)
        registry = bundle.shooting_target_restriction_hook_registry
        assert any(
            binding.hook_id == "catalog-ir:conditional-ability:lone-operative"
            for binding in registry.all_bindings()
        )
        assert not registry.restrictions_for(context)
    artifact = session.replay_artifact(artifact_id="prince-outside-three")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert (
        replay.reproduced_decision_count
        == session.decision_record_count() - FORMATION_DECISIONS
        > 0
    )
    print("strict restore and exact replay", replay.reproduced_decision_count)


def _defensive_save(session: LocalGameSession, target: str) -> SaveOption:
    state = session.lifecycle.state
    assert state is not None
    units = {u.unit_instance_id: u for a in state.army_definitions for u in a.units}
    shooter = units["army-beta:belakor"]
    (attacker,) = shooter.own_models
    victim = units[f"army-alpha:{target}"]
    (model,) = victim.own_models
    (weapon,) = (
        profile
        for gear in session.lifecycle.config.army_catalog.wargear
        if gear.wargear_id == "000001148:betraying-shades"
        and gear.wargear_id in attacker.wargear_ids
        for profile in gear.weapon_profiles
        if profile.profile_id.endswith(":witchfire")
    )
    assert weapon.armor_penetration.raw == -2
    registry = runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    options = registry.modified_save_options(
        SaveOptionModifierContext(
            state=state,
            source_phase=BattlePhase.SHOOTING,
            attacking_unit_instance_id=shooter.unit_instance_id,
            attacker_model_instance_id=attacker.model_instance_id,
            weapon_profile=weapon,
            target_unit_instance_id=victim.unit_instance_id,
            allocated_model_instance_id=model.model_instance_id,
            save_options=save_options_for_model(model=model, armor_penetration=-2),
        )
    )
    best = mandatory_save_option(options)
    assert best is not None
    assert best.save_kind is SaveKind.INVULNERABLE
    return best


def _round_trip(session: LocalGameSession) -> LocalGameSession:
    data = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(data)
    assert restored.to_persistence_payload() == data
    return restored


def test_unholy_vigour_december_bearer_and_expiry() -> None:
    life, units = _defensive_scene(changecaster_x=17.2)
    original = _vigour_offer(life, units["prince"].own_models[0].model_instance_id)
    offer = begin(original)
    source_id = source.PAGE_ID + ":unholy-vigour:v1008"
    assert payload_object(offer.payload)["phase"] == "shooting"
    initial = _defensive_save(original, "prince")
    ally = _defensive_save(original, "changecaster")
    assert initial.target_number == 4
    for activate in (False, True):
        current = _round_trip(original)
        assert begin(current) == offer
        suffix = ":use" if activate else ":decline"
        (answer,) = [o.option_id for o in offer.options if o.option_id.endswith(suffix)]
        choose(current, answer, result_id="vigour" + suffix)
        _reach_shooter(current)
        current = _round_trip(current)
        assert _defensive_save(current, "changecaster") == ally
        active = events(current.lifecycle, CATALOG_ANY_PHASE_ONCE_PER_BATTLE_ACTIVATED_EVENT)
        if activate:
            (event,) = active
            receipt = payload_object(event.payload)
            assert receipt["source_rule_id"] == source_id
            assert (
                receipt["source_model_instance_id"]
                == payload_object(offer.payload)["source_model_instance_id"]
            )
            save = _defensive_save(current, "prince")
            assert save.target_number == 3
            assert any(source_id in actual for actual in save.source_rule_ids)
            controller = current.lifecycle.decision_controller
            (record,) = [r for r in controller.records if r.request == offer]
            for result, reason in (
                (record.result, "frequency_limit"),
                (replace(record.result, actor_id="player-b"), "actor_id"),
            ):
                invalid = invalid_any_phase_once_per_battle_status(
                    state=current.lifecycle.state,
                    decisions=controller,
                    request=offer,
                    result=result,
                )
                assert invalid is not None
                assert payload_object(invalid.payload)["field"] == reason
        else:
            assert not active
            assert (
                len(events(current.lifecycle, CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECLINED_EVENT))
                == 1
            )
            assert _defensive_save(current, "prince") == initial
        following = choose(current, "complete_shooting_phase", result_id="end" + suffix)
        final = _round_trip(current)
        assert final.lifecycle.state is not None
        assert final.lifecycle.state.current_battle_phase == BattlePhase.CHARGE
        assert _defensive_save(final, "prince") == initial
        assert _defensive_save(final, "changecaster") == ally
        if activate:
            assert following.decision_type == "select_charging_unit"
        else:
            assert following.decision_type == offer.decision_type
            assert following.actor_id == offer.actor_id
            data = payload_object(following.payload)
            assert data["phase"] == "charge"
            assert data["source_rule_id"] == source_id
            assert data["usage_key"] == payload_object(offer.payload)["usage_key"]
        replay = ReplayRunner.from_payload(
            final.replay_artifact(artifact_id="vigour" + suffix)
        ).run()
        assert replay.reproduced_exactly
        assert (
            replay.reproduced_decision_count
            == final.decision_record_count() - FORMATION_DECISIONS
            > 0
        )


def _movement_overwatch_offer(session: LocalGameSession) -> DecisionRequest:
    q = begin(session)
    assert q.decision_type == "resolve_sequencing_order"
    assert q.actor_id == "player-b"
    (commander,) = [
        o.option_id
        for o in q.options
        if o.option_id.startswith(
            "next:faction-app:chaos-daemons:datasheet:belakor:strategic-commander:"
        )
    ]
    q = choose(session, commander, result_id="react:0")
    assert q.decision_type == "select_faction_rule_battle_round_option"
    assert q.actor_id == "player-b"
    (form,) = [o.option_id for o in q.options if o.label == "Wreathed in Shadows (Aura, Psychic)"]
    q = choose(session, form, result_id="react:1")
    for phase in ("command", "movement"):
        assert q.decision_type == "select_catalog_any_phase_once_per_battle_ability"
        assert q.actor_id == "player-a"
        assert payload_object(q.payload)["phase"] == phase
        assert (
            payload_object(q.payload)["source_rule_id"] == source.PAGE_ID + ":unholy-vigour:v1008"
        )
        (decline,) = [o.option_id for o in q.options if o.option_id.endswith(":decline")]
        q = choose(session, decline, result_id=f"react:{session.decision_record_count()}")
    for key in ("beast", "changecaster", "prince"):
        assert q.decision_type == "select_movement_unit"
        assert q.actor_id == "player-a"
        q = choose(
            session, "army-alpha:" + key, result_id=f"react:{session.decision_record_count()}"
        )
        assert q.decision_type == "select_movement_action"
        assert payload_object(q.payload)["unit_instance_id"] == "army-alpha:" + key
        q = choose(
            session, "remain_stationary", result_id=f"react:{session.decision_record_count()}"
        )
    assert q.decision_type == "submit_stratagem_target_proposal"
    assert q.actor_id == "player-b"
    return q


def _prince_stealth(session: LocalGameSession, uid: str) -> JsonValue:
    state = session.lifecycle.state
    assert state is not None
    return rules_unit_stealth_sources(
        state=state,
        target_unit_instance_id=uid,
        runtime_modifier_registry=runtime_content_bundle(
            session.lifecycle
        ).runtime_modifier_registry,
    )


def test_prince_of_darkness_overwatch_selection() -> None:
    life, units = _defensive_scene(changecaster_x=17.15, overwatch=True)
    session = formation_session(life)
    q = _movement_overwatch_offer(session)
    state = life.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.MOVEMENT
    assert state.active_player_id == "player-a"
    assert state.command_point_total("player-b") == 2
    shooter = units["lord-of-change-1"].unit_instance_id
    target = units["prince"].unit_instance_id
    assert _prince_stealth(session, target) is None
    offer = payload_object(payload_object(q.payload)["proposal_request"])
    assert offer["actor_id"] == q.actor_id
    assert offer["request_id"] == q.request_id
    assert offer["target_binding"] is None
    catalog_record = payload_object(offer["catalog_record"])
    assert payload_object(catalog_record["definition"])["handler_id"] == "core:fire-overwatch"
    proposal = {
        k: offer[k] for k in ("proposal_kind", "context", "catalog_record", "effect_selection")
    }
    proposal["target_binding"] = validate_json_value(
        StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id="player-b",
            target_unit_instance_id=shooter,
        ).to_payload()
    )
    result = session.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="react:overwatch",
        payload=validate_json_value({"proposal": proposal}),
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    session = _round_trip(session)
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("player-b") == 1
    selected = state.out_of_phase_shooting_state
    assert selected is not None
    assert selected.source_rule_id == "core:fire-overwatch"
    assert selected.selected_unit_instance_id == shooter
    assert selected.source_decision_request_id == q.request_id
    assert selected.source_decision_result_id == "react:overwatch"
    (record,) = events(session.lifecycle, "shooting_unit_selected_effect_granted")
    data = payload_object(record.payload)
    assert data["phase"] == "movement"
    assert data["active_player_id"] == "player-a"
    assert data["player_id"] == "player-b"
    assert data["shooting_unit_instance_id"] == shooter
    assert data["request_id"] == q.request_id
    assert data["result_id"] == "react:overwatch"
    grant = payload_object(data["grant"])
    assert grant["source_id"] == source.SOURCE_ID
    effect = payload_object(data["persisting_effect"])
    assert effect["source_rule_id"] == source.SOURCE_ID
    assert effect["owner_player_id"] == "player-a"
    assert effect["target_unit_instance_ids"] == ["army-alpha:changecaster", target]
    for key in ("prince", "changecaster"):
        unit = units[key]
        stealth = payload_object(_prince_stealth(session, unit.unit_instance_id))
        assert stealth["sources"] == [
            {
                "binding_id": source.SOURCE_ID + ":stealth",
                "source_id": source.SOURCE_ID,
                "model_ids": [unit.own_models[0].model_instance_id],
            }
        ]
    # The Beast is within the aura but inside 12 inches of the selected shooter.
    assert _prince_stealth(session, units["beast"].unit_instance_id) is None
    assert _prince_stealth(session, shooter) is None
    modifiers = runtime_content_bundle(session.lifecycle).runtime_modifier_registry
    registry = modifiers.reaction_shooter_hooks
    assert registry is not None
    (hook,) = [h for h in registry.bindings if h.source_id == source.SOURCE_ID]
    context = ShootingUnitSelectedContext(
        state, "player-b", state.battle_round, shooter, q.request_id, "react:overwatch"
    )
    with pytest.raises(GameLifecycleError, match="matching out-of-phase"):
        replace(context, player_id="player-a")
    with pytest.raises(GameLifecycleError, match="source_id drift"):
        ShootingUnitSelectedHookRegistry.from_bindings(
            (replace(hook, source_id="foreign"),)
        ).grants_for(context)
    with pytest.raises(GameLifecycleError, match="unique"):
        ShootingUnitSelectedHookRegistry.from_bindings((hook, hook))
    with pytest.raises(GameLifecycleError, match="Invalid automatic reaction"):
        replace(
            modifiers,
            reaction_shooter_hooks=ShootingUnitSelectedHookRegistry.from_bindings(
                (replace(hook, applies_out_of_phase=False),)
            ),
        )
    request = begin(session)
    assert request.decision_type == "submit_shooting_declaration"
    assert request.actor_id == "player-b"
    (rod,) = [
        r
        for r in weapon_rows(request)
        if r["weapon_profile_id"] == "000001120:rod-of-sorcery:standard"
    ]
    result = submit(session, [rod], [target], "snap", result_id="react:fire")
    assert result.status_kind is not LifecycleStatusKind.INVALID
    q = begin(session)
    for _ in range(6):
        assert q.decision_type == "select_psychic_attack_modifier_ignores"
        assert q.actor_id == "player-b"
        assert payload_object(q.payload)["attacking_unit_instance_id"] == shooter
        status = session.submit_option(
            request_id=q.request_id,
            option_id="keep-all-modifiers",
            result_id=f"react:{session.decision_record_count()}",
        )
        if status.status_kind is LifecycleStatusKind.ADVANCED:
            status = session.advance_until_decision_or_terminal()
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, (
            status.status_kind,
            status.message,
            status.payload,
        )
        assert status.decision_request is not None
        q = status.decision_request
    if q.decision_type == "use_stratagem":
        assert q.actor_id == "player-a"
        assert any(
            o.option_id == "use-stratagem:command-reroll:target:" + target for o in q.options
        )
        q = choose(
            session,
            "decline_stratagem_window",
            result_id=f"react:{session.decision_record_count()}",
        )
    assert q.decision_type == "select_catalog_any_phase_once_per_battle_ability"
    assert payload_object(q.payload)["phase"] == "shooting"
    session = _round_trip(session)
    state = session.lifecycle.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.SHOOTING
    assert state.out_of_phase_shooting_state is None
    assert not any(e.source_rule_id == source.SOURCE_ID for e in state.persisting_effects)
    assert _prince_stealth(session, target) is None
    for event in (
        "out_of_phase_shooting_started",
        "shooting_unit_selected_effect_granted",
        "out_of_phase_shooting_declaration_accepted",
        "out_of_phase_shooting_completed",
    ):
        assert len(events(session.lifecycle, event)) == 1
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="prince-overwatch")
    ).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS
