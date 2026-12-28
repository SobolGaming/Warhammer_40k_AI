from __future__ import annotations

from dataclasses import replace
from typing import cast

from tests.phase13b_shooting_declaration_helpers import (
    _canonical_catalog,
    _compact_intercessor_catalog,
    _compact_shooting_lifecycle,
)
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.core.detachment import StratagemDefinition as CatalogStratagemDefinition
from warhammer40k_core.core.weapon_profiles import AttackProfile, DamageProfile, WeaponKeyword
from warhammer40k_core.engine.damage_allocation import (
    DestructionReactionKind,
    DestructionReactionSource,
    FeelNoPainSource,
)
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    retained_attack_sources_2026_09 as retained_sources,
)


def for_the_chapter_catalog(*, hazardous: bool = False) -> ArmyCatalog:
    catalog = lethal_retained_attack_catalog()
    if hazardous:
        catalog = replace(
            catalog,
            wargear=tuple(
                replace(
                    wargear,
                    weapon_profiles=tuple(
                        replace(profile, keywords=(*profile.keywords, WeaponKeyword.HAZARDOUS))
                        for profile in wargear.weapon_profiles
                    ),
                )
                for wargear in catalog.wargear
            ),
        )
    rule_ir = retained_sources.rule_ir_for_source(retained_sources.FOR_THE_CHAPTER_SOURCE_ID)
    ability = DatasheetAbilityDescriptor(
        ability_id=rule_ir.source_id,
        name="For the Chapter!",
        source_id=rule_ir.source_id,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        source_kind=CatalogAbilitySourceKind.DATASHEET,
        effect_description=rule_ir.normalized_text,
        rule_ir_payload=cast(CatalogJsonObject, rule_ir.to_payload()),
    )
    return replace(
        catalog,
        datasheets=tuple(
            replace(sheet, abilities=(*sheet.abilities, ability)) for sheet in catalog.datasheets
        ),
    )


def unending_fidelity_catalog() -> ArmyCatalog:
    catalog = _compact_intercessor_catalog(lethal_retained_attack_catalog())
    profile = retained_sources.stratagem_profile()
    detachment = replace(
        catalog.detachments[0],
        canonical_detachment_id=profile.detachment_id,
        detachment_id=profile.detachment_id,
        name="Hallowed Conclave rule consumer fixture",
        stratagem_ids=(profile.stratagem_id,),
    )
    return replace(
        catalog,
        factions=tuple(
            replace(faction, faction_keywords=(*faction.faction_keywords, "GREY KNIGHTS"))
            for faction in catalog.factions
        ),
        datasheets=tuple(
            replace(
                sheet,
                keywords=replace(
                    sheet.keywords,
                    faction_keywords=(*sheet.keywords.faction_keywords, "GREY KNIGHTS"),
                ),
                wargear_options=tuple(
                    replace(
                        option,
                        default_wargear_ids=("core-leader-blade", "core-bolt-rifle"),
                        allowed_wargear_ids=("core-leader-blade", "core-bolt-rifle"),
                        min_selections=2,
                        max_selections=2,
                    )
                    for option in sheet.wargear_options
                )
                if sheet.datasheet_id in {"core-character-leader", "core-intercessor-like-infantry"}
                else sheet.wargear_options,
            )
            for sheet in catalog.datasheets
        ),
        detachments=(*catalog.detachments, detachment),
        stratagems=(
            *catalog.stratagems,
            CatalogStratagemDefinition(
                stratagem_id=profile.stratagem_id,
                name=profile.name,
                source_id=profile.source_id,
                command_point_cost=profile.command_point_cost,
            ),
        ),
        wargear=tuple(
            replace(
                wargear,
                weapon_profiles=tuple(
                    replace(weapon, keywords=(*weapon.keywords, WeaponKeyword.PISTOL))
                    for weapon in wargear.weapon_profiles
                ),
            )
            if wargear.wargear_id == "core-bolt-rifle"
            else wargear
            for wargear in catalog.wargear
        ),
    )


def lethal_retained_attack_catalog() -> ArmyCatalog:
    catalog = _canonical_catalog()
    return replace(
        catalog,
        wargear=tuple(
            replace(
                wargear,
                weapon_profiles=tuple(
                    replace(
                        profile,
                        attack_profile=AttackProfile.fixed(1),
                        damage_profile=DamageProfile.fixed(100),
                        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 100),
                        armor_penetration=CharacteristicValue.from_raw(
                            Characteristic.ARMOR_PENETRATION, -10
                        ),
                        keywords=(WeaponKeyword.TORRENT,),
                        abilities=(),
                    )
                    for profile in wargear.weapon_profiles
                ),
            )
            for wargear in catalog.wargear
        ),
    )


def pending_retained_attack(
    *,
    game_id: str = "order-30-presence",
    deadly_demise: bool = False,
    cleanup_feel_no_pain: bool = False,
    collateral_retention: bool = False,
    trigger_threshold: int | None = None,
    parent_retention: bool = True,
    conditional_grant: bool = False,
    additional_grant: bool = False,
    counter_shooting: bool = False,
    stop_after_removal: bool = False,
    reaction_kind: DestructionReactionKind = DestructionReactionKind.FIGHT_ON_DEATH,
) -> tuple[LocalGameSession, str]:
    lifecycle, units = _compact_shooting_lifecycle(
        catalog=lethal_retained_attack_catalog(),
        game_id=game_id,
        alpha_unit_ids=("intercessor-1", "intercessor-2"),
        enemy_model_count=3,
    )
    state = lifecycle.state
    assert state is not None
    model_id = units["enemy"].own_models[0].model_instance_id
    if counter_shooting:
        state.record_model_destruction_reaction_sources(
            model_instance_id=units["intercessor-1"].own_models[0].model_instance_id,
            sources=(
                DestructionReactionSource(
                    source_id="order-30-counter-shooting",
                    source_rule_id="order-30-counter-shooting",
                    reaction_kind=DestructionReactionKind.SHOOT_ON_DEATH,
                ),
            ),
        )
    if conditional_grant:
        state.record_persisting_effect(
            PersistingEffect(
                effect_id="order-30-grant-effect",
                source_rule_id="order-30-grant-rule",
                owner_player_id="player-b",
                target_unit_instance_ids=(units["enemy"].unit_instance_id,),
                started_battle_round=state.battle_round,
                started_phase=BattlePhase.SHOOTING,
                expiration=EffectExpiration.end_phase(
                    battle_round=state.battle_round,
                    phase=BattlePhase.SHOOTING,
                    player_id="player-a",
                ),
                effect_payload={"effect_kind": "order-30-test-grant"},
            )
        )
    mandatory_sources = (
        (
            DestructionReactionSource(
                source_id="order-30-deadly-demise",
                source_rule_id="order-30-deadly-demise",
                reaction_kind=DestructionReactionKind.DEADLY_DEMISE,
                optional=False,
                payload={
                    "trigger_roll_threshold": 1,
                    "range_inches": 25.0 if collateral_retention or cleanup_feel_no_pain else 6.0,
                    "mortal_wounds": {"kind": "fixed", "value": 100 if collateral_retention else 1},
                },
            ),
        )
        if deadly_demise
        else ()
    )
    state.record_model_destruction_reaction_sources(
        model_instance_id=model_id,
        sources=(
            *(
                (
                    DestructionReactionSource(
                        source_id="order-30-fight-on-death",
                        source_rule_id="order-30-fight-on-death",
                        reaction_kind=reaction_kind,
                        payload={
                            "requires_active_persisting_effect": {
                                "source_rule_id": "order-30-grant-rule",
                                "target_unit_instance_id": units["enemy"].unit_instance_id,
                            }
                        }
                        if conditional_grant
                        else None
                        if trigger_threshold is None
                        else {"trigger_roll_threshold": trigger_threshold},
                    ),
                )
                if parent_retention
                else ()
            ),
            *mandatory_sources,
            *(
                (
                    DestructionReactionSource(
                        source_id="order-30-alternate-grant",
                        source_rule_id="order-30-alternate-grant-rule",
                        reaction_kind=DestructionReactionKind.FIGHT_ON_DEATH,
                    ),
                )
                if additional_grant
                else ()
            ),
        ),
    )
    if collateral_retention:
        state.record_model_destruction_reaction_sources(
            model_instance_id=units["intercessor-1"].own_models[0].model_instance_id,
            sources=(
                DestructionReactionSource(
                    source_id="order-30-collateral-fight-on-death",
                    source_rule_id="order-30-collateral-fight-on-death",
                    reaction_kind=DestructionReactionKind.FIGHT_ON_DEATH,
                ),
            ),
        )
    if cleanup_feel_no_pain:
        state.record_model_feel_no_pain_sources(
            model_instance_id=units["intercessor-1"].own_models[0].model_instance_id,
            decline_allowed=True,
            sources=(FeelNoPainSource(source_id="order-30-fnp", threshold=6),),
        )
    session = LocalGameSession(lifecycle=GameLifecycle.from_payload(lifecycle.to_payload()))
    for _ in range(30):
        current = session.lifecycle.state
        assert current is not None
        assert current.battlefield_state is not None
        if stop_after_removal and model_id in current.battlefield_state.removed_model_ids:
            return session, model_id
        request = pending_request(session)
        if request.decision_type == "select_destruction_reaction":
            return session, model_id
        submit_fixture_request(session, request)
    raise AssertionError("Fight On Death choice was not reached.")


def assert_unanswered_retention_owns_attack(
    session: LocalGameSession, *, victim: str, deferred: bool
) -> None:
    """A pending casualty must still own the live attack before either response."""
    from copy import deepcopy

    import pytest

    from warhammer40k_core.engine.attack_completion_authority import ATTACK_COMPLETION_STATE_EVENT
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.phase import GameLifecycleError

    request = session.lifecycle.pending_decision_request()
    assert request is not None
    assert request.decision_type == "select_destruction_reaction"
    assert isinstance(request.payload, dict)
    context = request.payload["destruction_context"]
    assert isinstance(context, dict)
    assert context["model_instance_id"] == victim
    assert context["context_kind"] == "fight_on_death_retention"
    assert len(request.options) == 2
    assert DECLINE_DESTRUCTION_REACTION_OPTION_ID in {o.option_id for o in request.options}
    clean = session.to_persistence_payload()
    changes = (
        ("spent-packet", "attack_sequence_completed", ATTACK_COMPLETION_STATE_EVENT)
        if deferred
        else ("missing-direct-casualty", "attack_sequence_completed")
    )
    for change in changes:
        branch = session.fork()
        life = branch.lifecycle
        state = life.state
        assert state is not None
        fight = state.fight_phase_state
        assert fight is not None
        host = fight.attack_sequence
        assert host is not None
        assert host.is_complete
        assert host.attacks_resolved_event_id is not None
        pending = host.current_pending_attack_destruction
        if deferred:
            assert pending is None
        else:
            assert pending is not None
            assert pending.damage_application.model_instance_id == victim
        if change == "missing-direct-casualty":
            state.replace_fight_phase_state(
                replace(fight, attack_sequence=host.without_current_pending_attack_destruction())
            )
        elif change == "spent-packet":
            from warhammer40k_core.engine.deferred_mortal_wounds import (
                DeferredMortalWounds,
                DeferredMortalWoundsPayload,
            )

            assert not host.deferred_mortal_wounds
            (cause,) = (
                entry
                for entry in state.model_destruction_cause_authorities
                if entry.model_instance_id == victim
            )
            source = cause.producer_context["source_context"]
            assert isinstance(source, dict)
            (packet,) = (
                details["deferred_mortal_wounds"]
                for step in life.decision_controller.event_log.records
                if step.event_type == "attack_sequence_step"
                and isinstance(row := step.payload, dict)
                and row["sequence_id"] == host.sequence_id
                and row["step"] == "damage"
                and [row["attack_context_id"]] == source["attack_context_ids"]
                and isinstance(details := row["payload"], dict)
            )
            assert isinstance(packet, dict)
            spent = DeferredMortalWounds.from_payload(cast(DeferredMortalWoundsPayload, packet))
            state.replace_fight_phase_state(
                replace(fight, attack_sequence=host.with_pending_deferred_mortal_wounds((spent,)))
            )
        elif change == ATTACK_COMPLETION_STATE_EVENT:
            life.decision_controller.event_log.append(change, host.to_payload())
        else:
            life.decision_controller.event_log.append(
                change,
                {
                    "sequence_id": host.sequence_id,
                    "attacker_player_id": host.attacker_player_id,
                    "attacking_unit_instance_id": host.attacking_unit_instance_id,
                },
            )
        before = deepcopy(life.to_payload())
        reason = (
            "Deferred mortal-wound active attack boundary drift."
            if deferred
            else "Fight On Death active attack boundary drift."
        )
        with pytest.raises(GameLifecycleError) as error:
            GameLifecycle.from_payload(deepcopy(before))
        _assert_offer_refused(branch, reason)
        assert life.to_payload() == before
        assert str(error.value) == reason, (change, str(error.value))
        assert session.to_persistence_payload() == clean


def _assert_offer_refused(branch: LocalGameSession, diagnostic: str) -> None:
    from copy import deepcopy

    from warhammer40k_core.engine.phase import LifecycleStatusKind

    life = branch.lifecycle
    request = life.pending_decision_request()
    assert request is not None
    assert request.decision_type == "select_destruction_reaction"
    assert len(request.options) == 2
    before = deepcopy(life.to_payload())
    for index, option in enumerate(request.options):
        rejected = branch.submit_option(
            request_id=request.request_id,
            option_id=option.option_id,
            result_id=f"stale-offer-{index}",
        )
        assert rejected.status_kind is LifecycleStatusKind.INVALID, rejected.status_kind
        assert rejected.payload == {
            "invalid_reason": "fight_on_death_retention_drift",
            "diagnostic": diagnostic,
        }
        assert life.pending_decision_request() == request
        assert life.to_payload() == before


def assert_retention_ended_in_phase(
    game: GameLifecycle, phase: BattlePhase, pending: LocalGameSession
) -> None:
    """A successful retention cannot be closed after its recorded phase boundary."""
    from copy import deepcopy

    import pytest

    from tests.support.section02_consumers import payload_object
    from warhammer40k_core.engine.phase import GameLifecycleError

    late = deepcopy(game.to_payload())
    log = late["decisions"]["event_log"]
    (completion,) = [
        event for event in log if event["event_type"] == "fight_on_death_destruction_completed"
    ]
    (boundary,) = [
        event
        for event in log
        if event["event_type"] == "battle_phase_completed"
        and payload_object(event["payload"])["completed_phase"] == phase.value
    ]
    assert log.index(completion) < log.index(boundary)
    stale = pending.fork()
    stale.lifecycle.decision_controller.event_log.append(
        boundary["event_type"], boundary["payload"]
    )
    _assert_offer_refused(stale, "Fight On Death cleanup crossed a completed phase.")
    # Keep the phase-end timing and objective-control events in their original order.
    segment = log[log.index(completion) : log.index(boundary) + 1]
    later = [(row["event_type"], row["payload"]) for row in segment]
    for row, values in zip(segment, later[1:] + later[:1], strict=True):
        row["event_type"], row["payload"] = values
    with pytest.raises(
        GameLifecycleError, match="Fight On Death cleanup crossed a completed phase"
    ):
        GameLifecycle.from_payload(late)
