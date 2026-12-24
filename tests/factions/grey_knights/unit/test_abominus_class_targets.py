"""Sanctic activation and paid Wound queries for v1008 batch08[25] rows 81-100.

The shooter is an analytical Phase 9 carrier with batch16[94] Dreadknight
keywords. Batch15[123] supplies the allied Warglaive keywords for the offer controls.
Enemies use canonical Phase 9 or issued Cavalcade profiles.
"""

from dataclasses import replace

import pytest

from tests.phase13b_shooting_declaration_helpers import _compact_intercessor_catalog
from tests.phase15c_fight_order_helpers import fight_config, fight_lifecycle
from tests.support.cavalcade_detachment_fixtures import grant_cp, runtime_content_bundle
from tests.support.section04_fixtures import choose, pending
from tests.support.section12_fixtures import begin, submit_move
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.core.modifiers import RollModifierOperation
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.grey_knights import (
    army_rule as grey_knights,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.imperial_knights import (
    army_rule as knights,
)
from warhammer40k_core.engine.list_validation import freeblades_datasheet_allowed_for_faction
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import WoundRollModifierContext
from warhammer40k_core.engine.stratagems_generic_metadata import stratagem_turn_unavailable_reason
from warhammer40k_core.engine.stratagems_model import StratagemEligibilityContext
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_cavalcade_2026_11,
    faction_detachments_2026_27,
)

A, B = "player-a", "player-b"
DETACHMENT = "sanctic-spearhead"
CARD = "000010361003"
SOURCE = (
    f"gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:grey-knights:{DETACHMENT}:{CARD}"
)
OPTION = f"use-stratagem:{CARD}:target:army-alpha:"


def _session(
    enemy: str,
    *,
    phase: BattlePhase = BattlePhase.SHOOTING,
    active: str = A,
    allied: bool = False,
    paired: bool = False,
    split_volley: bool = False,
) -> LocalGameSession:
    (row,) = (
        r for r in faction_detachments_2026_27.detachment_rows() if r.detachment_id == DETACHMENT
    )
    assert row.faction_id == "grey-knights"
    assert row.force_disposition_id == "priority-assets"
    assert row.detachment_point_cost == 2
    faction = FactionDefinition(
        faction_id=row.faction_id,
        name="Grey Knights",
        faction_keywords=("GREY KNIGHTS", "IMPERIUM"),
        source_ids=(grey_knights.SOURCE_RULE_ID,),
    )
    base = _compact_intercessor_catalog(ArmyCatalog.phase9a_canonical_content_pack())
    shooting = phase is BattlePhase.SHOOTING
    sheet = "core-intercessor-like-infantry" if shooting else "core-character-leader"
    profile = "core-intercessor-like" if shooting else sheet
    native = replace(
        base.datasheet_by_id(sheet),
        datasheet_id="component:dreadknight",
        name="Dreadknight keyword control",
        keywords=DatasheetKeywordSet(
            keywords=("IMPERIUM", "NEMESIS DREADKNIGHT", "PSYKER", "VEHICLE", "WALKER"),
            faction_keywords=("GREY KNIGHTS",),
        ),
        abilities=(),
        attachment_eligibilities=(),
        source_ids=("fixture:dreadknight",),
    )
    detachment = DetachmentDefinition(
        canonical_detachment_id=DETACHMENT,
        detachment_id=DETACHMENT,
        name=row.name,
        faction_id=row.faction_id,
        detachment_point_cost=row.detachment_point_cost,
        unit_datasheet_ids=(native.datasheet_id,),
        force_disposition_ids=(row.force_disposition_id,),
        source_ids=row.source_ids,
    )
    monster = enemy == "000002582"
    opponent = chaos_daemons_cavalcade_2026_11.catalog_package().army_catalog if monster else base
    rifle = tuple(item for item in base.wargear if item.wargear_id == "core-bolt-rifle")
    ours: tuple[str, ...] = ("native",)
    theirs: tuple[str, ...] = ("left",)
    x = 19 if shooting else (13.25 if enemy == "core-transport" else 12)
    origins = {"native": Pose.at(10, 10), "left": Pose.at(x, 10)}
    specs = {"native": (native.datasheet_id, profile, 1)}
    if split_volley:
        assert shooting
        assert active == A
        assert not allied
        assert not paired
        assert enemy == "core-transport"
        specs["native"] = (native.datasheet_id, profile, 2)
        theirs = ("left", "infantry")
        origins["infantry"] = Pose.at(19, 16)
    if paired:
        assert not allied
        assert not shooting
        assert enemy == "core-transport"
        ours = (*ours, "second")
        theirs = (*theirs, "right")
        origins.update(second=Pose.at(10, 22), right=Pose.at(x, 22))
        specs["second"] = specs["native"]
    if allied:
        ally = FactionDefinition(
            faction_id="imperial-knights",
            name="Imperial Knights",
            faction_keywords=("IMPERIAL KNIGHTS",),
            source_ids=(knights.SOURCE_RULE_ID,),
        )
        armiger = replace(
            native,
            datasheet_id="component:armiger",
            name="Warglaive keyword control",
            keywords=DatasheetKeywordSet(
                keywords=("ARMIGER", "IMPERIUM", "VEHICLE", "WALKER", "WARGLAIVE"),
                faction_keywords=("IMPERIAL KNIGHTS",),
            ),
            source_ids=("fixture:armiger",),
        )
        assert freeblades_datasheet_allowed_for_faction(datasheet=armiger, faction=faction)
        assert not freeblades_datasheet_allowed_for_faction(datasheet=native, faction=faction)
        opponent = replace(
            opponent,
            datasheets=(*opponent.datasheets, armiger),
            factions=(*opponent.factions, ally),
        )
        ours = (*ours, "armiger")
        theirs = (*theirs, "right")
        origins.update(armiger=Pose.at(10, 22), right=Pose.at(x, 22))
        specs["armiger"] = (armiger.datasheet_id, profile, 1)
    catalog = replace(
        opponent,
        datasheets=(*opponent.datasheets, native),
        factions=(*opponent.factions, faction),
        detachments=(*opponent.detachments, detachment),
        wargear=(*opponent.wargear, *rifle) if monster else opponent.wargear,
    )
    disposition = "disruption" if monster else "purge-the-foe"
    enemy_profile = (
        "000002582:bloodthirster"
        if monster
        else ("core-intercessor-like" if enemy == "core-intercessor-like-infantry" else enemy)
    )
    enemy_specs: dict[str, tuple[str, str, int]] = dict.fromkeys(
        theirs if paired else ("left",), (enemy, enemy_profile, 1)
    )
    if split_volley:
        enemy_specs["infantry"] = ("core-intercessor-like-infantry", "core-intercessor-like", 1)
    config = fight_config(
        game_id="sanctic-volley"
        if split_volley
        else "sanctic-paired"
        if paired
        else (f"sanctic-{phase.value}-{active}" if allied else f"sanctic-{enemy}"),
        alpha_unit_ids=ours,
        enemy_unit_ids=theirs,
        datasheet_id=sheet,
        model_profile_id=profile,
        model_count=1,
        alpha_unit_specs=specs,
        enemy_unit_specs=enemy_specs,
        enemy_faction_id="chaos-daemons" if monster else "core-marine-force",
        enemy_detachment_ids=("cavalcade-of-chaos",) if monster else ("core-combined-arms",),
        catalog=catalog,
        alpha_faction_id=row.faction_id,
        alpha_detachment_ids=(DETACHMENT,),
    )
    mission = config.mission_setup
    assert mission is not None
    matched = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{disposition}-vs-priority-assets-layout-1",
        attacker_player_id=B,
        attacker_force_disposition_id=disposition,
        defender_player_id=A,
        defender_force_disposition_id=row.force_disposition_id,
    )
    alpha, beta = config.army_muster_requests
    config = replace(
        config,
        army_muster_requests=(
            replace(alpha, force_disposition_id=row.force_disposition_id),
            replace(beta, force_disposition_id=disposition),
        ),
        mission_setup=replace(
            mission,
            mission_pack_id=matched.mission_pack_id,
            source_id=matched.source_id,
            source_version=matched.source_version,
            mission_pool_entry_id=matched.mission_pool_entry_id,
            primary_mission_assignments=matched.primary_mission_assignments,
        ),
    )
    life, units = fight_lifecycle(
        config=config,
        game_id=config.game_id,
        battle_phase=phase,
        turn_player_id=active,
        alpha_unit_ids=ours,
        enemy_unit_ids=theirs,
        origins=origins,
        fights_first_unit_keys=ours if allied and not shooting else (),
    )
    assert life.state is not None
    assert units["native"].datasheet_id == native.datasheet_id
    assert units["left"].datasheet_id == enemy
    if allied:
        assert units["armiger"].datasheet_id == "component:armiger"
    grant_cp(life.state, player_id=A, amount=1)
    return LocalGameSession(life)


@pytest.mark.parametrize(
    ("enemy", "expected"),
    [
        ("core-intercessor-like-infantry", ()),
        ("core-transport", ("VEHICLE",)),
        ("000002582", ("MONSTER",)),
        ("core-vehicle-monster", ("MONSTER", "VEHICLE")),
    ],
)
def test_paid_abominus_class_wound_target_gate(enemy: str, expected: tuple[str, ...]) -> None:
    """Query the real Wound modifier inventory before rolling any attack dice."""
    session = _session(enemy)
    shooter_id = "army-alpha:native"
    target_id = "army-beta:left"
    for _ in range(8):
        request = begin(session)
        assert request.decision_type == "use_stratagem"
        assert request.actor_id == A
        if OPTION + "native" in {o.option_id for o in request.options}:
            choose(session, request, OPTION + "native")
            break
        choose(session, request, "decline_stratagem_window")
    else:
        pytest.fail("Missing the native recipient before selecting a shooter")

    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.SHOOTING
    (use,) = state.stratagem_use_records
    assert use.stratagem_id == CARD
    assert use.source_id == SOURCE
    assert use.player_id == use.active_player_id == A
    assert use.targeted_unit_instance_ids == (shooter_id,)
    assert use.effects_resolved
    assert use.command_point_cost == 1
    assert state.command_point_total(A) == 0
    (spent,) = (t for t in state.command_point_ledger_for_player(A).transactions if t.amount < 0)
    assert spent.transaction_id == use.command_point_transaction_id
    assert spent.source_id == use.use_id
    assert spent.amount == -1
    assert spent.player_id == A
    effects = tuple(
        e for e in state.persisting_effects_for_unit(shooter_id) if e.source_rule_id == SOURCE
    )
    boundary = EffectExpirationBoundary.phase_end(
        battle_round=state.battle_round, player_id=A, phase=BattlePhase.SHOOTING
    )
    assert effects
    assert all(e.owner_player_id == A and e.expires_at(boundary) for e in effects)
    shooter = rules_unit_view_by_id(state=state, unit_instance_id=shooter_id)
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    assert shooter.owner_player_id == A
    assert "GREY KNIGHTS" in shooter.faction_keywords
    assert target.owner_player_id == B
    assert {"VEHICLE", "MONSTER"}.intersection(target.keywords) == set(expected)
    (attacker,) = shooter.alive_models()
    (defender,) = target.alive_models()
    assert defender.datasheet_id == enemy
    assert "core-bolt-rifle" in attacker.wargear_ids
    (weapon,) = (
        p
        for item in ArmyCatalog.phase9a_canonical_content_pack().wargear
        if item.wargear_id == "core-bolt-rifle"
        for p in item.weapon_profiles
        if p.profile_id == "core-bolt-rifle:standard"
    )
    context = WoundRollModifierContext(
        state=state,
        source_phase=BattlePhase.SHOOTING,
        attacking_unit_instance_id=shooter_id,
        attacker_model_instance_id=attacker.model_instance_id,
        target_unit_instance_id=target_id,
        weapon_profile=weapon,
        strength=weapon.strength_for_interaction(),
        toughness=defender.characteristic(Characteristic.TOUGHNESS).final,
    )
    registry = runtime_content_bundle(restored.lifecycle).runtime_modifier_registry
    observed = registry.wound_roll_modifiers(context)
    assert restored.to_persistence_payload() == saved
    selection = begin(restored)
    assert selection.decision_type == "select_shooting_unit"
    assert selection.actor_id == A
    assert shooter_id in {o.option_id for o in selection.options}
    choose(restored, selection, "complete_shooting_phase")
    final = restored.lifecycle.state
    assert final is not None
    assert final.current_battle_phase is BattlePhase.CHARGE
    assert not any(
        e.source_rule_id == SOURCE for e in final.persisting_effects_for_unit(shooter_id)
    )
    artifact = restored.replay_artifact(artifact_id="sanctic-ordinary")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == replay_event_log_hash(restored.lifecycle)
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) > 0
    prefix = artifact["initial_lifecycle"]["decisions"]["records"]
    assert len(prefix) + replay.reproduced_decision_count == restored.decision_record_count()
    if expected:
        (modifier,) = observed
        assert modifier.source_id == SOURCE
        assert modifier.operation is RollModifierOperation.ADD
        assert modifier.operand == 1
        assert any(modifier.modifier_id == f"{effect.effect_id}:wound:0" for effect in effects)
    else:
        assert observed == (), observed


@pytest.mark.parametrize("phase", [BattlePhase.SHOOTING, BattlePhase.FIGHT])
@pytest.mark.parametrize("active", [A, B])
def test_abominus_class_targets_never_offers_allied_armiger(
    phase: BattlePhase, active: str
) -> None:
    enemy = (
        "core-intercessor-like-infantry"
        if phase is BattlePhase.SHOOTING
        else "core-character-leader"
    )
    session = _session(enemy, phase=phase, active=active, allied=True)
    index = runtime_content_bundle(session.lifecycle).stratagem_indexes_by_player_id[A]
    cards = [r.definition for r in index.all_records() if r.definition.stratagem_id == CARD]
    assert len(cards) == 2
    assert {c.timing.phase for c in cards} == {BattlePhase.SHOOTING, BattlePhase.FIGHT}
    (card,) = (c for c in cards if c.timing.phase is phase)
    assert card.source_id == SOURCE
    assert card.command_point_cost == 1
    permitted = phase is BattlePhase.FIGHT or active == A
    initial = session.lifecycle.state
    assert initial is not None
    assert initial.command_point_total(A) == 1
    context = StratagemEligibilityContext.from_state(
        state=initial, player_id=A, trigger_kind=card.timing.trigger_kind
    )
    if phase is BattlePhase.FIGHT:
        # The active Fight opportunity follows the phase-wide pile-ins.
        remaining = {"army-alpha:native", "army-alpha:armiger", "army-beta:left", "army-beta:right"}
        for _ in range(4):
            pile = begin(session)
            assert pile.decision_type == "submit_movement_proposal", pile
            proposal = MovementProposalRequest.from_decision_request_payload(pile.payload)
            assert proposal.proposal_kind is ProposalKind.PILE_IN
            assert proposal.unit_instance_id in remaining
            remaining.remove(proposal.unit_instance_id)
            assert pile.actor_id == (
                A if proposal.unit_instance_id.startswith("army-alpha:") else B
            )
            status = submit_move(session)
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    offered: tuple[str, ...] = ()
    for index_number in range(8):
        request = begin(session)
        if request.decision_type != "use_stratagem":
            assert not permitted, request.decision_type
            assert request.decision_type == "select_shooting_unit", request
            assert request.actor_id == B
            assert "army-beta:left" in {o.option_id for o in request.options}
            result = session.submit_option(
                request_id=request.request_id,
                option_id="army-beta:left",
                result_id="opponent-selects-left",
            )
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
            break
        offered = tuple(o.option_id for o in request.options if o.option_id.startswith(OPTION))
        if offered:
            assert request.actor_id == A
            if phase is BattlePhase.FIGHT:
                assert isinstance(request.payload, dict)
                window = request.payload["stratagem_context"]
                assert isinstance(window, dict)
                assert window["active_player_id"] == active
                trigger = window["trigger_payload"]
                assert isinstance(trigger, dict)
                assert trigger["selected_to_fight_unit_instance_ids"] == []
                assert trigger["eligible_unit_instance_ids"] == [
                    "army-alpha:armiger",
                    "army-alpha:native",
                ]
        saved = session.to_persistence_payload()
        session = LocalGameSession.from_persistence_payload(saved)
        assert session.to_persistence_payload() == saved
        assert pending(session) == request
        result = session.submit_option(
            request_id=request.request_id,
            option_id="decline_stratagem_window",
            result_id=f"sanctic-decline-{index_number}",
        )
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
        if offered:
            break
    else:
        pytest.fail("Sanctic phase entry did not reach the offer or opponent's shooting selection")
    assert session.lifecycle.state is not None
    assert session.lifecycle.state.command_point_total(A) == 1
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="sanctic")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() > 0
    assert replay.final_event_log_hash == replay_event_log_hash(session.lifecycle)
    assert offered == ((OPTION + "native",) if permitted else ())
    assert stratagem_turn_unavailable_reason(definition=card, context=context) == (
        None if permitted else "stratagem_requires_own_turn"
    )
    assert card.timing.trigger_kind is TimingTriggerKind.DURING_PHASE
    assert card.target_spec.required_faction_keywords == ("GREY KNIGHTS",)
    assert card.target_spec.target_policy_id == (
        "not_selected_to_shoot_unit"
        if phase is BattlePhase.SHOOTING
        else "not_selected_to_fight_unit"
    )


@pytest.mark.parametrize(
    ("enemy", "modifier", "threshold"),
    [
        ("core-transport", 1, 5),
        ("core-intercessor-like-infantry", 0, 3),
    ],
)
def test_paid_abominus_class_in_opponents_fight(enemy: str, modifier: int, threshold: int) -> None:
    from tests.support.section02_consumers import payload_int, payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section12_fixtures import (
        declare,
        decline_moves,
        events,
        finite_default,
        select_fight,
    )

    session = _session(enemy, phase=BattlePhase.FIGHT, active=B)
    unit_id, enemy_id = "army-alpha:native", "army-beta:left"
    offer = decline_moves(session)
    assert offer.decision_type == "use_stratagem"
    assert offer.actor_id == A
    assert [o.option_id for o in offer.options if CARD in o.option_id] == [OPTION + "native"]
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total(A) == 1
    choose(session, offer, OPTION + "native")
    (use,) = state.stratagem_use_records
    assert use.source_id == SOURCE
    assert use.stratagem_id == CARD
    assert use.player_id == A
    assert use.active_player_id == B
    assert use.targeted_unit_instance_ids == (unit_id,)
    assert use.command_point_cost == 1
    assert use.effects_resolved
    assert state.command_point_total(A) == 0
    (spent,) = (t for t in state.command_point_ledger_for_player(A).transactions if t.amount < 0)
    assert spent.transaction_id == use.command_point_transaction_id
    assert spent.source_id == use.use_id
    assert spent.player_id == A
    assert spent.amount == -1
    # Payment before either unit fights preserves B's first normal activation.
    assert begin(session).actor_id == B
    select_fight(session, enemy_id)
    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    state = session.lifecycle.state
    assert state is not None
    blade = "core-leader-blade:standard"
    activations: list[str] = []
    for _ in range(80):
        session.advance_until_decision_or_terminal()
        if state.current_battle_phase is not BattlePhase.FIGHT:
            break
        request = pending(session)
        assert not any(CARD in o.option_id for o in request.options)
        if request.decision_type == "submit_movement_proposal":
            assert submit_move(session).status_kind is not LifecycleStatusKind.INVALID
        elif request.decision_type == "select_fight_activation":
            assert request.actor_id == A
            activations.append(request.actor_id)
            select_fight(session, unit_id)
        elif request.decision_type == "submit_melee_declaration":
            assert request.actor_id == A
            (effect,) = (
                e for e in state.persisting_effects_for_unit(unit_id) if e.source_rule_id == SOURCE
            )
            assert effect.owner_player_id == A
            assert effect.expires_at(
                EffectExpirationBoundary.phase_end(
                    battle_round=state.battle_round, player_id=B, phase=BattlePhase.FIGHT
                )
            )
            attacker = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
            target = rules_unit_view_by_id(state=state, unit_instance_id=enemy_id)
            assert attacker.owner_player_id == A
            assert "GREY KNIGHTS" in attacker.faction_keywords
            assert target.owner_player_id == B
            assert {"VEHICLE", "MONSTER"}.intersection(target.keywords) == (
                {"VEHICLE"} if modifier else set()
            )
            (model,) = attacker.alive_models()
            (weapon,) = (w for w in weapon_rows(request) if w["engaged_target_unit_instance_ids"])
            assert weapon["model_instance_id"] == model.model_instance_id
            assert weapon["weapon_profile_id"] == blade
            assert weapon["engaged_target_unit_instance_ids"] == [enemy_id]
            assert declare(session).status_kind is not LifecycleStatusKind.INVALID
            (accepted,) = events(session, "melee_declaration_accepted")
            declarations = payload_object(accepted["proposal"])["declarations"]
            assert isinstance(declarations, list)
            (entry,) = declarations
            row = payload_object(entry)
            assert row["weapon_instance_id"] == weapon["weapon_instance_id"]
            assert row["attacker_model_instance_id"] == model.model_instance_id
            assert row["target_allocations"] == [{"target_unit_instance_id": enemy_id}]
        elif request.decision_type == "use_stratagem":
            choose(session, request, "decline_stratagem_window")
        else:
            finite_default(session)
    else:
        pytest.fail("Fight did not complete")
    assert activations == [A]
    (sequence,) = events(session, "melee_declaration_accepted")
    assert [
        e["attacking_unit_instance_id"]
        for e in events(session, "attack_sequence_completed")
        if e["attacker_player_id"] == A
    ] == [unit_id]
    wounds = [
        payload_object(e["payload"])
        for e in events(session, "attack_sequence_step")
        if e["sequence_id"] == sequence["attack_sequence_id"] and e["step"] == "wound"
    ]
    assert wounds
    for wound in wounds:
        assert wound["weapon_profile_id"] == blade
        assert wound["skipped"] is False
        assert wound["roll_state"] is not None
        die = payload_int(wound["unmodified_roll"])
        assert 1 <= die <= 6
        assert wound["target_number"] == threshold
        assert wound["modifier"] == wound["capped_modifier"] == modifier
        assert wound["final_roll"] == die + modifier
        assert wound["successful"] is (die != 1 and die + modifier >= threshold)
        assert wound["critical"] is (die == 6)
    assert not any(e.source_rule_id == SOURCE for e in state.persisting_effects_for_unit(unit_id))
    artifact = session.replay_artifact(artifact_id=f"sanctic-fight-{enemy}")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == replay_event_log_hash(session.lifecycle)
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) > 0
    prefix = artifact["initial_lifecycle"]["decisions"]["records"]
    assert len(prefix) + replay.reproduced_decision_count == session.decision_record_count()


def test_abominus_class_excludes_only_the_already_selected_fighter() -> None:
    """Separate recipient eligibility from lack of CP or a previous purchase."""
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section12_fixtures import (
        declare,
        decline_moves,
        events,
        finite_default,
        select_fight,
    )

    session = _session("core-transport", phase=BattlePhase.FIGHT, active=A, paired=True)
    first, second = "army-alpha:native", "army-alpha:second"
    targets = {first: "army-beta:left", second: "army-beta:right"}
    initial = decline_moves(session)
    assert initial.actor_id == A
    assert initial.decision_type == "use_stratagem"
    assert sorted(o.option_id for o in initial.options if o.option_id.startswith(OPTION)) == [
        OPTION + "native",
        OPTION + "second",
    ]
    choose(session, initial, "decline_stratagem_window")
    state = session.lifecycle.state
    assert state is not None
    assert not state.stratagem_use_records
    assert state.command_point_total(A) == 1
    assert begin(session).actor_id == A
    select_fight(session, first)
    declarations: list[str] = []
    paid = False
    for _ in range(100):
        session.advance_until_decision_or_terminal()
        if state.current_battle_phase is not BattlePhase.FIGHT:
            break
        request = pending(session)
        offered = [o.option_id for o in request.options if o.option_id.startswith(OPTION)]
        if offered:
            assert request.decision_type == "use_stratagem"
            assert request.actor_id == A
            assert not paid
            assert declarations == [first]
            assert offered == [OPTION + "second"]
            assert isinstance(request.payload, dict)
            window = request.payload["stratagem_context"]
            assert isinstance(window, dict)
            assert window["active_player_id"] == A
            trigger = window["trigger_payload"]
            assert isinstance(trigger, dict)
            assert trigger["selected_to_fight_unit_instance_ids"] == [first]
            assert state.command_point_total(A) == 1
            assert not state.stratagem_use_records
            for uid in targets:
                view = rules_unit_view_by_id(state=state, unit_instance_id=uid)
                assert view.owner_player_id == A
                assert view.alive_models()
                assert "GREY KNIGHTS" in view.faction_keywords
            saved = session.to_persistence_payload()
            restored = LocalGameSession.from_persistence_payload(saved)
            assert restored.to_persistence_payload() == saved
            assert pending(restored) == request
            choose(session, request, OPTION + "second")
            (use,) = state.stratagem_use_records
            assert use.source_id == SOURCE
            assert use.stratagem_id == CARD
            assert use.player_id == use.active_player_id == A
            assert use.targeted_unit_instance_ids == (second,)
            assert use.effects_resolved
            assert use.command_point_cost == 1
            (spent,) = (
                t for t in state.command_point_ledger_for_player(A).transactions if t.amount < 0
            )
            assert spent.player_id == A
            assert spent.amount == -1
            assert spent.source_id == use.use_id
            assert spent.transaction_id == use.command_point_transaction_id
            assert state.command_point_total(A) == 0
            assert not any(
                e.source_rule_id == SOURCE for e in state.persisting_effects_for_unit(first)
            )
            paid = True
        elif request.decision_type == "select_fight_activation":
            if request.actor_id == A:
                assert paid
                assert declarations == [first]
                select_fight(session, second)
            else:
                assert request.actor_id == B
                enemy = next(
                    o.payload["unit_instance_id"]
                    for o in request.options
                    if isinstance(o.payload, dict)
                    and o.payload.get("fight_type") == "normal"
                    and o.payload.get("unit_instance_id") in tuple(targets.values())
                )
                assert isinstance(enemy, str)
                select_fight(session, enemy)
        elif request.decision_type == "submit_melee_declaration":
            assert request.actor_id == A
            unit = second if paid else first
            (model,) = rules_unit_view_by_id(state=state, unit_instance_id=unit).alive_models()
            (weapon,) = (w for w in weapon_rows(request) if w["engaged_target_unit_instance_ids"])
            assert weapon["model_instance_id"] == model.model_instance_id
            assert weapon["engaged_target_unit_instance_ids"] == [targets[unit]]
            effects = [
                e for e in state.persisting_effects_for_unit(unit) if e.source_rule_id == SOURCE
            ]
            if paid:
                (effect,) = effects
                assert effect.owner_player_id == A
                assert effect.expires_at(
                    EffectExpirationBoundary.phase_end(
                        battle_round=state.battle_round, player_id=A, phase=BattlePhase.FIGHT
                    )
                )
            else:
                assert not effects
            declarations.append(unit)
            assert declare(session).status_kind is not LifecycleStatusKind.INVALID
        elif request.decision_type == "submit_movement_proposal":
            assert submit_move(session).status_kind is not LifecycleStatusKind.INVALID
        elif request.decision_type == "use_stratagem":
            choose(session, request, "decline_stratagem_window")
        else:
            finite_default(session)
    else:
        pytest.fail("Paired Fight did not finish")
    assert paid
    assert declarations == [first, second]
    assert [
        e["attacking_unit_instance_id"]
        for e in events(session, "attack_sequence_completed")
        if e["attacker_player_id"] == A
    ] == declarations
    assert not any(
        e.source_rule_id == SOURCE
        for uid in targets
        for e in state.persisting_effects_for_unit(uid)
    )
    artifact = session.replay_artifact(artifact_id="sanctic-paired")
    replay = ReplayRunner.from_payload(artifact).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == replay_event_log_hash(session.lifecycle)
    assert replay.reproduced_decision_count == len(artifact["decision_records"]) > 0
    prefix = artifact["initial_lifecycle"]["decisions"]["records"]
    assert len(prefix) + replay.reproduced_decision_count == session.decision_record_count()


def test_abominus_class_filters_individual_targets_in_one_volley() -> None:
    """One paid unit, two rifle bearers and two different target predicates."""
    from tests.support.section02_consumers import payload_int, payload_object
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section10_fixtures import accepted_pools, submit
    from tests.support.section12_fixtures import events, finite_default

    session = _session("core-transport", split_volley=True)
    shooter = "army-alpha:native"
    vehicle, infantry = "army-beta:left", "army-beta:infantry"
    targets = [vehicle, infantry]
    state = session.lifecycle.state
    assert state is not None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=shooter)
    assert unit.owner_player_id == A
    assert "GREY KNIGHTS" in unit.faction_keywords
    for target in targets:
        enemy = rules_unit_view_by_id(state=state, unit_instance_id=target)
        assert enemy.owner_player_id == B
        assert {"MONSTER", "VEHICLE"}.intersection(enemy.keywords) == (
            {"VEHICLE"} if target == vehicle else set()
        )
    for _ in range(8):
        offer = begin(session)
        assert offer.actor_id == A
        assert offer.decision_type == "use_stratagem"
        if OPTION + "native" in {o.option_id for o in offer.options}:
            choose(session, offer, OPTION + "native")
            break
        choose(session, offer, "decline_stratagem_window")
    else:
        pytest.fail("Missing paid preselection offer")
    (use,) = state.stratagem_use_records
    assert use.stratagem_id == CARD
    assert use.source_id == SOURCE
    assert use.targeted_unit_instance_ids == (shooter,)
    assert use.command_point_cost == 1
    assert state.command_point_total(A) == 0
    selection = begin(session)
    assert selection.decision_type == "select_shooting_unit"
    assert selection.actor_id == A
    choose(session, selection, shooter)
    kind = begin(session)
    assert kind.decision_type == "select_shooting_type"
    choose(session, kind, "normal")
    declaration = begin(session)
    assert declaration.decision_type == "submit_shooting_declaration"
    rows = [
        row
        for row in weapon_rows(declaration)
        if row["weapon_profile_id"] == "core-bolt-rifle:standard"
    ]
    assert len(rows) == 2
    assert all(isinstance(row["model_instance_id"], str) for row in rows)
    assert {str(row["model_instance_id"]) for row in rows} == {
        model.model_instance_id for model in unit.alive_models()
    }
    assert (
        submit(session, rows, targets, "normal").status_kind
        is LifecycleStatusKind.WAITING_FOR_DECISION
    )
    pools = accepted_pools(session)
    assert len(pools) == 2
    assert all(p["target_unit_instance_id"] in targets for p in pools)
    order = begin(session)
    assert order.decision_type == "select_resolve_target_unit"
    assert order.actor_id == A
    assert len(order.options) == 2
    assert all(
        isinstance(payload_object(o.payload)["target_unit_instance_id"], str) for o in order.options
    )
    assert {
        str(payload_object(o.payload)["target_unit_instance_id"]) for o in order.options
    } == set(targets)
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert pending(restored) == order
    (start,) = (
        o.option_id
        for o in order.options
        if payload_object(o.payload)["target_unit_instance_id"] == vehicle
    )
    choose(session, order, start)
    for _ in range(60):
        session.advance_until_decision_or_terminal()
        if state.current_battle_phase is not BattlePhase.SHOOTING:
            break
        request = pending(session)
        if request.decision_type == "select_shooting_unit":
            choose(session, request, "complete_shooting_phase")
        elif request.decision_type == "use_stratagem":
            choose(session, request, "decline_stratagem_window")
        else:
            finite_default(session)
    else:
        pytest.fail("Shooting did not finish")
    assert state.current_battle_phase is BattlePhase.CHARGE
    assert not any(e.source_rule_id == SOURCE for e in state.persisting_effects_for_unit(shooter))
    (sequence,) = events(session, "attack_sequence_completed")
    assert sequence["attacking_unit_instance_id"] == shooter
    seen: list[str] = []
    for step in events(session, "attack_sequence_step"):
        if step["step"] != "wound":
            continue
        assert step["sequence_id"] == sequence["sequence_id"]
        index = payload_int(step["pool_index"])
        assert 0 <= index < len(pools)
        current = pools[index]["target_unit_instance_id"]
        assert isinstance(current, str)
        assert current in targets
        seen.append(current)
        wound = payload_object(step["payload"])
        assert wound["weapon_profile_id"] == "core-bolt-rifle:standard"
        assert wound["skipped"] is False
        assert wound["roll_state"] is not None
        die = payload_int(wound["unmodified_roll"])
        assert 1 <= die <= 6
        modifier = 1 if current == vehicle else 0
        assert wound["modifier"] == wound["capped_modifier"] == modifier
        assert wound["final_roll"] == die + modifier
    assert set(seen) == set(targets)
    assert seen[0] == vehicle
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="sanctic-volley")).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == replay_event_log_hash(session.lifecycle)
    assert replay.reproduced_decision_count == session.decision_record_count() > 0
