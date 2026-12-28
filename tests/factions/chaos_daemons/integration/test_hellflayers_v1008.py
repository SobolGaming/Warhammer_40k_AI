"""December Hellflayers and attached Frenzy. The height is an unverified estimate."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
from tests.factions.chaos_daemons.hellflayers import attached_hellflayers_config
from tests.psychic_modifier_helpers import submit_fixture_request
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import decline_moves, melee_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attachment_eligibility import AttachmentRole
from warhammer40k_core.core.attributes import CharacteristicValue
from warhammer40k_core.core.datasheet import CatalogAbilitySupport
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.retained_attack_grants import unit_retention_grants
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008 as admission,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_hellflayers_v1008 as guards,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as mfm

FRENZY = "40k-app:v1008:chaos-daemons:tormentbringer:000004100:hysterical-frenzy"


def test_hellflayers_source_and_equipment() -> None:
    (page,) = sources.source_audit(sources.HELLFLAYERS_ID).observations
    assert page.source_id == guards.PAGE
    assert page.captured_text.encode()[61:948] == page.operative_text.encode()
    assert sha256(page.operative_text.encode()).hexdigest() == (
        "7ebd133b06a2c72c675a6ac57e3f706925cd9a958c1d6577ec089bead08a4e45"
    )
    assert "Led by\nTORMENTBRINGER" in page.operative_text
    leader = sources.source_package(sources.BOUNDED_ID).source_catalog.source_text_by_id(
        "faction-app:chaos-daemons:datasheet:tormentbringer"
    )
    assert "Leads\nHELLFLAYERS" in leader.raw_text
    for other in ("000004101", guards.LEADER):
        with pytest.raises(SourcePackageArtifactError, match="page and datasheet"):
            admission.component_package_id(guards.PAGE, other)
    with pytest.raises(SourcePackageArtifactError, match="page and datasheet"):
        admission.component_package_id(
            "faction-app:chaos-daemons:datasheet:tormentbringer", guards.UNIT
        )
    sheet, weapons, shape = guards.component()
    (charge,) = (item for item in sheet.abilities if item.ability_id == guards.CHARGE)
    assert charge.support is CatalogAbilitySupport.GENERIC_RULE_IR
    assert charge.rule_ir_payload is not None
    assert charge.rule_ir_payload["source_id"] == charge.source_id
    assert charge.rule_ir_payload["normalized_text"] == charge.effect_description
    assert shape.model_profile_id == "000001144:hellflayer"
    footprint, height = shape.evidence
    assert footprint.evidence_kind.value == "official_base_size"
    assert footprint.reviewer_status.value == "accepted"
    assert dict(footprint.source_dimensions) == {"length": 120, "width": 92}
    assert (
        footprint.source_id
        == "gw-11e-warhammer-event-companion-2026-12:base-size:page-65-chaos-daemons-hellflayers"
    )
    assert height.measurement_kind.value == "height"
    audit = Path("data/source_audits/hellflayers_2026_12/geometry.json")
    assert height.document_reference == str(audit)
    assert sha256(audit.read_bytes()).hexdigest() == (
        "51770d7dd04d922fdd638636426b35d5628e8ae3dcdff06cbe92fdf8e9c84faa"
    )
    assert height.evidence_kind.value == "unverified_estimate"
    assert height.reviewer_status.value == "provisional_estimate"
    assert shape.height.height_inches == 3.54
    assert {
        (p.profile_id, p.attack_profile.fixed_attacks, p.skill.final)
        for w in weapons
        for p in w.weapon_profiles
        if isinstance(p.skill, CharacteristicValue)
    } == {
        ("000001144:lashes-of-torment:1", 3, 3),
        ("000001144:lashes-of-torment:2", 3, 3),
        ("000001144:slashing-claws:1", 8, 3),
        ("000001144:seeker-tongues:1", 4, 4),
    }
    for owner in ("monster-mash", "cavalcade-shadow-bloodthirster"):
        catalog, geometry = mfm.roster_catalog(owner)
        assert catalog.datasheet_by_id(guards.UNIT) == sheet
        assert guards.SOURCE in catalog.source_ids
        assert shape in geometry
        assert all(item in catalog.wargear for item in weapons)
        assert all(item.datasheet_id != "000004101" for item in catalog.datasheets)
        allowed = {
            d.detachment_id for d in catalog.detachments if guards.UNIT in d.unit_datasheet_ids
        }
        assert allowed == {"daemonic-incursion"}
        linked = catalog.datasheet_by_id(guards.LEADER)
        (role,) = linked.attachment_eligibilities
        assert role.role is AttachmentRole.LEADER
        (target,) = role.targets
        assert target.bodyguard_datasheet_id == guards.UNIT
        assert not target.required_wargear_ids
        assert target.source_ids == tuple(
            sorted((*linked.source_ids, *sheet.source_ids, guards.ALLOWANCE))
        )


@pytest.mark.parametrize(
    ("precision", "two"),
    [(False, False), (True, False), (True, True)],
    ids=["guard-first", "bearer-first", "deferred-pair"],
)
def test_attached_frenzy_uses_the_original_attack_group(precision: bool, two: bool) -> None:
    """Nonlethal attrition before the checkpoint. Every lethal strike is issued normally."""
    from tests.epic_challenge_helpers import epic_proposal, epic_request, submit_epic
    from warhammer40k_core.engine.command_points import CommandPointSourceKind
    from warhammer40k_core.engine.damage_allocation import (
        DECLINE_DESTRUCTION_REACTION_OPTION_ID,
        MortalWoundApplicationProgress,
        continue_mortal_wound_application,
        model_by_id,
    )
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )

    count = 2 if precision and not two else 1
    config = attached_hellflayers_config(count)
    enemy = "rival" if two else "belakor"
    if two:
        assert config.army_catalog is not None
        ours, theirs = config.army_muster_requests
        assert ours.warlord_selection is not None
        (solo,) = (u for u in ours.unit_selections if u.unit_selection_id == "leader")
        (support,) = (u for u in ours.unit_selections if u.unit_selection_id == "guard")
        rival = replace(
            ours,
            army_id=theirs.army_id,
            player_id=theirs.player_id,
            attachment_declarations=(AttachmentDeclaration(enemy, "escort"),),
            warlord_selection=replace(
                ours.warlord_selection,
                unit_selection_id=enemy,
                model_profile_id="000004100:tormentbringer",
            ),
            unit_selections=(
                replace(solo, unit_selection_id=enemy),
                replace(support, unit_selection_id="escort"),
            ),
            points_source_package_id=None,
            unit_points=(),
        )
        price = calculate_mfm_army_points(catalog=config.army_catalog, request=rival)
        lines = price.roster_unit_point_values()
        assert {i.unit_selection_id: i.points for i in lines} == {"rival": 135, "escort": 80}
        paid_rival = replace(
            rival, unit_points=lines, points_source_package_id=ours.points_source_package_id
        )
        from warhammer40k_core.engine.mission_setup import MissionSetup
        from warhammer40k_core.engine.tournament import current_tournament_muster

        layout = "take-and-hold-vs-take-and-hold-layout-1"
        mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
        config = replace(
            config,
            army_muster_requests=(ours, paid_rival),
            mission_setup=MissionSetup.from_mission_pack(
                mission_pack=mash.mission_pack,
                mission_pool_entry_id="mission-" + layout,
                terrain_layout_id=layout,
                attacker_player_id=ours.player_id,
                attacker_force_disposition_id=ours.force_disposition_id,
                defender_player_id=paid_rival.player_id,
                defender_force_disposition_id=paid_rival.force_disposition_id,
            ),
        )
    life, units = formation_model_scene(
        config=config,
        poses={
            "harp": (Pose.at(5, 55),),
            "other": (Pose.at(22.5, 46.8),) if two else (Pose.at(10, 55),),
            "leader": (Pose.at(25 if precision else 20, 55),),
            "guard": (Pose.at(20, 55), Pose.at(15, 55))
            if count == 2
            else (Pose.at(20 if precision else 25, 55),),
            enemy: (Pose.at(25, 50.9),) if two else (Pose.at(30, 55),),
            **({"escort": (Pose.at(20, 50.9),)} if two else {}),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    state = life.state
    assert state is not None
    guard = units["guard"]
    leader = units["leader"]
    (bearer,) = leader.own_model_ids()
    victim = guard.own_model_ids()[0]
    view = rules_unit_view_by_id(state=state, unit_instance_id=guard.unit_instance_id)
    assert view.is_attached_rules_unit
    assert set(view.component_unit_instance_ids) == {
        leader.unit_instance_id,
        guard.unit_instance_id,
    }
    group = view.unit_instance_id
    assert group == "attached-unit:" + guard.unit_instance_id
    registered = {
        mid: unit_retention_grants(rows)
        for mid, rows in state.destruction_reaction_sources_by_model_id.items()
        if any(r.source_rule_id == FRENZY for r in rows)
    }
    attacker = units[enemy]
    extra = units["other"].unit_instance_id
    if two:
        (rival_model,) = attacker.own_model_ids()
        (escort,) = units["escort"].own_model_ids()
        (escort_grant,) = registered.pop(escort)
        assert payload_object(escort_grant.payload)["bearer_model_instance_id"] == rival_model
        (self_grant,) = registered.pop(rival_model)
        rival_data = payload_object(self_grant.payload)
        assert rival_data["bearer_model_instance_id"] == rival_model
        assert rival_data["model_instance_id"] == rival_model
        assert rival_data["unit_instance_id"] == attacker.unit_instance_id
    # Excludes both the other Hellflayer of the same datasheet and the friendly Harp.
    assert set(registered) == {bearer, *guard.own_model_ids()}
    for recipient, grants in registered.items():
        (grant,) = grants
        assert grant.source_rule_id == FRENZY
        detail = payload_object(grant.payload)
        assert detail["bearer_model_instance_id"] == bearer
        assert detail["model_instance_id"] == recipient
        assert detail["unit_instance_id"] == leader.unit_instance_id
        assert "trigger_roll_threshold" not in detail

    injuries = [(victim, 6)]
    if precision:
        # The paired attack first inflicts one ordinary wound and a nonlethal mortal.
        injuries.append((bearer, 9 if two else 11))
        state.gain_command_points(
            player_id="player-b",
            amount=1,
            source_id="fixture:initial",
            source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
            cap_exempt=True,
        )
    for mid, wounds in injuries:
        key = "fixture:prior:" + mid
        prior = continue_mortal_wound_application(
            state=state,
            decisions=life.decision_controller,
            request_id=key,
            progress=MortalWoundApplicationProgress.start(
                application_id=key,
                source_rule_id="fixture:prior-wounds",
                source_context={"source_kind": "fixture"},
                target_unit_instance_id=group,
                defender_player_id="player-a",
                mortal_wounds=wounds,
                spill_over=False,
                priority_model_ids=(mid,),
                destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                    state=state,
                    destroying_player_id="player-b",
                    source_rules_unit_instance_id=None,
                    source_model_instance_id=None,
                    destruction_source_kind=DestructionSourceKind.ABILITY,
                    action_phase=BattlePhase.FIGHT,
                    source_step="fixture",
                ),
            ),
        )
        assert prior.request is None
        assert prior.application is not None
        assert model_by_id(state=state, model_instance_id=mid).current_wounds == (
            3 if two and mid == bearer else 1
        )
    assert not events(life, "model_destroyed")
    session = formation_session(life)
    if precision:
        epic = epic_request(session, player="player-b")
        submit_epic(session, epic, epic_proposal(epic, model_id=attacker.own_model_ids()[0]))
    else:
        opening = decline_moves(session)
        assert opening.decision_type == "select_fight_activation"
        assert opening.actor_id == "player-b"
        grant_offer = choose(
            session, "fight:normal:" + attacker.unit_instance_id, result_id="attacker"
        )
        assert grant_offer.decision_type == "select_fight_unit_grant"
        choose(session, "decline_fight_unit_grant", result_id="no-grant")
    request = begin(session)
    assert request.actor_id == "player-b"
    assert request.decision_type == "submit_melee_declaration"
    if two:
        claws = "000004100:slashing-claws:1"
        allocations = {
            claws: group,
            "000001144:slashing-claws:1": group,
            "000001144:lashes-of-torment:2": extra,
            "000001144:seeker-tongues:1": extra,
            "000004100:lashes-of-torment:2": extra,
            "000004100:seeker-tongues:1": extra,
        }
        proposal = payload_object(melee_payload(request, attack=False))
        declarations = proposal["declarations"]
        assert isinstance(declarations, list)
        for weapon in weapon_rows(request):
            profile = weapon["weapon_profile_id"]
            assert isinstance(profile, str)
            assert weapon["model_instance_id"] == (
                attacker.own_model_ids()[0]
                if profile.startswith("000004100:")
                else units["escort"].own_model_ids()[0]
            )
            targets = weapon["engaged_target_unit_instance_ids"]
            assert isinstance(targets, list)
            assert allocations[profile] in targets
            declarations.append(
                {
                    "attacker_model_instance_id": weapon["model_instance_id"],
                    "weapon_instance_id": weapon["weapon_instance_id"],
                    "wargear_id": weapon["wargear_id"],
                    "weapon_profile_id": profile,
                    "target_allocations": [{"target_unit_instance_id": allocations[profile]}],
                }
            )
        assert sorted(str(payload_object(d)["weapon_profile_id"]) for d in declarations) == sorted(
            allocations
        )
    else:
        (strike,) = (
            w
            for w in weapon_rows(request)
            if w["weapon_profile_id"] == "000001148:the-blade-of-shadows:strike"
        )
        assert strike["engaged_target_unit_instance_ids"] == [group]
        proposal = payload_object(melee_payload(request))
        rows = proposal["declarations"]
        assert isinstance(rows, list)
        (entry,) = rows
        assert payload_object(entry)["weapon_instance_id"] == strike["weapon_instance_id"]
        payload_object(entry)["weapon_profile_id"] = strike["weapon_profile_id"]
    status = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="strike", payload=proposal
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    if precision and not two:
        first = begin(session)
        assert first.actor_id == "player-b"
        assert first.decision_type == "select_precision_allocation"
        choose(session, "allocation-group:character:" + bearer, result_id="precision")
    precision_count = 0
    offers: list[str] = []
    for _ in range(48):
        pending = begin(session)
        if two and pending.decision_type == "select_resolve_target_unit":
            assert pending.actor_id == "player-b"
            target = extra if len(pending.options) == 2 else group
            (selected,) = (
                opt
                for opt in pending.options
                if payload_object(opt.payload)["target_unit_instance_id"] == target
            )
            choose(session, selected.option_id, result_id="order-" + pending.request_id)
            continue
        if two and pending.decision_type == "select_precision_allocation":
            precision_count += 1
            assert pending.actor_id == "player-b"
            choose(session, "allocation-group:character:" + bearer, result_id="precision")
            continue
        if pending.decision_type == "select_destruction_reaction":
            assert pending.actor_id == "player-a"
            context = payload_object(payload_object(pending.payload)["destruction_context"])
            assert context["context_kind"] == "fight_on_death_retention"
            recipient_id = context["model_instance_id"]
            assert isinstance(recipient_id, str)
            assert context["target_unit_instance_id"] == (
                leader.unit_instance_id if recipient_id == bearer else guard.unit_instance_id
            )
            offers.append(recipient_id)
            (source,) = registered[recipient_id]
            assert {opt.option_id for opt in pending.options} == {
                source.source_id,
                DECLINE_DESTRUCTION_REACTION_OPTION_ID,
            }
            session = resume(session)
            if recipient_id == victim:
                break
            assert precision
            assert recipient_id == bearer
            choose(session, DECLINE_DESTRUCTION_REACTION_OPTION_ID, result_id="decline-bearer")
        else:
            assert not events(session.lifecycle, "attack_sequence_completed")
            submit_fixture_request(session, pending)
    else:
        pytest.fail("No bodyguard Fight on Death offer")
    assert offers == ([bearer, victim] if precision else [victim])
    life = session.lifecycle
    current = life.state
    assert current is not None
    assert not model_by_id(state=current, model_instance_id=bearer).is_alive
    causes = {
        cause.model_instance_id: cause
        for cause in current.model_destruction_cause_authorities
        if cause.model_instance_id in {bearer, victim}
    }
    guard_cause, bearer_cause = causes[victim], causes[bearer]
    assert guard_cause.rules_unit_instance_id == bearer_cause.rules_unit_instance_id == group
    assert guard_cause.parent_cause_ids == bearer_cause.parent_cause_ids == ()
    if not precision:
        # A direct Strike killed the guard before a deferred packet killed its leader.
        records = life.decision_controller.event_log.records
        sequence = guard_cause.producer_context["sequence_id"]
        assert isinstance(sequence, str)
        evidence = bearer_cause.producer_context
        assert evidence["source_rule_id"] == "weapon-ability:devastating-wounds"
        context_mortal = payload_object(evidence["source_context"])
        assert context_mortal["sequence_id"] == sequence
        assert context_mortal["target_unit_instance_id"] == group
        packet = payload_object(evidence["application"])
        applications = packet["applications"]
        assert isinstance(applications, list)
        assert [payload_object(row)["model_instance_id"] for row in applications] == [bearer] * 5
        assert packet["remaining_mortal_wounds_lost"] == 1
        assert packet["mortal_wounds"] == 6
        assert payload_object(applications[-1])["destroyed"] is True
        (boundary,) = events(life, "attack_sequence_attacks_resolved")
        assert payload_object(boundary.payload)["sequence_id"] == sequence
        assert (
            records.index(guard_cause.logical_death_event)
            < records.index(bearer_cause.logical_death_event)
            < records.index(boundary)
            < records.index(events(life, "fight_on_death_retention_trigger_resolved")[0])
        )
    resolved = [
        payload_object(e.payload) for e in events(life, "fight_on_death_retention_trigger_resolved")
    ]
    assert [payload_object(r["source"])["source_id"] for r in resolved] == [
        registered[mid][0].source_id for mid in offers
    ]
    for outcome in resolved:
        assert outcome["applicable"] is True
        assert outcome["triggered"] is True
        assert outcome["trigger_roll"] is None
        assert outcome["target_unit_instance_id"] == group
    if two:
        assert precision_count == 1
        # Both deaths belong to the same attack, with a distinct physical source each.
        for cause, killing_unit, priority in (
            (bearer_cause, attacker, [bearer]),
            (guard_cause, units["escort"], []),
        ):
            origin = payload_object(cause.producer_context["source_context"])
            (opened,) = (
                payload_object(entry.payload)
                for entry in events(life, "mortal_wound_application_started")
                if payload_object(entry.payload)["source_context"] == origin
            )
            assert opened["priority_model_ids"] == priority
            evidence_row = payload_object(opened["destruction_evidence"])
            by = payload_object(evidence_row["destruction_attribution"])
            assert by["attacking_model_instance_id"] == killing_unit.own_model_ids()[0]
            assert by["attacking_unit_instance_id"] == origin["attacking_unit_instance_id"]
    if precision:
        _assert_same_attack_lease(life, bearer, victim, units["other"].own_model_ids()[0], two=two)
    if not precision:
        branch = resume(session)
        choose(branch, DECLINE_DESTRUCTION_REACTION_OPTION_ID, result_id="decline-guard")
        follow = begin(branch)
        assert follow.decision_type == "select_destruction_reaction"
        assert follow.actor_id == "player-a"
        assert follow.request_id != pending.request_id
        detail = payload_object(payload_object(follow.payload)["destruction_context"])
        assert detail["model_instance_id"] == bearer
        assert detail["target_unit_instance_id"] == leader.unit_instance_id
        assert detail["cause_id"] == bearer_cause.cause_id
        assert {opt.option_id for opt in follow.options} == {
            registered[bearer][0].source_id,
            DECLINE_DESTRUCTION_REACTION_OPTION_ID,
        }
        branch = resume(branch)
        from tests.retained_attack_helpers import assert_unanswered_retention_owns_attack

        assert_unanswered_retention_owns_attack(branch, victim=bearer, deferred=True)
        check_deferred_packet(branch.lifecycle, bearer=bearer, victim=victim)
        check_deferred_bearer(branch, bearer=bearer, victim=victim, group=group)
        declined = resume(branch)
        decline_reply = declined.submit_option(
            request_id=follow.request_id,
            result_id="decline-deferred",
            option_id=DECLINE_DESTRUCTION_REACTION_OPTION_ID,
        )
        assert decline_reply.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        _check_mortal_removed(declined, bearer, bearer_cause.cause_id)
        assert_replay(declined)
        choice = branch.submit_option(
            request_id=follow.request_id,
            result_id="fight-bearer",
            option_id=registered[bearer][0].source_id,
        )
        assert choice.status_kind in {
            LifecycleStatusKind.WAITING_FOR_DECISION,
            LifecycleStatusKind.ADVANCED,
        }, choice.message
        selection_b = payload_object(
            events(branch.lifecycle, "fight_on_death_retention_selected")[-1].payload
        )
        assert selection_b["cause_id"] == bearer_cause.cause_id
        assert selection_b["selected_action"] == "fight"
        from warhammer40k_core.engine.physical_engagement import (
            current_physically_engaged_enemy_rules_unit_ids,
        )
        from warhammer40k_core.engine.retained_destruction_state import retained_destructions

        # The rear chariot is still present but cannot engage through the removed guard.
        accepted_state = branch.lifecycle.state
        assert accepted_state is not None
        assert accepted_state.battlefield_state is not None
        (waiting,) = retained_destructions(state=accepted_state)
        assert waiting.model_instance_id == bearer
        assert accepted_state.battlefield_state.model_placement_by_id(bearer) == waiting.placement
        assert accepted_state.battlefield_state.model_placement_or_none(victim) is None
        assert not current_physically_engaged_enemy_rules_unit_ids(
            state=accepted_state, unit_instance_id=group
        )
        branch = resume(branch)
        for _ in range(48):
            if events(branch.lifecycle, "fight_on_death_destruction_completed"):
                break
            next_request = begin(branch)
            assert next_request.decision_type not in {
                "select_destruction_reaction",
                "submit_melee_declaration",
            }
            submit_fixture_request(branch, next_request)
        else:
            pytest.fail("Retained bearer did not reach phase expiry")
        (closed,) = events(branch.lifecycle, "fight_on_death_destruction_completed")
        assert payload_object(closed.payload)["reason"] == "phase_end"
        assert payload_object(closed.payload)["cause_id"] == bearer_cause.cause_id
        _check_mortal_removed(branch, bearer, bearer_cause.cause_id)
        assert_replay(branch)
    answer = session.submit_option(
        request_id=pending.request_id,
        result_id="fight-back",
        option_id=registered[victim][0].source_id,
    )
    assert answer.status_kind in {
        LifecycleStatusKind.WAITING_FOR_DECISION,
        LifecycleStatusKind.ADVANCED,
    }, answer.message
    selection = payload_object(events(life, "fight_on_death_retention_selected")[-1].payload)
    assert selection["selected_action"] == "fight"
    assert selection["cause_id"] == resolved[-1]["cause_id"]
    assert_replay(session)
    if not precision:
        _assert_both_retained(
            session,
            group=group,
            guard=victim,
            bearer=bearer,
            option_id=registered[bearer][0].source_id,
            guard_cause_id=guard_cause.cause_id,
            bearer_cause_id=bearer_cause.cause_id,
        )


def _assert_both_retained(
    session: LocalGameSession,
    *,
    group: str,
    guard: str,
    bearer: str,
    option_id: str,
    guard_cause_id: str,
    bearer_cause_id: str,
) -> None:
    """Both casualties remain for one unit activation, even across damage kinds."""
    from tests.support.section02_consumers import payload_text
    from warhammer40k_core.engine.retained_destruction_state import retained_destructions

    branch = resume(session)
    offer = begin(branch)
    assert offer.actor_id == "player-a"
    assert offer.decision_type == "select_destruction_reaction"
    context = payload_object(payload_object(offer.payload)["destruction_context"])
    assert context["model_instance_id"] == bearer
    assert context["cause_id"] == bearer_cause_id
    choose(branch, option_id, result_id="second-fight-back")
    branch = resume(branch)
    state = branch.lifecycle.state
    assert state is not None
    field = state.battlefield_state
    assert field is not None
    expected = {guard: guard_cause_id, bearer: bearer_cause_id}
    waiting = retained_destructions(state=state)
    assert {r.model_instance_id: r.cause_id for r in waiting} == expected
    for r in waiting:
        assert field.model_placement_by_id(r.model_instance_id) == r.placement
    assert len(events(branch.lifecycle, "attack_sequence_completed")) == 1
    assert not events(branch.lifecycle, "fight_on_death_destruction_completed")
    declarations = 0
    for _ in range(80):
        if len(events(branch.lifecycle, "fight_on_death_destruction_completed")) == 2:
            break
        request = begin(branch)
        assert request.decision_type != "select_destruction_reaction"
        if request.decision_type == "submit_melee_declaration":
            declarations += 1
            assert request.actor_id == "player-a"
            assert guard in {payload_text(r["model_instance_id"]) for r in weapon_rows(request)}
        submit_fixture_request(branch, request)
    else:
        pytest.fail("Paired direct and mortal casualties did not complete")
    assert declarations == 1
    life = branch.lifecycle
    records = life.decision_controller.event_log.records
    original = events(life, "attack_sequence_completed")[0]
    activation, completion = [
        event
        for event in records
        if event.event_type in {"fight_activation_selected", "unit_has_fought"}
        and payload_object(payload_object(event.payload)["activation_selection"])[
            "unit_instance_id"
        ]
        == group
    ]
    assert records.index(original) < records.index(activation) < records.index(completion)
    closed = events(life, "fight_on_death_destruction_completed")
    assert len(closed) == 2
    assert {payload_text(payload_object(r.payload)["cause_id"]) for r in closed} == set(
        expected.values()
    )
    for event in closed:
        assert payload_object(event.payload)["reason"] == "unit_fight_completed"
        assert records.index(completion) < records.index(event)
    _check_mortal_removed(branch, bearer, bearer_cause_id)
    final = life.state
    assert final is not None
    assert final.battlefield_state is not None
    assert final.battlefield_state.model_placement_or_none(guard) is None
    assert not retained_destructions(state=final)
    (cause,) = (
        c for c in final.model_destruction_cause_authorities if c.cause_id == guard_cause_id
    )
    assert cause.is_consumed
    (removed,) = (
        e
        for e in events(life, "model_destroyed")
        if payload_object(e.payload)["model_instance_id"] == guard
    )
    assert cause.model_destroyed_event == removed
    assert_replay(resume(branch))


def _assert_same_attack_lease(
    life: GameLifecycle, bearer: str, victim: str, unrelated: str, *, two: bool
) -> None:
    from warhammer40k_core.engine.attack_ability_source_retention import (
        attack_ability_source_model_ids,
    )

    state = life.state
    assert state is not None
    records = life.decision_controller.event_log.records
    causes = {
        cause.model_instance_id: cause
        for cause in state.model_destruction_cause_authorities
        if cause.model_instance_id in {bearer, victim}
    }
    first, second = causes[bearer], causes[victim]
    assert first.rules_unit_instance_id == second.rules_unit_instance_id
    assert first.physical_unit_instance_id != second.physical_unit_instance_id
    assert first.parent_cause_ids == second.parent_cause_ids == ()
    if two:
        from warhammer40k_core.engine.model_destruction_cause_authority import (
            ModelDestructionCauseKind,
        )

        assert first.cause_kind is ModelDestructionCauseKind.MORTAL_WOUND
        assert second.cause_kind is ModelDestructionCauseKind.MORTAL_WOUND
        earlier = payload_object(first.producer_context["source_context"])
        later = payload_object(second.producer_context["source_context"])
        sequence = earlier["sequence_id"]
        assert isinstance(sequence, str)
        assert later["sequence_id"] == sequence
        assert earlier["attack_context_ids"] != later["attack_context_ids"]
        for cause, origin, mid in ((first, earlier, bearer), (second, later, victim)):
            assert origin["source_kind"] == "devastating_wounds"
            assert origin["target_unit_instance_id"] == first.rules_unit_instance_id
            app = payload_object(cause.producer_context["application"])
            assert app["spill_over"] is False
            assert app["mortal_wounds"] == 1
            rows = app["applications"]
            assert isinstance(rows, list)
            (damage,) = rows
            assert payload_object(damage)["model_instance_id"] == mid
            assert payload_object(damage)["destroyed"] is True
            (event,) = (
                event
                for event in events(life, "devastating_wounds_mortal_wounds_applied")
                if payload_object(event.payload)["attack_context_ids"]
                == origin["attack_context_ids"]
            )
            assert payload_object(event.payload)["sequence_id"] == sequence
            assert payload_object(event.payload)["mortal_wound_application"] == app
            assert records.index(cause.logical_death_event) < records.index(event)
            if mid == bearer:
                assert records.index(event) < records.index(second.logical_death_event)
    else:
        sequence = first.producer_context["sequence_id"]
        assert isinstance(sequence, str)
        assert second.producer_context["sequence_id"] == sequence
    (start,) = (
        e
        for e in events(life, "attack_ability_source_retained")
        if payload_object(payload_object(e.payload)["effect_payload"])["model_instance_id"]
        == bearer
    )
    effect = payload_object(start.payload)
    owner = payload_object(effect["effect_payload"])
    assert owner["sequence_id"] == sequence
    assert owner["physical_unit_instance_id"] == first.physical_unit_instance_id
    assert effect["target_unit_instance_ids"] == [first.rules_unit_instance_id]
    (expired,) = events(life, "attack_ability_sources_expired")
    expiry = payload_object(expired.payload)
    assert expiry["sequence_id"] == sequence
    ids = expiry["effect_ids"]
    assert isinstance(ids, list)
    assert effect["effect_id"] in ids
    (resolved,) = events(life, "attack_sequence_attacks_resolved")
    assert payload_object(resolved.payload)["sequence_id"] == sequence
    trigger = events(life, "fight_on_death_retention_trigger_resolved")[-1]
    assert payload_object(trigger.payload)["cause_id"] == second.cause_id
    assert (
        records.index(start)
        < records.index(first.logical_death_event)
        < records.index(second.logical_death_event)
        < records.index(expired)
        < records.index(resolved)
        < records.index(trigger)
    )
    assert bearer not in attack_ability_source_model_ids(
        state=state, rules_unit_instance_id=second.rules_unit_instance_id
    )

    from copy import deepcopy
    from typing import cast

    from warhammer40k_core.engine.effects import PersistingEffectPayload
    from warhammer40k_core.engine.phase import GameLifecycleError

    saved = life.to_payload()
    revived = deepcopy(saved)
    revived["state"]["persisting_effects"].append(cast(PersistingEffectPayload, deepcopy(effect)))
    with pytest.raises(GameLifecycleError, match="Attack ability source inventory drift"):
        GameLifecycle.from_payload(revived)
    for marker, mutation, reason in (
        (start, "owner", "Retained attack source at logical death drift"),
        (expired, "missing", "Retained attack source expiration drift"),
        (expired, "surplus", "Retained attack source expiration drift"),
        (expired, "reverse", "Retained attack source expiration drift"),
    ):
        changed = deepcopy(saved)
        (row,) = (
            event
            for event in changed["decisions"]["event_log"]
            if event["event_id"] == marker.event_id
        )
        data = payload_object(row["payload"])
        if mutation == "owner":
            assert data["owner_player_id"] == "player-a"
            data["owner_player_id"] = "player-b"
        else:
            keys = data["effect_ids"]
            assert isinstance(keys, list)
            assert keys == ids
            assert len(keys) >= 2
            if mutation == "missing":
                keys.remove(effect["effect_id"])
            elif mutation == "surplus":
                # Same datasheet, real model, outside this attached unit.
                extra = f"attack-ability-source:{sequence}:{unrelated}"
                assert extra not in keys
                keys.append(extra)
                keys.sort(key=str)
            else:
                keys.reverse()
            assert keys != ids
        with pytest.raises(GameLifecycleError, match=reason):
            GameLifecycle.from_payload(changed)


def _check_mortal_removed(branch: LocalGameSession, bearer: str, cause_id: str) -> None:
    state = branch.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert state.battlefield_state.model_placement_or_none(bearer) is None
    (cause,) = (c for c in state.model_destruction_cause_authorities if c.cause_id == cause_id)
    assert cause.is_consumed
    (removed,) = (
        e
        for e in events(branch.lifecycle, "model_destroyed")
        if payload_object(e.payload)["model_instance_id"] == bearer
    )
    assert cause.model_destroyed_event == removed
    assert payload_object(removed.payload)["damage_kind"] == "mortal"
    assert len(events(branch.lifecycle, "fight_on_death_retention_selected")) == 2


def check_deferred_packet(life: GameLifecycle, *, bearer: str, victim: str) -> None:
    from copy import deepcopy

    from tests.support.section02_consumers import payload_int, payload_text
    from warhammer40k_core.engine.event_log import JsonValue
    from warhammer40k_core.engine.phase import GameLifecycleError

    state = life.state
    assert state is not None
    (direct,) = (
        c for c in state.model_destruction_cause_authorities if c.model_instance_id == victim
    )
    (mortal,) = (
        c for c in state.model_destruction_cause_authorities if c.model_instance_id == bearer
    )
    source = payload_object(mortal.producer_context["source_context"])
    (packet,) = (
        event
        for event in events(life, "devastating_wounds_mortal_wounds_applied")
        if payload_object(event.payload)["attack_context_ids"] == source["attack_context_ids"]
    )
    original = payload_object(packet.payload)
    assert original["sequence_id"] == direct.producer_context["sequence_id"]
    assert original["target_unit_instance_id"] == mortal.rules_unit_instance_id
    assert original["mortal_wound_application"] == mortal.producer_context["application"]
    assert original["mortal_wounds"] == 6
    saved = life.to_payload()
    for boundary_id in (None, packet.event_id):
        detached = deepcopy(saved)
        fight = detached["state"]["fight_phase_state"]
        assert fight is not None
        host = fight["attack_sequence"]
        assert host is not None
        assert host["attacks_resolved_event_id"] != boundary_id
        host["attacks_resolved_event_id"] = boundary_id
        with pytest.raises(
            GameLifecycleError, match="Deferred mortal-wound active attack boundary drift"
        ):
            GameLifecycle.from_payload(detached)
    changes: tuple[tuple[str, JsonValue], ...] = (
        ("attack_context_ids", [direct.producer_context["attack_context_id"]]),
        ("target_unit_instance_id", mortal.physical_unit_instance_id),
        ("attacking_unit_instance_id", mortal.rules_unit_instance_id),
        ("mortal_wounds", payload_int(original["mortal_wounds"]) + 1),
        ("source_rule_id", "weapon-ability:lethal-hits"),
        ("sequence_id", payload_text(original["sequence_id"]) + ":stale"),
        ("applications", victim),
    )
    for field, value in changes:
        altered = deepcopy(saved)
        (row,) = (
            item
            for item in altered["decisions"]["event_log"]
            if item["event_id"] == packet.event_id
        )
        detail = payload_object(row["payload"])
        if field == "applications":
            applications = payload_object(detail["mortal_wound_application"])[field]
            assert isinstance(applications, list)
            payload_object(applications[-1])["model_instance_id"] = value
        else:
            detail[field] = value
        assert detail != original
        with pytest.raises(
            GameLifecycleError, match="Deferred mortal-wound application packet drift"
        ):
            GameLifecycle.from_payload(altered)
    # Agreement between the packet and the cause cannot override the opening authority.
    changed = deepcopy(saved)
    (changed_cause,) = (
        c
        for c in changed["state"]["model_destruction_cause_authorities"]
        if c["cause_id"] == mortal.cause_id
    )
    (packet_event,) = (
        item for item in changed["decisions"]["event_log"] if item["event_id"] == packet.event_id
    )
    applied = payload_object(payload_object(packet_event["payload"])["mortal_wound_application"])
    recorded = payload_object(changed_cause["producer_context"]["application"])
    assert applied == recorded
    assert recorded["spill_over"] is False
    applied["spill_over"] = recorded["spill_over"] = True
    with pytest.raises(GameLifecycleError, match="Deferred mortal-wound source authority drift"):
        GameLifecycle.from_payload(changed)


def check_deferred_bearer(
    session: LocalGameSession, *, bearer: str, victim: str, group: str
) -> None:
    import json

    from tests.support.section02_consumers import payload_text
    from warhammer40k_core.adapters.access_control import ViewerContext
    from warhammer40k_core.adapters.event_stream import EventStreamCursor
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.phase import GameLifecycleError

    life = session.lifecycle
    state = life.state
    assert state is not None
    (cause,) = (
        c for c in state.model_destruction_cause_authorities if c.model_instance_id == bearer
    )
    source = payload_object(cause.producer_context["source_context"])
    assert source["source_kind"] == "devastating_wounds"
    assert source["target_unit_instance_id"] == group == cause.rules_unit_instance_id
    request = life.pending_decision_request()
    assert request is not None
    checkpoint = session.to_persistence_payload()
    aliases = {request.request_id}
    declines: set[str] = set()
    packet_ids: set[str] = set()
    for player in ("player-a", "player-b"):
        viewer = ViewerContext.for_player(player)
        projection = session.view_for_context(viewer=viewer)
        offered = projection["pending_decision"]
        assert offered is not None
        assert offered["actor_id"] == "player-a"
        assert offered["decision_type"] == "select_destruction_reaction"
        aliases.add(offered["request_id"])
        detail = payload_object(payload_object(offered["payload"])["destruction_context"])
        assert detail["context_kind"] == "fight_on_death_retention"
        assert detail["target_unit_instance_id"] == cause.physical_unit_instance_id
        assert detail["model_instance_id"] == bearer
        assert {o["option_id"] for o in offered["options"]} == {
            o.option_id for o in request.options
        }
        stream = session.events_since_for_context(EventStreamCursor(), viewer=viewer)
        public = json.dumps([projection, stream])
        for token in (
            "cause_id",
            "logical_death_event_id",
            "retention_sha256",
            "logical_death_cause_binding",
            "model_logical_death_recorded",
            "attack_ability_source_retained",
            "attack_ability_sources_expired",
            "fight_on_death_retention_trigger_resolved",
            "fight_on_death_retention_opened",
            "mortal_wound_application_started",
        ):
            assert json.dumps(token) not in public
        (event,) = (
            e
            for e in stream["events"]
            if e["event_type"] == "devastating_wounds_mortal_wounds_applied"
            and payload_object(e["payload"])["attack_context_ids"] == source["attack_context_ids"]
        )
        packet_ids.add(event["event_id"])
        packet = payload_object(event["payload"])
        for key in ("sequence_id", "attacking_unit_instance_id", "target_unit_instance_id"):
            assert packet[key] == source[key]
        assert packet["source_rule_id"] == "weapon-ability:devastating-wounds"
        application = payload_object(packet["mortal_wound_application"])
        assert application["mortal_wounds"] == packet["mortal_wounds"]
        entries = application["applications"]
        assert isinstance(entries, list)
        assert payload_object(entries[-1])["model_instance_id"] == bearer
        assert payload_object(entries[-1])["destroyed"] is True
        (selection,) = (
            payload_object(e["payload"])
            for e in stream["events"]
            if e["event_type"] == "fight_on_death_retention_selected"
        )
        assert selection["model_instance_id"] == victim
        assert selection["selected_action"] is None
        assert selection["selected_source_id"] is None
        old = payload_text(selection["request_id"])
        declines.add(old)
        owner = player == "player-a"
        with pytest.raises(
            GameLifecycleError, match="stale or unissued" if owner else "does not own"
        ):
            session.submit_viewer_option(
                viewer=viewer,
                request_id=old if owner else offered["request_id"],
                option_id=DECLINE_DESTRUCTION_REACTION_OPTION_ID,
                result_id="forbidden-deferred-response",
            )
        assert session.to_persistence_payload() == checkpoint
        assert session.view_for_context(viewer=viewer) == projection
        assert session.events_since_for_context(EventStreamCursor(), viewer=viewer) == stream
    assert len(aliases) == 3
    assert len(declines) == len(packet_ids) == 2
    assert declines.isdisjoint(aliases)


def test_retained_catalog_rejects_surplus_disguised_grant_before_attack() -> None:
    """A surplus grant on a bystander cannot pose as an independent model rule."""
    from copy import deepcopy

    from tests.factions.chaos_daemons.december_game import exact_restore
    from warhammer40k_core.engine.phase import GameLifecycleError

    life, units = formation_model_scene(
        config=attached_hellflayers_config(1),
        poses={
            "harp": (Pose.at(5, 55),),
            "other": (Pose.at(10, 55),),
            "leader": (Pose.at(20, 55),),
            "guard": (Pose.at(25, 55),),
            "belakor": (Pose.at(30, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    checkpoint = exact_restore(life).to_payload()
    (guard,) = units["guard"].own_model_ids()
    (other,) = units["harp"].own_model_ids()
    for disguise_consumer in (False, True):
        saved = deepcopy(checkpoint)
        inventory = saved["state"]["destruction_reaction_sources_by_model_id"]
        (clone,) = deepcopy(inventory[guard])
        clone["source_id"] = "unrelated:retention"
        clone["source_rule_id"] = "unrelated:rule"
        descriptor = payload_object(clone["payload"])
        descriptor.pop("bearer_model_instance_id")
        descriptor["model_instance_id"] = other
        descriptor["unit_instance_id"] = units["harp"].unit_instance_id
        if disguise_consumer:
            descriptor["consumer_id"] = "unrelated:consumer"
        assert other not in inventory
        inventory[other] = [clone]
        with pytest.raises(GameLifecycleError, match="Unit retention registry drift"):
            GameLifecycle.from_payload(saved)


def test_frenzy_after_crushing_impact_keeps_guard_until_charge_end() -> None:
    _impact_after_shooting(focused=True)


def test_crushing_impact_spares_guard_on_one_wound() -> None:
    _impact_after_shooting(focused=False)


def _impact_after_shooting(*, focused: bool) -> None:
    from copy import deepcopy

    from tests.support.section10_fixtures import submit
    from tests.support.section11_fixtures import propose, targets, witness
    from tests.support.sorcerer_native import native_choice
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.retained_destruction_state import retained_destructions

    life, units = formation_model_scene(
        config=replace(attached_hellflayers_config(1), private_rng_seed="03" * 32),
        poses={
            "harp": (Pose.at(5, 55),),
            "other": (Pose.at(10, 55),),
            "leader": (Pose.at(20, 55),),
            "guard": (Pose.at(25, 55),),
            "belakor": (Pose.at(35, 55),),
        },
        battle_phase=BattlePhase.COMMAND,
        turn_player_id="player-b",
    )
    target = "attached-unit:" + units["guard"].unit_instance_id
    (guard,) = units["guard"].own_models
    victim = guard.model_instance_id
    (bearer,) = units["leader"].own_model_ids()
    source = units["belakor"]
    (monster,) = source.own_model_ids()
    assert "MONSTER" in source.keywords
    assert guard.current_wounds == 7
    session = formation_session(life)
    for i in range(30):
        pending = begin(session)
        if pending.decision_type == "select_shooting_unit":
            break
        if pending.decision_type == "select_movement_action":
            choose(session, "remain_stationary", result_id=f"stationary-{i}")
        else:
            native_choice(session)
    else:
        pytest.fail("Did not reach shooting")
    state = life.state
    assert state is not None
    assert state.command_point_total("player-b") >= 1
    choose(session, source.unit_instance_id, result_id="attacker")
    choose(session, "decline_shooting_unit_grant", result_id="decline")
    for _ in range(8):
        pending = begin(session)
        if pending.decision_type == "select_shooting_type":
            break
        native_choice(session)
    else:
        pytest.fail("No shooting type")
    kind = pending.options[0].option_id
    declaration = choose(session, kind, result_id="normal")
    profile = "000001148:betraying-shades:" + ("focused-witchfire" if focused else "witchfire")
    (shot,) = (w for w in weapon_rows(declaration) if w["weapon_profile_id"] == profile)
    fired = submit(session, [shot], [target], kind)
    assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
    for i in range(70):
        request = begin(session)
        if request.decision_type == "select_charging_unit":
            break
        assert request.decision_type != "select_destruction_reaction", "Lethal shot"
        if request.decision_type == "select_shooting_unit":
            choose(session, "complete_shooting_phase", result_id=f"end-shooting-{i}")
        else:
            native_choice(session)
    else:
        pytest.fail("No charge")
    from warhammer40k_core.engine.damage_allocation import model_by_id

    guard = model_by_id(state=state, model_instance_id=victim)
    assert 0 < guard.current_wounds < 7, guard.current_wounds
    assert not events(life, "model_destroyed")
    if focused:
        assert guard.current_wounds == 3
        (hazard,) = events(life, "hazardous_test_resolved")
        check = payload_object(hazard.payload)
        assert check["hazardous_weapon_profile_ids"] == [profile]
        assert payload_object(check["roll_state"])["current_values"] == [5]
        assert check["mortal_wounds"] == 0
    else:
        assert guard.current_wounds == 5
        assert not events(life, "hazardous_test_resolved")
    query = choose(session, source.unit_instance_id, result_id="charge")
    while query.decision_type == "use_stratagem":
        native_choice(session)
        query = begin(session)
    assert query.decision_type == "select_charge_targets"
    issued = targets(session, (target,))
    while issued.decision_type == "use_stratagem":
        native_choice(session)
        issued = begin(session)
    assert issued.decision_type == "submit_movement_proposal"
    path = witness(state, source.unit_instance_id, 110 / 25.4 - 10)
    charge = propose(session, source.unit_instance_id, (target,), path, result_id="contact")
    assert charge.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, charge.message
    offer = begin(session)
    while offer.decision_type == "use_stratagem" and not any(
        "crushing-impact" in o.option_id for o in offer.options
    ):
        native_choice(session)
        offer = begin(session)
    assert offer.decision_type == "use_stratagem", (
        offer.decision_type,
        [o.option_id for o in offer.options],
    )
    choices = [o for o in offer.options if "crushing-impact" in o.option_id]
    assert len(choices) == 1, [o.option_id for o in offer.options]
    ledger_before = state.command_point_ledger_for_player("player-b")
    choose(session, choices[0].option_id, result_id="impact")
    assert life.state is not None
    ledger = life.state.command_point_ledger_for_player("player-b")
    (debit,) = ledger.transactions[len(ledger_before.transactions) :]
    (use,) = (
        item for item in life.state.stratagem_use_records if item.request_id == offer.request_id
    )
    assert debit.player_id == use.player_id == "player-b"
    assert debit.amount == -use.command_point_cost == -1
    assert debit.source_id == use.use_id
    assert debit.transaction_id == use.command_point_transaction_id
    if not focused:
        request = begin(session)
        assert request.actor_id == "player-b"
        assert request.decision_type == "submit_movement_proposal"
        assert state.current_battle_phase is BattlePhase.FIGHT
        (movement,) = events(life, "fight_movement_requested")
        context = payload_object(payload_object(movement.payload)["context"])
        assert context["fight_movement_step"] == "pile_in"
        assert context["eligible_unit_ids"] == [source.unit_instance_id]
        assert context["legal_target_unit_instance_ids"] == [target]
        (impact,) = events(life, "crushing_impact_resolved")
        payload = payload_object(impact.payload)
        assert payload["source_model_instance_id"] == monster
        assert payload["target_unit_instance_id"] == target
        assert payload["source_mortal_wounds"] == payload["enemy_mortal_wounds"] == 4
        losses = payload_object(payload["enemy_mortal_wound_application"])["applications"]
        assert isinstance(losses, list)
        assert len(losses) == 4
        for remaining, item in zip((4, 3, 2, 1), losses, strict=True):
            damage = payload_object(item)
            assert damage["model_instance_id"] == victim
            assert damage["starting_wounds_remaining"] == remaining + 1
            assert damage["final_wounds_remaining"] == remaining
            assert damage["destroyed"] is False
        assert model_by_id(state=state, model_instance_id=victim).current_wounds == 1
        assert state.battlefield_state is not None
        assert state.battlefield_state.model_placement_or_none(victim) is not None
        assert not events(life, "model_destroyed")
        assert not events(life, "fight_on_death_retention_trigger_resolved")
        assert not retained_destructions(state=state)
        resume(session)
        assert_replay(session)
        return
    for _ in range(18):
        q = begin(session)
        if q.decision_type == "select_destruction_reaction":
            break
        assert q.decision_type != "submit_movement_proposal", [
            (payload_object(e.payload)["enemy_mortal_wounds"], guard.current_wounds)
            for e in events(life, "crushing_impact_resolved")
        ]
        assert q.decision_type != "select_charging_unit", (
            guard.current_wounds,
            [e.payload for e in events(life, "crushing_impact_resolved")],
        )
        native_choice(session)
    else:
        pytest.fail("No retention")
    assert q.actor_id == "player-a"
    data = payload_object(payload_object(q.payload)["destruction_context"])
    assert data["model_instance_id"] == victim
    assert data["context_kind"] == "fight_on_death_retention"
    (trigger,) = events(life, "fight_on_death_retention_trigger_resolved")
    row = payload_object(trigger.payload)
    assert row["trigger_roll"] is None
    rule = payload_object(row["source"])
    assert rule["source_rule_id"] == FRENZY
    assert payload_object(rule["payload"])["bearer_model_instance_id"] == bearer
    option = rule["source_id"]
    assert isinstance(option, str)
    assert {o.option_id for o in q.options} == {option, DECLINE_DESTRUCTION_REACTION_OPTION_ID}
    for accept in (True, False):
        branch = resume(session)
        choose(
            branch,
            option if accept else DECLINE_DESTRUCTION_REACTION_OPTION_ID,
            result_id="retain" if accept else "decline-guard",
        )
        game = branch.lifecycle
        for _ in range(16):
            next_request = begin(branch)
            assert game.state is not None
            if game.state.current_battle_phase is not BattlePhase.CHARGE:
                break
            assert next_request.decision_type not in (
                "submit_melee_declaration",
                "select_destruction_reaction",
            )
            native_choice(branch)
        else:
            pytest.fail("No end charge")
        (impact,) = events(game, "crushing_impact_resolved")
        assert payload_object(impact.payload)["source_model_instance_id"] == monster
        assert payload_object(impact.payload)["target_unit_instance_id"] == target
        assert payload_object(impact.payload)["enemy_mortal_wounds"] == 5
        assert game.state is not None
        assert game.state.battlefield_state is not None
        (removed,) = events(game, "model_destroyed")
        assert payload_object(removed.payload)["model_instance_id"] == victim
        closed = events(game, "fight_on_death_destruction_completed")
        assert len(closed) == int(accept)
        if accept:
            assert payload_object(closed[0].payload)["reason"] == "phase_end"
            assert payload_object(closed[0].payload)["cause_id"] == data["cause_id"]
        assert not retained_destructions(state=game.state)
        assert game.state.battlefield_state.model_placement_or_none(victim) is None
        assert not events(game, "fight_activation_selected")
        assert_replay(branch)
        assert game.state.command_point_ledger_for_player("player-b") == ledger
        assert game.state.current_battle_phase is BattlePhase.FIGHT
        changed = deepcopy(game.to_payload())
        scopes = [
            payload_object(item["payload"])
            for item in changed["decisions"]["event_log"]
            if item["event_type"]
            in ("fight_on_death_retention_opened", "fight_on_death_destruction_ready")
        ]
        assert len(scopes) == 1 + int(accept)
        for scope in scopes:
            assert scope["phase"] == BattlePhase.CHARGE.value
            scope["phase"] = BattlePhase.FIGHT.value
        with pytest.raises(GameLifecycleError, match="Fight On Death opening timing drift"):
            GameLifecycle.from_payload(changed)
        if accept:
            corrupt = deepcopy(game.to_payload())
            (ready,) = [
                payload_object(item["payload"])
                for item in corrupt["decisions"]["event_log"]
                if item["event_type"] == "fight_on_death_destruction_ready"
            ]
            assert ready["battle_round"] == 1
            ready["battle_round"] = True
            with pytest.raises(
                GameLifecycleError, match="Fight On Death cleanup timing authority drift"
            ):
                GameLifecycle.from_payload(corrupt)

            from tests.retained_attack_helpers import assert_retention_ended_in_phase

            assert_retention_ended_in_phase(game, BattlePhase.CHARGE, session)
