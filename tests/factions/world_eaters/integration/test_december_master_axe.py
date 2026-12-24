"""A Master leading Berzerkers faces a solo enemy Master in the Fight phase."""

from dataclasses import replace
from typing import cast

from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.december_master import MASTER, WAR, roster
from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.psychic_modifier_helpers import pending_request
from tests.support.faction_batch01 import events

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.command_points import (
    CommandPointGainResult,
    CommandPointGainResultPayload,
    CommandPointGainStatus,
    CommandPointSourceKind,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import army_muster_request_from_player_army_list
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_master_v1008 as intake,
)

A = "player-a"
B = "player-b"
SOLO = "army-alpha:solo"
LEADER = "army-beta:master"
SQUAD = "khorne-berzerkers-1"


def duel(*, guard_front: bool = False, solo_first: bool = False) -> LocalGameSession:
    catalog, geo = prices.roster_catalog("berzerkers", detachment_id=WAR)
    attached = roster("berzerkers")
    original = attached.units[0]
    attacker = replace(original, selection=replace(original.selection, unit_selection_id="solo"))
    assert attached.warlord_selection is not None
    solo = replace(
        attached,
        army_list_id="solo-master",
        units=(attacker,),
        declared_total_points=60,
        warlord_selection=replace(attached.warlord_selection, unit_selection_id="solo"),
        attachment_declarations=(),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=catalog, army_list=army, army_id=aid, player_id=pid
        )
        for army, aid, pid in ((solo, "army-alpha", A), (attached, "army-beta", B))
    )
    layout = "purge-the-foe-vs-purge-the-foe-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id="purge-the-foe",
        defender_force_disposition_id="purge-the-foe",
    )
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="master-open",
        deployment_map_id="master-open",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    config = GameConfig(
        game_id="master-precision",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        mission_setup=mission,
        army_catalog=catalog,
        model_geometries=geo,
        army_muster_requests=requests,
        player_ids=(A, B),
        turn_order=(A, B) if solo_first else (B, A),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
    )
    lifecycle, _ = fight_lifecycle(
        game_id=config.game_id,
        alpha_unit_ids=("solo",),
        enemy_unit_ids=("master", SQUAD),
        origins={},
        poses_by_unit_key={
            "solo": (Pose.at(11.65 if guard_front else 10, 12),),
            "master": (Pose.at(16.7 if guard_front else 11.8, 12),),
            SQUAD: tuple(Pose.at(x, 12 + 1.5 * i) for x in (13.5, 15) for i in range(-2, 3)),
        },
        config=config,
        battle_phase=BattlePhase.FIGHT,
        record_deployment=True,
        turn_player_id=A if solo_first else B,
    )
    assert lifecycle.state is not None
    assert all(a.roster_legality_report.is_legal for a in lifecycle.state.army_definitions)
    return session_from_casualty_checkpoint(lifecycle)


def test_attached_master_axe_against_solo_character() -> None:
    game = duel()
    state = game.lifecycle.state
    assert state is not None
    owner = state.army_definition_for_player(B)
    foe = state.army_definition_for_player(A)
    assert owner is not None
    assert foe is not None
    (formation,) = owner.attached_units
    assert formation.leader_unit_instance_ids == (LEADER,)
    (master,) = owner.source_unit_by_id(LEADER).own_models
    (target,) = foe.source_unit_by_id(SOLO).own_models
    assert not foe.attached_units
    assert master.is_alive
    assert target.is_alive
    assert "CHARACTER" in target.keywords
    offered: list[str] = []
    for _ in range(35):
        request = pending_request(game)
        if events(game, "attack_sequence_completion_state_recorded"):
            break
        assert request.decision_type != "select_precision_allocation"
        if request.decision_type == "select_dice_reroll":
            # Result IDs enter deterministic history. Keep the final Wound decline
            # distinct so the first deferred mortal, not ordinary damage, kills.
            prefix = "master:wound" if len(offered) == 10 else "master"
            offered.append(_master_reroll(game, accept=False, prefix=prefix))
            continue
        submit_gameplay_request(game, request)
    else:
        raise AssertionError("Expected a single melee activation")
    (receipt,) = events(game, "attack_sequence_completion_state_recorded")
    sequence_id = receipt["sequence_id"]
    assert isinstance(sequence_id, str)
    sequence = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records, sequence_id=sequence_id
    )
    assert sequence.attacking_unit_instance_id == formation.attached_unit_instance_id
    assert sequence.source_phase == BattlePhase.FIGHT
    (pool,) = sequence.attack_pools
    assert pool.attacker_model_instance_id == master.model_instance_id
    assert pool.target_unit_instance_id == SOLO
    assert pool.weapon_profile_id == MASTER + ":axe-of-dismemberment:standard"
    assert set(pool.weapon_profile.keywords) == {
        WeaponKeyword.PRECISION,
        WeaponKeyword.DEVASTATING_WOUNDS,
    }
    assert pool.weapon_profile.abilities == (AbilityDescriptor.devastating_wounds(),)
    attacks = pool.weapon_profile.attack_profile
    assert attacks.source_fixed_value == 5
    (modifier,) = attacks.modifiers
    assert modifier.source_id == "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p7:relentless-rage"
    assert modifier.operand == 1
    assert attacks.fixed_attacks == pool.attacks == 6
    steps = events(game, "attack_sequence_step")
    assert sum(x["step"] == "hit" for x in steps) == 6
    assert sum(x["step"] == "critical_wound" for x in steps) == 2
    assert offered == ["attack_sequence.hit"] * 6 + ["attack_sequence.wound"] * 5
    assert offered.count("attack_sequence.wound") == sum(x["step"] == "wound" for x in steps) > 0
    assert len(events(game, "dice_reroll_declined")) == len(offered)
    assert not events(game, "dice_reroll_resolved")
    mortals: list[str] = []
    for step in steps:
        payload = step["payload"]
        assert isinstance(payload, dict)
        deferred = payload.get("deferred_mortal_wounds")
        if deferred is None:
            continue
        assert isinstance(deferred, dict)
        assert payload["saving_throw"] is None
        assert deferred["source_rule_id"] == "weapon-ability:devastating-wounds"
        assert deferred["source_model_instance_id"] == master.model_instance_id
        assert deferred["target_unit_instance_id"] == SOLO
        assert deferred["mortal_wounds"] == 2
        context = deferred["attack_context_id"]
        assert isinstance(context, str)
        mortals.append(context)
    assert len(mortals) == 2
    assert mortals[0] != mortals[1]
    applied = events(game, "devastating_wounds_mortal_wounds_applied")
    assert [row["attack_context_ids"] for row in applied] == [[x] for x in mortals]
    for row, lost in zip(applied, (0, 2), strict=True):
        application = row["mortal_wound_application"]
        assert isinstance(application, dict)
        assert application["spill_over"] is False
        assert application["remaining_mortal_wounds_lost"] == lost
    (death,) = events(game, "model_destroyed")
    assert death["destroying_player_id"] == B
    assert death["source_rules_unit_instance_id"] == formation.attached_unit_instance_id
    assert death["source_model_instance_id"] == master.model_instance_id
    assert death["model_instance_id"] == target.model_instance_id
    assert death["source_rule_id"] == "weapon-ability:devastating-wounds"
    assert death["sequence_id"] == sequence_id
    assert not any(
        rec.request.decision_type == "select_precision_allocation"
        for rec in game.lifecycle.decision_controller.records
    )
    checkpoint = game.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    print("Master axe", checkpoint["event_log_hash"])
    assert_exact_replay(game)

    _assert_worthy_skull(game)


def _assert_worthy_skull(game: LocalGameSession) -> None:
    state = game.lifecycle.state
    assert state is not None
    gains = [
        CommandPointGainResult.from_payload(cast(CommandPointGainResultPayload, event))
        for event in events(game, "command_points_gained")
        if event["source_id"] == intake.SHEET
    ]
    assert len(gains) == 1, (gains, state.command_point_ledger_for_player(B))
    (gain,) = gains
    assert gain.player_id == B
    assert gain.status is CommandPointGainStatus.APPLIED
    assert gain.applied_amount == gain.requested_amount == 1
    assert gain.source_kind is CommandPointSourceKind.OTHER
    assert gain.transaction is not None
    assert not gain.transaction.cap_exempt
    assert state.command_point_ledger_for_player(B).transactions.count(gain.transaction) == 1
    records = game.lifecycle.decision_controller.event_log.records
    (complete,) = [i for i, r in enumerate(records) if r.event_type == "attack_sequence_completed"]
    (credit,) = [
        i for i, r in enumerate(records) if r.event_type == "catalog_ir_command_point_gain_resolved"
    ]
    assert complete < credit
    (proof,) = events(game, "catalog_ir_command_point_gain_resolved")
    (death,) = events(game, "model_destroyed")
    assert proof["destroyed_model_instance_id"] == death["model_instance_id"]
    assert proof["source_model_instance_id"] == death["source_model_instance_id"]
    assert proof["source_rules_unit_instance_id"] == death["source_rules_unit_instance_id"]
    assert "destroyed_unit_instance_id" not in proof
    owner = state.army_definition_for_player(B)
    assert owner is not None
    assert proof["bearer_model_instance_id"] == owner.source_unit_by_id(LEADER).own_model_ids()[0]
    (casualty,) = (r for r in records if r.event_type == "model_destroyed")
    assert proof["model_destroyed_event_id"] == casualty.event_id
    assert proof["command_point_result"] == gain.to_payload()


def test_worthy_skull_for_berzerker_killing_enemy_master() -> None:
    game = duel(guard_front=True)
    state = game.lifecycle.state
    assert state is not None
    owner = state.army_definition_for_player(B)
    foe = state.army_definition_for_player(A)
    assert owner is not None
    assert foe is not None
    (formation,) = owner.attached_units
    assert formation.leader_unit_instance_ids == (LEADER,)
    (master,) = owner.source_unit_by_id(LEADER).own_models
    (victim,) = foe.source_unit_by_id(SOLO).own_models
    assert "CHARACTER" in victim.keywords
    guards = owner.source_unit_by_id("army-beta:" + SQUAD).own_model_ids()
    for _ in range(40):
        request = pending_request(game)
        if events(game, "attack_sequence_completion_state_recorded"):
            break
        submit_gameplay_request(game, request)
    else:
        raise AssertionError("Expected Berzerkers to finish their activation")
    (death,) = events(game, "model_destroyed")
    assert death["destroying_player_id"] == B
    assert death["source_rules_unit_instance_id"] == formation.attached_unit_instance_id
    assert death["source_model_instance_id"] in guards
    assert death["source_model_instance_id"] != master.model_instance_id
    assert death["model_instance_id"] == victim.model_instance_id
    assert_exact_replay(game)
    _assert_worthy_skull(game)


def test_worthy_skull_nonattack_destruction_and_cap() -> None:
    from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture

    game = duel()
    state = game.lifecycle.state
    assert state is not None
    source = state.army_definition_for_player(B)
    target = state.army_definition_for_player(A)
    assert source is not None
    assert target is not None
    (formation,) = source.attached_units
    (victim,) = target.source_unit_by_id(SOLO).own_models
    killer = source.source_unit_by_id("army-beta:" + SQUAD).own_model_ids()[0]
    gain = state.gain_command_points(
        player_id=B, amount=1, source_id="fixture:earlier", source_kind=CommandPointSourceKind.OTHER
    )
    assert gain.status is CommandPointGainStatus.APPLIED
    death = destroy_rule_model_for_fixture(
        state=state,
        decisions=game.lifecycle.decision_controller,
        model_id=victim.model_instance_id,
        destroying_player_id=B,
        source_unit_id=formation.attached_unit_instance_id,
        source_model_id=killer,
    )
    for _ in range(8):
        request = pending_request(game)
        if events(game, "command_points_gain_capped"):
            break
        assert request.decision_type not in {"select_fight_activation", "submit_melee_declaration"}
        submit_gameplay_request(game, request)
    assert not events(game, "attack_sequence_completed")
    (row,) = events(game, "command_points_gain_capped")
    result = CommandPointGainResult.from_payload(cast(CommandPointGainResultPayload, row))
    assert result.source_id == intake.SHEET
    assert result.status is CommandPointGainStatus.CAPPED
    assert result.applied_amount == 0
    assert result.requested_amount == 1
    assert result.transaction is None
    assert state.command_point_ledger_for_player(B).transactions == (gain.transaction,)
    (proof,) = events(game, "catalog_ir_command_point_gain_resolved")
    assert proof["model_destroyed_event_id"] == death.event_id
    assert proof["destroyed_model_instance_id"] == victim.model_instance_id
    assert proof["source_model_instance_id"] == killer
    assert proof["bearer_model_instance_id"] == source.source_unit_by_id(LEADER).own_model_ids()[0]


def test_worthy_skull_ignores_bodyguard_in_character_unit() -> None:
    from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture

    game = duel()
    state = game.lifecycle.state
    assert state is not None
    target = state.army_definition_for_player(B)
    source = state.army_definition_for_player(A)
    assert target is not None
    assert source is not None
    (killer,) = source.source_unit_by_id(SOLO).own_models
    victim = target.source_unit_by_id("army-beta:" + SQUAD).own_models[-1]
    assert "CHARACTER" not in victim.keywords
    destroy_rule_model_for_fixture(
        state=state,
        decisions=game.lifecycle.decision_controller,
        model_id=victim.model_instance_id,
        destroying_player_id=A,
        source_unit_id=SOLO,
        source_model_id=killer.model_instance_id,
    )
    from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind

    movers: set[str] = set()
    for _ in range(2):
        request = pending_request(game)
        assert request.decision_type == "submit_movement_proposal"
        move = MovementProposalRequest.from_decision_request_payload(request.payload)
        assert move.proposal_kind is ProposalKind.PILE_IN
        movers.add(move.unit_instance_id)
        submit_gameplay_request(game, request)
    assert movers == {SOLO, target.attached_units[0].attached_unit_instance_id}
    assert pending_request(game).decision_type == "select_fight_activation"
    assert not events(game, "catalog_ir_command_point_gain_resolved")
    assert state.command_point_total(A) == 0


def test_only_the_casualty_sentence_binds_to_the_model_keyword_gate() -> None:
    from warhammer40k_core.core.datasheet import CatalogAbilitySupport
    from warhammer40k_core.engine.ability_catalog import catalog_ability_records_from_catalog
    from warhammer40k_core.engine.catalog_command_point_support import destroyed_model_gain_keyword
    from warhammer40k_core.engine.catalog_rule_consumption import catalog_rule_clauses_from_record
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind
    from warhammer40k_core.rules.rule_ir import RuleTriggerKind

    (page,) = intake.source_audit().observations
    for roster_name in ("berzerkers", "vehicle-zerkers"):
        catalog, _ = prices.roster_catalog(roster_name, detachment_id=WAR)
        sheet = catalog.datasheet_by_id(MASTER)
        rerolls, gain = sheet.abilities[:2]
        assert rerolls.ability_id == MASTER + ":a-worthy-skull"
        assert rerolls.support is CatalogAbilitySupport.GENERIC_RULE_IR
        assert rerolls.rule_ir_payload is not None
        assert gain.ability_id == rerolls.ability_id + ":command-point"
        assert gain.support is CatalogAbilitySupport.GENERIC_RULE_IR
        assert gain.source_id == rerolls.source_id == intake.SHEET
        assert f"{rerolls.effect_description} {gain.effect_description}" in page.operative_text
        from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
            conditional_attack_reroll_descriptor_for_clause,
        )
        from warhammer40k_core.engine.catalog_rule_consumption import (
            catalog_rule_ir_consumers_for_clause,
        )

        records = [
            r for r in catalog_ability_records_from_catalog(catalog) if r.datasheet_id == MASTER
        ]
        assert len(records) == 2
        by_id = {r.definition.ability_id: r for r in records}
        record = by_id[gain.ability_id]
        (attack,) = catalog_rule_clauses_from_record(by_id[rerolls.ability_id])
        assert attack.source_span.text == rerolls.effect_description
        assert destroyed_model_gain_keyword(attack) is None
        descriptor = conditional_attack_reroll_descriptor_for_clause(attack)
        assert descriptor is not None
        assert descriptor.attack_kind == "melee"
        assert descriptor.source_scope == "this_model"
        assert descriptor.required_target_keywords == ("CHARACTER",)
        assert descriptor.roll_types == ("hit_roll", "wound_roll")
        from warhammer40k_core.rules.rule_ir import parameters_from_pairs

        keyword, constraint = attack.conditions
        monster = replace(
            keyword,
            parameters=parameters_from_pairs(
                (("gate_subject", "attack_target"), ("required_keyword_any", ("MONSTER",)))
            ),
        )
        for malformed in (
            replace(attack, conditions=(monster, constraint)),
            replace(attack, trigger=None),
            replace(attack, conditions=attack.conditions[:1]),
            replace(attack, conditions=attack.conditions[1:]),
            replace(attack, effects=attack.effects[:1]),
        ):
            assert conditional_attack_reroll_descriptor_for_clause(malformed) is None
            assert not catalog_rule_ir_consumers_for_clause(malformed)
        assert record.definition.ability_id == gain.ability_id
        assert record.definition.timing.trigger_kind is TimingTriggerKind.AFTER_MODEL_DESTROYED
        (clause,) = catalog_rule_clauses_from_record(record)
        assert clause.source_span.text == gain.effect_description
        assert destroyed_model_gain_keyword(clause) == "CHARACTER"
        assert clause.trigger is not None
        assert (
            destroyed_model_gain_keyword(
                replace(
                    clause, trigger=replace(clause.trigger, kind=RuleTriggerKind.UNIT_DESTROYED)
                )
            )
            is None
        )
        assert destroyed_model_gain_keyword(replace(clause, conditions=())) is None


def test_worthy_skull_funds_skulls() -> None:
    from warhammer40k_core.engine.faction_content.common import payload_object
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import army_rule
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband import (  # noqa: E501
        skulls_for_the_skull_throne as skulls,
    )
    from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID

    game = duel(guard_front=True)
    state = game.lifecycle.state
    assert state is not None
    assert state.command_point_total(B) == 0
    owner = state.army_definition_for_player(B)
    assert owner is not None
    (formation,) = owner.attached_units
    target = formation.attached_unit_instance_id
    paid = f"use-stratagem:{skulls.STRATAGEM_ID}:target:{target}"
    for _ in range(40):
        request = pending_request(game)
        assert request.decision_type != "select_dice_reroll"
        if any(option.option_id == paid for option in request.options):
            break
        assert not events(game, "attack_sequence_completion_state_recorded"), request
        submit_gameplay_request(game, request)
    else:
        raise AssertionError("Missing paid Skulls window")
    _assert_worthy_skull(game)
    assert state.command_point_total(B) == 1
    assert request.actor_id == B
    assert {option.option_id for option in request.options} == {
        paid,
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    }
    context = payload_object(payload_object(request.payload)["stratagem_context"])
    trigger = payload_object(context["trigger_payload"])
    (proof,) = events(game, "catalog_ir_command_point_gain_resolved")
    assert trigger[skulls.TRIGGER_EVENT_ID] == proof["model_destroyed_event_id"]
    assert trigger[skulls.DESTROYING_UNITS] == [target]
    status = game.submit_option(
        request_id=request.request_id, result_id="paid-skulls", option_id=paid
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    assert state.command_point_total(B) == 0
    pending = pending_request(game)
    assert pending.decision_type == "select_model_destroyed_rule_option"
    (rolled,) = events(game, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)
    assert rolled[skulls.TRIGGER_EVENT_ID] == proof["model_destroyed_event_id"]
    assert rolled["bloodshed_points_spent"] == 1
    status = game.submit_option(
        request_id=pending.request_id,
        result_id="skulls-blessing",
        option_id=pending.options[0].option_id,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    _assert_worthy_skull(game)
    assert_exact_replay(game)


def _master_reroll(game: LocalGameSession, *, accept: bool, prefix: str = "master") -> str:
    from warhammer40k_core.engine.faction_content.common import payload_object

    request = pending_request(game)
    assert request.actor_id == B
    assert request.decision_type == "select_dice_reroll"
    assert [o.option_id for o in request.options] == ["decline", "reroll:0"]
    payload = payload_object(request.payload)
    roll = payload["roll_type"]
    assert isinstance(roll, str)
    assert roll in ("attack_sequence.hit", "attack_sequence.wound")
    source = payload_object(payload_object(payload["attack_context"])["source_payload"])
    assert source["effect_kind"] == "catalog_conditional_attack_reroll"
    assert source["source_rule_id"] == intake.SHEET
    assert source["source_unit_instance_id"] == LEADER
    assert source["source_scope"] == "this_model"
    assert source["attack_kind"] == "melee"
    assert source["required_target_keywords"] == ["CHARACTER"]
    assert source["roll_type"] == roll.split(".")[1] + "_roll"
    result = game.submit_option(
        request_id=request.request_id,
        result_id=f"{prefix}:{request.request_id}",
        option_id="reroll:0" if accept else "decline",
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.to_payload()
    return roll


def test_master_accepts_hit_and_wound_rerolls() -> None:
    from warhammer40k_core.core.dice import DiceRollState, DiceRollStatePayload

    game = duel()
    accepted: dict[str, str] = {}
    for _ in range(32):
        request = pending_request(game)
        assert not events(game, "attack_sequence_completed")
        if request.decision_type != "select_dice_reroll":
            submit_gameplay_request(game, request)
            continue
        assert isinstance(request.payload, dict)
        roll = request.payload["roll_type"]
        assert isinstance(roll, str)
        if roll in accepted:
            _master_reroll(game, accept=False)
            continue
        game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
        assert pending_request(game) == request
        accepted[_master_reroll(game, accept=True)] = request.request_id
        if len(accepted) == 2:
            break
    assert set(accepted) == {"attack_sequence.hit", "attack_sequence.wound"}
    resolved = events(game, "dice_reroll_resolved")
    assert len(resolved) == 2
    for row in resolved:
        dice = DiceRollState.from_payload(cast(DiceRollStatePayload, row))
        (reroll,) = dice.rerolls
        assert reroll.request_id == accepted.pop(dice.original_result.spec.roll_type)
        assert reroll.selected_indices == (0,)
        assert dice.current_values == reroll.replacement_result.values
    assert not accepted
    assert_exact_replay(game)


def test_master_only_melee_rerolls_against_character_units() -> None:
    from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle

    from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext
    from warhammer40k_core.engine.shooting_types import ShootingType

    game = duel()
    state = game.lifecycle.state
    assert state is not None
    catalog = game.lifecycle.config.army_catalog
    assert catalog is not None
    owner = state.army_definition_for_player(B)
    opponent = state.army_definition_for_player(A)
    assert owner is not None
    assert opponent is not None
    (formation,) = owner.attached_units
    (master,) = owner.source_unit_by_id(LEADER).own_model_ids()
    guard = owner.source_unit_by_id("army-beta:" + SQUAD).own_model_ids()[0]
    (foe,) = opponent.source_unit_by_id(SOLO).own_model_ids()
    lookup = _runtime_content_bundle(
        game.lifecycle
    ).runtime_modifier_registry.attack_reroll_permission_contexts
    (pistol,) = next(
        w.weapon_profiles for w in catalog.wargear if w.wargear_id == MASTER + ":bolt-pistol"
    )
    (axe,) = next(
        w.weapon_profiles
        for w in catalog.wargear
        if w.wargear_id == MASTER + ":axe-of-dismemberment"
    )
    for roll in ("attack_sequence.hit", "attack_sequence.wound"):
        context = AttackRerollPermissionContext(
            state=state,
            player_id=B,
            attacking_unit_instance_id=formation.attached_unit_instance_id,
            attacker_model_instance_id=master,
            target_unit_instance_id=SOLO,
            source_phase=BattlePhase.FIGHT,
            roll_type=roll,
            timing_window=roll,
            weapon_profile=axe,
        )
        (grant,) = lookup(context)
        assert not grant.permission.mandatory
        assert lookup(replace(context, weapon_profile=None)) == (
            (grant,) if roll == "attack_sequence.wound" else ()
        )
        assert not lookup(replace(context, attacker_model_instance_id=guard))
        assert not lookup(replace(context, player_id=A))
        assert not lookup(replace(context, weapon_profile=pistol))
        assert not lookup(
            replace(
                context,
                source_phase=BattlePhase.SHOOTING,
                weapon_profile=pistol,
                shooting_type=ShootingType.NORMAL,
            )
        )
        (reverse,) = lookup(
            replace(
                context,
                player_id=A,
                attacking_unit_instance_id=SOLO,
                attacker_model_instance_id=foe,
                target_unit_instance_id=formation.attached_unit_instance_id,
            )
        )
        assert reverse.permission.owning_player_id == A


def test_worthy_skull_precision_casualty_with_living_bodyguard() -> None:
    """The victim is a CHARACTER model even when its formation survives."""
    game = duel(solo_first=True)
    state = game.lifecycle.state
    assert state is not None
    owner = state.army_definition_for_player(A)
    target = state.army_definition_for_player(B)
    assert owner is not None
    assert target is not None
    (killer,) = owner.source_unit_by_id(SOLO).own_model_ids()
    (victim,) = target.source_unit_by_id(LEADER).own_models
    assert "CHARACTER" in victim.keywords
    (formation,) = target.attached_units
    assert formation.leader_unit_instance_ids == (LEADER,)
    selected = False
    for _ in range(48):
        request = pending_request(game)
        if events(game, "catalog_ir_command_point_gain_resolved"):
            break
        assert not events(game, "attack_sequence_completion_state_recorded")
        if request.decision_type == "select_precision_allocation":
            assert request.actor_id == A
            option = "allocation-group:character:" + victim.model_instance_id
            assert [o.option_id for o in request.options] == [option, "decline_precision"]
            game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
            assert pending_request(game) == request
            selected = True
        elif request.decision_type == "select_dice_reroll":
            assert request.actor_id == A
            assert isinstance(request.payload, dict)
            option = "reroll:0" if request.payload["current_values"] in ([1], [2]) else "decline"
        else:
            submit_gameplay_request(game, request)
            continue
        status = game.submit_option(
            request_id=request.request_id, result_id="axe:" + request.request_id, option_id=option
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    else:
        raise AssertionError("Missing CP credit for the Precision casualty")
    assert selected
    state = game.lifecycle.state
    assert state is not None
    target = state.army_definition_for_player(B)
    assert target is not None
    assert not target.source_unit_by_id(LEADER).alive_own_models()
    assert target.source_unit_by_id("army-beta:" + SQUAD).alive_own_models()
    records = game.lifecycle.decision_controller.event_log.records
    (death,) = (
        r
        for r in records
        if r.event_type == "model_destroyed"
        and isinstance(r.payload, dict)
        and r.payload["model_instance_id"] == victim.model_instance_id
    )
    (complete,) = (r for r in records if r.event_type == "attack_sequence_completed")
    (credit,) = (r for r in records if r.event_type == "catalog_ir_command_point_gain_resolved")
    assert records.index(death) < records.index(complete) < records.index(credit)
    assert isinstance(death.payload, dict)
    assert death.payload["source_model_instance_id"] == killer
    proof = credit.payload
    assert isinstance(proof, dict)
    assert proof["model_destroyed_event_id"] == death.event_id
    assert proof["destroyed_model_instance_id"] == victim.model_instance_id
    assert "destroyed_unit_instance_id" not in proof
    assert proof["source_rules_unit_instance_id"] == SOLO
    assert proof["source_model_instance_id"] == proof["bearer_model_instance_id"] == killer
    gain = CommandPointGainResult.from_payload(
        cast(CommandPointGainResultPayload, proof["command_point_result"])
    )
    assert gain.status is CommandPointGainStatus.APPLIED
    assert gain.player_id == A
    assert gain.source_id == intake.SHEET
    assert gain.applied_amount == gain.requested_amount == 1
    assert gain.source_kind is CommandPointSourceKind.OTHER
    assert gain.transaction is not None
    assert not gain.transaction.cap_exempt
    assert state.command_point_ledger_for_player(A).transactions == (gain.transaction,)
    assert state.command_point_total(B) == 0
    assert_exact_replay(game)
