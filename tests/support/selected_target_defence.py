"""Native selected-target defensive responses on analytical component models."""

from dataclasses import dataclass, replace

from tests.phase13b_shooting_declaration_helpers import _compact_intercessor_catalog
from tests.phase15c_fight_order_helpers import fight_config, fight_lifecycle
from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.faction_batch01 import events
from tests.support.section04_fixtures import choose, shooting_request, weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section12_fixtures import begin, declare, decline_moves, select_fight

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor, DatasheetKeywordSet
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.faction import ArmyRuleDefinition, FactionDefinition
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems_generic_metadata import stratagem_turn_unavailable_reason
from warhammer40k_core.engine.stratagems_model import StratagemEligibilityContext
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.reactive_move_v1008 import (
    ReactiveMove,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.sticky_v1008 import StickyProfile
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.target_profile_v1008 import (
    TargetProfile,
)

LEADER = "core-character-leader"
A = "player-a"
B = "player-b"


@dataclass(frozen=True)
class Defence:
    scenario: str
    faction_id: str
    faction_keyword: str
    faction_source: str
    detachment: str
    card: str
    keyword: str | None
    required_faction: tuple[str, ...]
    ir_hash: str
    max_prior_windows: int = 2
    other_keywords: tuple[str, ...] = ("INFANTRY",)
    army_keywords: tuple[str, ...] = ()
    army_rules: tuple[ArmyRuleDefinition, ...] = ()
    exclusions: tuple[str, ...] = ()
    alternatives: tuple[str, ...] = ()
    eligible_name: str = "Eligible"

    @property
    def source(self) -> str:
        return (
            "gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:"
            f"{self.faction_id}:{self.detachment}:{self.card}"
        )


def defence_session(
    spec: Defence,
    phase: BattlePhase,
    *,
    active: str = B,
    alternate: DatasheetKeywordSet | None = None,
    allies: tuple[FactionDefinition, ...] = (),
    ally_abilities: tuple[DatasheetAbilityDescriptor, ...] = (),
    profile: TargetProfile | ReactiveMove | StickyProfile | None = None,
    in_position: bool = True,
    rifle: tuple[int, int] | None = None,
    second_attacker: bool = False,
    second_origin: Pose | None = None,
    movement_origins: dict[str, Pose] | None = None,
    alternate_name: str = "Ordinary",
    partial_terrain: bool = False,
    initial_cp: int | None = None,
) -> LocalGameSession:
    base = _compact_intercessor_catalog(ArmyCatalog.phase9a_canonical_content_pack())
    if rifle is not None:
        from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
        from warhammer40k_core.core.count_profiles import DamageProfile

        ap, damage = rifle
        weapon = next(w for w in base.wargear if w.wargear_id == "core-bolt-rifle")
        updated = replace(
            weapon.weapon_profiles[0],
            armor_penetration=CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, ap),
            damage_profile=DamageProfile.fixed(damage),
        )
        base = replace(
            base,
            wargear=tuple(
                replace(w, weapon_profiles=(updated,)) if w is weapon else w for w in base.wargear
            ),
        )
    blade = base.datasheet_by_id(LEADER)
    eligible = replace(
        blade,
        datasheet_id="component:eligible",
        name=spec.eligible_name,
        keywords=DatasheetKeywordSet(
            keywords=tuple(
                sorted(set(spec.other_keywords) | ({spec.keyword} if spec.keyword else set()))
            ),
            faction_keywords=(spec.faction_keyword,),
        ),
        abilities=(),
        attachment_eligibilities=(),
        source_ids=("fixture:eligible",),
    )
    if partial_terrain:
        assert isinstance(profile, TargetProfile)
        assert profile.terrain
        assert in_position
        eligible = replace(eligible, composition=(replace(eligible.composition[0], max_models=2),))
    other = replace(
        eligible,
        datasheet_id="component:ordinary",
        name=alternate_name,
        abilities=ally_abilities,
        keywords=alternate if alternate is not None else eligible.keywords,
        source_ids=("fixture:ordinary",),
    )
    faction = FactionDefinition(
        faction_id=spec.faction_id,
        name=spec.faction_id,
        army_rule_ids=tuple(r.rule_id for r in spec.army_rules),
        faction_keywords=(spec.faction_keyword, *spec.army_keywords),
        source_ids=(spec.faction_source,),
    )
    detachment = DetachmentDefinition(
        canonical_detachment_id=spec.detachment,
        detachment_id=spec.detachment,
        name=spec.detachment,
        faction_id=spec.faction_id,
        detachment_point_cost=2,
        unit_datasheet_ids=(eligible.datasheet_id,)
        if allies
        else (eligible.datasheet_id, other.datasheet_id),
        force_disposition_ids=("purge-the-foe",),
        source_ids=("fixture:eligible",) if profile is None else (profile.parent,),
        stratagem_ids=() if profile is None else (profile.card.stratagem_id,),
    )
    catalog = replace(
        base,
        datasheets=(*base.datasheets, eligible, other),
        army_rules=(*base.army_rules, *spec.army_rules),
        factions=(*base.factions, faction, *allies),
        detachments=(*base.detachments, detachment),
        stratagems=base.stratagems if profile is None else (*base.stratagems, profile.card),
    )
    fight = phase is BattlePhase.FIGHT
    enemies = ("enemy", "second") if second_attacker else ("enemy",)
    config = fight_config(
        game_id=spec.scenario + "-" + phase.value,
        alpha_unit_ids=("target", "idle"),
        enemy_unit_ids=enemies,
        datasheet_id=LEADER,
        model_profile_id=LEADER,
        model_count=1,
        alpha_unit_specs={
            "target": (
                (eligible if alternate is None else other).datasheet_id,
                LEADER,
                2 if partial_terrain else 1,
            ),
            "idle": (eligible.datasheet_id, LEADER, 1),
        },
        enemy_unit_specs=dict.fromkeys(
            enemies,
            (LEADER, LEADER, 1)
            if fight
            else ("core-intercessor-like-infantry", "core-intercessor-like", 1),
        ),
        catalog=catalog,
        alpha_faction_id=spec.faction_id,
        alpha_detachment_ids=(spec.detachment,),
    )
    origins = {
        "enemy": Pose.at(10, 10),
        "target": Pose.at(12 if fight else 19, 10),
        "idle": Pose.at(19, 21),
    }
    if isinstance(profile, TargetProfile) and in_position:
        mission = config.mission_setup
        assert mission is not None
        x = 12 if fight else 19
        if profile.objective:
            mission = replace(
                mission,
                objective_markers=(replace(mission.objective_markers[0], x_inches=x, y_inches=12),),
            )
        if profile.terrain:
            from warhammer40k_core.engine.mission_setup import MissionSetup
            from warhammer40k_core.rules.mission_pack_import import (
                warhammer_event_companion_2026_07_mission_pack,
            )

            mission = MissionSetup.from_mission_pack(
                mission_pack=warhammer_event_companion_2026_07_mission_pack(),
                mission_pool_entry_id=mission.mission_pool_entry_id,
                attacker_player_id=A,
                defender_player_id=B,
                attacker_force_disposition_id="purge-the-foe",
                defender_force_disposition_id="purge-the-foe",
            )
            from warhammer40k_core.engine.mission_state_validation import (
                runtime_ruleset_descriptor_for_mission_setup,
            )

            config = replace(
                config,
                ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
                    mission, rules_overlay_ids=()
                ),
                mission_setup=mission,
            )
            origins = {
                "enemy": Pose.at(17, 37),
                "target": Pose.at(12.6, 37),
                "idle": Pose.at(16, 43),
            }
        config = replace(config, mission_setup=mission)
    if second_attacker:
        origins["second"] = Pose.at(10, 15) if second_origin is None else second_origin
    if movement_origins is not None:
        assert phase is BattlePhase.MOVEMENT
        assert movement_origins.keys() == origins.keys()
        origins = movement_origins
    life, _ = fight_lifecycle(
        game_id=config.game_id,
        battle_phase=phase,
        record_deployment=phase is BattlePhase.MOVEMENT,
        turn_player_id=active,
        alpha_unit_ids=("target", "idle"),
        enemy_unit_ids=enemies,
        origins=origins,
        poses_by_unit_key={
            key: (origin, Pose.at(12.6, 39.2)) if key == "target" else (origin,)
            for key, origin in origins.items()
        }
        if partial_terrain
        else None,
        fights_first_unit_keys=("enemy",) if fight else (),
        config=config,
    )
    assert life.state is not None
    amount = 1 if profile is None else profile.cost
    if initial_cp != 0:
        grant_cp(life.state, player_id=A, amount=amount if initial_cp is None else initial_cp)
    return LocalGameSession(life)


def declare_target_attack(spec: Defence, game: LocalGameSession, phase: BattlePhase) -> None:
    if phase is BattlePhase.FIGHT:
        request = decline_moves(game)
        assert request.decision_type == "select_fight_activation", request.decision_type
        select_fight(game, "army-beta:enemy")
        assert decline_moves(game).decision_type == "submit_melee_declaration"
        status = declare(game)
    else:
        request = begin(game)
        for _ in range(spec.max_prior_windows):
            if request.decision_type != "use_stratagem":
                break
            assert request.actor_id == A
            assert not any(spec.card in option.option_id for option in request.options)
            choose(game, request, "decline_stratagem_window")
            request = begin(game)
        assert request.decision_type == "select_shooting_unit", request.decision_type
        declaration = shooting_request(game, "army-beta:enemy")
        assert declaration.decision_type == "submit_shooting_declaration", (
            declaration.decision_type,
            [o.option_id for o in declaration.options],
        )
        status = submit(game, [weapon_rows(declaration)[0]], ["army-alpha:target"], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message


def assert_no_offer(
    spec: Defence,
    phase: BattlePhase,
    alternate: DatasheetKeywordSet,
    *,
    allies: tuple[FactionDefinition, ...] = (),
    ally_abilities: tuple[DatasheetAbilityDescriptor, ...] = (),
) -> None:
    game = defence_session(
        spec, phase, alternate=alternate, allies=allies, ally_abilities=ally_abilities
    )
    declare_target_attack(spec, game, phase)
    request = begin(game)
    for _ in range(4):
        assert not [o.option_id for o in request.options if spec.card in o.option_id]
        if events(game, "attack_sequence_step"):
            break
        assert request.decision_type == "use_stratagem"
        choose(game, request, "decline_stratagem_window")
        request = begin(game)
    assert any(row["step"] == "hit" for row in events(game, "attack_sequence_step"))
    state = game.lifecycle.state
    assert state is not None
    assert state.command_point_total(A) == 1


def assert_defence(
    spec: Defence,
    phase: BattlePhase,
    active: str,
    *,
    expect_reaction: bool = False,
    expected_next_turn: tuple[str, int] | None = None,
) -> None:
    game = defence_session(spec, phase, active=active)
    option = f"use-stratagem:{spec.card}:target:army-alpha:target"
    declare_target_attack(spec, game, phase)
    request = begin(game)
    assert request.actor_id == A
    assert request.decision_type == "use_stratagem"
    assert [o.option_id for o in request.options if spec.card in o.option_id] == [option]
    assert not events(game, "attack_sequence_step")
    saved = game.to_persistence_payload()
    game = LocalGameSession.from_persistence_payload(saved)
    assert begin(game) == request
    before = game.lifecycle.state
    assert before is not None
    assert before.command_point_total(A) == 1
    choose(game, request, option)
    pending = begin(game)
    (spend,) = events(game, "command_points_spent")
    (use,) = events(game, "stratagem_used")
    assert spend["player_id"] == use["player_id"] == A
    assert use["stratagem_id"] == spec.card
    assert use["source_id"] == spec.source
    assert spend["source_id"] == use["use_id"]
    assert spend["status"] == "applied"
    assert spend["requested_amount"] == spend["applied_amount"] == 1
    assert spend["battle_round"] == 1
    if expect_reaction:
        assert pending.actor_id == A
        assert pending.decision_type == "select_triggered_movement"
        assert {o.option_id for o in pending.options} == {
            "decline_triggered_movement",
            "triggered:army-alpha:target",
        }
        choose(game, pending, "decline_triggered_movement")
        pending = begin(game)
    state = game.lifecycle.state
    assert state is not None
    if expected_next_turn is not None:
        actor, battle_round = expected_next_turn
        assert pending.actor_id == actor
        assert pending.decision_type == "select_movement_unit"
        assert state.battle_round == battle_round
        assert state.current_battle_phase is BattlePhase.MOVEMENT
        (destroyed,) = events(game, "model_destroyed")
        assert destroyed["phase"] == "fight"
        assert destroyed["battle_round"] == 1
        (gain,) = (g for g in events(game, "command_points_gained") if g["player_id"] == A)
        assert gain["source_kind"] == "command_phase_start"
        assert gain["battle_round"] == battle_round
        assert gain["applied_amount"] == state.command_point_total(A) == 1
    else:
        assert state.command_point_total(A) == 0
    hits = [row["payload"] for row in events(game, "attack_sequence_step") if row["step"] == "hit"]
    assert hits
    if phase is BattlePhase.SHOOTING:
        assert len(hits) == 3
        assert state.current_battle_phase is BattlePhase.CHARGE
        assert not any(
            effect.source_rule_id == spec.source
            for effect in state.persisting_effects_for_unit("army-alpha:target")
        )
    for hit in hits:
        assert isinstance(hit, dict)
        assert hit["modifier"] == hit["capped_modifier"] == -1
        raw = hit["unmodified_roll"]
        assert isinstance(raw, int)
        assert hit["final_roll"] == max(1, raw - 1)
    replay = ReplayRunner.from_payload(game.replay_artifact(artifact_id=spec.scenario)).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == game.decision_record_count() > 0


def assert_source_and_turn(spec: Defence) -> None:
    game = defence_session(spec, BattlePhase.SHOOTING)
    state = game.lifecycle.state
    assert state is not None
    index = runtime_content_bundle(game.lifecycle).stratagem_indexes_by_player_id[A]
    trigger = TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET
    cards = [
        r.definition for r in index.records_for(trigger) if r.definition.stratagem_id == spec.card
    ]
    assert len(cards) == 2
    assert {c.timing.phase for c in cards} == {BattlePhase.SHOOTING, BattlePhase.FIGHT}
    for card in cards:
        assert card.source_id == spec.source
        assert card.command_point_cost == 1
        assert card.target_spec.target_policy_id == "selected_target_unit"
        assert card.target_spec.required_keywords == ((spec.keyword,) if spec.keyword else ())
        assert card.target_spec.required_keywords_any == spec.alternatives
        assert card.target_spec.excluded_keywords == spec.exclusions
        assert card.target_spec.required_faction_keywords == spec.required_faction
        assert isinstance(card.effect_payload, dict)
        ir = card.effect_payload["rule_ir"]
        assert isinstance(ir, dict)
        assert ir["ir_hash"] == spec.ir_hash
        assert ir["source_id"] == spec.source
        clauses = ir["clauses"]
        assert isinstance(clauses, list)
        _, effect = clauses
        assert isinstance(effect, dict)
        duration = effect["duration"]
        assert isinstance(duration, dict)
        assert duration["kind"] == "until_timing_endpoint"
        assert duration["parameters"] == [{"key": "endpoint", "value": "phase"}]
        assert card.timing.phase is not None
        context = StratagemEligibilityContext.from_state(
            state=state, player_id=A, trigger_kind=trigger
        )
        for player in (A, B):
            error = stratagem_turn_unavailable_reason(
                definition=card,
                context=replace(context, phase=card.timing.phase, active_player_id=player),
            )
            assert error == (
                "stratagem_requires_opponent_turn"
                if player == A and card.timing.phase is BattlePhase.SHOOTING
                else None
            )
