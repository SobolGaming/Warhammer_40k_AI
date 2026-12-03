"""Native Charge choices and roll evidence for the v995 Battle-lust enhancement."""

import json
from dataclasses import replace
from typing import cast

import pytest
from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.factions.world_eaters.gameplay_helpers import events, reach, submit_gameplay_request
from tests.phase15c_fight_order_helpers import fight_lifecycle, mission_setup
from tests.psychic_modifier_helpers import pending_request
from tests.support.catalog_package_fixtures import advance_charge_package, model_reroll_package
from tools.generate_berzerkers_development_catalog import ROSTER_PATH

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
)
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    CONDITIONAL_LEADING_ROLL_REROLL_DESCRIPTOR_ID,
)
from warhammer40k_core.engine.charge_declaration import ChargeRollResult, ChargeRollResultPayload
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phases.shooting_model import COMPLETE_SHOOTING_PHASE_OPTION_ID
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.source_backed_rerolls import (
    source_backed_reroll_permission_effect_payload,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_berzerker_warband_enhancements_v995 as source,
)

LEADER = "slaughterbound"
LEADER_DATASHEET = "000004103"
LEADER_PROFILE = f"{LEADER_DATASHEET}:slaughterbound"
BODYGUARD = "exalted-eightbound-1"
ATTACHED = f"attached-unit:army-alpha:{BODYGUARD}"
ENEMY = "forgefiend-2"


def test_native_catalog_battle_lust_cost_and_bearer_eligibility(
    development_session: LocalGameSession,
) -> None:
    catalog = development_session.lifecycle.config.army_catalog
    rules = source.battle_lust_definition()
    assert (rules.name, rules.points) == ("Battle-lust", 20)
    assert rules.target_required_faction_keywords == (source.WORLD_EATERS_FACTION_KEYWORD,)
    assert rules in catalog.enhancements
    (detachment,) = (
        row for row in catalog.detachments if rules.enhancement_id in row.enhancement_ids
    )
    assert detachment.detachment_id == source.BERZERKER_WARBAND_ID
    roster = load_player_army_list(ROSTER_PATH)
    assert roster.declared_total_points == 1985
    assert rules.enhancement_id not in roster.detachment_selection.enhancement_ids


@pytest.mark.parametrize(
    ("blessing_active", "accept", "competing_permission"),
    [
        (True, True, "explicit-selection"),
        (True, False, "explicit-selection"),
        (True, True, "same-component-catalog"),
        (True, False, "same-component-catalog"),
        (True, True, "conditional-leaders"),
        (False, True, None),
    ],
    ids=(
        "explicit-selection-reroll",
        "explicit-selection-decline",
        "same-component-catalog-reroll",
        "same-component-catalog-decline",
        "conditional-leaders-reroll",
        "inactive-reroll",
    ),
)
def test_battle_lust_attached_charge_whole_roll_choice_and_replay(
    development_session: LocalGameSession,
    blessing_active: bool,
    accept: bool,
    competing_permission: str | None,
) -> None:
    session = _charge_session(
        development_session,
        leader_abilities=_catalog_reroll_abilities()
        if competing_permission == "same-component-catalog"
        else (),
    )
    if competing_permission == "explicit-selection":
        _grant_persisting_charge_reroll(session, selections=((0, 1),))
    if competing_permission == "conditional-leaders":
        _grant_conditional_leader_charge_rerolls(session)
    _reach_charge(session, blessing_active=blessing_active)
    initial = session.lifecycle.to_payload()
    state = session.lifecycle.state
    assert state is not None
    cp = state.command_point_total("player-a")
    assert cp > 0
    _select_charger(session, ATTACHED)
    native = pending_request(session)
    assert native.decision_type == "select_dice_reroll"
    assert tuple(option.option_id for option in native.options) == ("decline", "reroll:0,1")
    assert isinstance(native.payload, dict)
    permission = native.payload["permission"]
    assert isinstance(permission, dict)
    assert str(permission["source_id"]).startswith(source.BATTLE_LUST_SOURCE_ID)
    assert len(events(session, "charge_roll_started")) == 1
    assert not events(session, "charge_roll_resolved")

    saved = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for branch in (session, restored):
        branch.submit_option(
            request_id=native.request_id,
            result_id="battle-lust:native",
            option_id="reroll:0,1" if accept else "decline",
        )
        if not accept:
            _decline_command_reroll(branch)
        result = _resolved_roll(branch)
        roll = result.roll_state
        if accept:
            (reroll,) = roll.rerolls
            assert reroll.selected_indices == (0, 1)
            assert reroll.replacement_result.spec.expression.quantity == 2
        else:
            assert not roll.rerolls
        assert len(events(branch, "charge_roll_started")) == 1
        assert len(events(branch, "dice_reroll_resolved")) == int(accept)
        modifier_delta = 2 if blessing_active else 0
        assert result.value == min(12, roll.current_total + modifier_delta)
        assert result.movement_budget.maximum_distance_inches == result.value
        modifiers = result.request.roll_modifiers
        assert sum(modifier.operand for modifier in modifiers) == modifier_delta
        assert sum(
            modifier.source_id == source.BATTLE_LUST_SOURCE_ID for modifier in modifiers
        ) == int(blessing_active)
        branch_state = branch.lifecycle.state
        assert branch_state is not None
        assert branch_state.command_point_total("player-a") == cp
        assert not branch_state.stratagem_use_records
    assert session.lifecycle.to_payload() == restored.lifecycle.to_payload()
    artifact = ReplayArtifact.capture(
        artifact_id="battle-lust:charge",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    replay = ReplayRunner(artifact).run()
    assert replay.reproduced_exactly, replay


def test_native_charge_preserves_standalone_one_die_reroll(
    development_session: LocalGameSession,
) -> None:
    session = _charge_session(development_session, equipped=False)
    _grant_persisting_charge_reroll(session, selections=((1,),))
    _reach_charge(session, blessing_active=False)
    _select_charger(session, ATTACHED)
    request = pending_request(session)
    assert request.decision_type == "select_dice_reroll"
    assert tuple(option.option_id for option in request.options) == ("decline", "reroll:1")
    session.submit_option(
        request_id=request.request_id, result_id="battle-lust:standalone", option_id="reroll:1"
    )
    roll = _resolved_roll(session).roll_state
    (reroll,) = roll.rerolls
    assert reroll.selected_indices == (1,)
    assert reroll.replacement_result.spec.expression.quantity == 1
    assert roll.current_values[0] == roll.original_result.values[0]
    state = session.lifecycle.state
    assert state is not None
    assert not state.stratagem_use_records


def test_native_charge_rejects_conflicting_persisting_grants(
    development_session: LocalGameSession,
) -> None:
    session = _charge_session(development_session)
    _grant_persisting_charge_reroll(
        session, selections=None, source_id="fixture:whole-charge-reroll"
    )
    _grant_persisting_charge_reroll(session, selections=((1,),))
    _reach_charge(session, blessing_active=False)
    with pytest.raises(
        GameLifecycleError, match="Charge reroll permissions must offer the same dice choices"
    ):
        _select_charger(session, ATTACHED)
    assert not events(session, "charge_roll_started")


@pytest.mark.parametrize("scope", ["unassigned", "dead-bearer", "solo"])
def test_battle_lust_requires_a_living_assigned_bearer_in_the_charging_unit(
    development_session: LocalGameSession, scope: str
) -> None:
    session = _charge_session(
        development_session, equipped=scope != "unassigned", attached=scope != "solo"
    )
    state = session.lifecycle.state
    assert state is not None
    charger = ATTACHED
    if scope == "dead-bearer":
        leader = state.army_definitions[0].unit_by_id(f"army-alpha:{LEADER}")
        (model_id,) = leader.own_model_ids()
        destroy_rule_model_for_fixture(
            state=state,
            decisions=session.lifecycle.decision_controller,
            model_id=model_id,
            destroying_player_id="player-b",
            source_unit_id=None,
            source_model_id=None,
        )
        charger = rules_unit_view_by_id(
            state=state, unit_instance_id=f"army-alpha:{BODYGUARD}"
        ).unit_instance_id
    elif scope == "solo":
        charger = f"army-alpha:{LEADER}"
    _reach_charge(session, blessing_active=True)
    _select_charger(session, charger)
    if scope == "solo":
        request = pending_request(session)
        assert request.decision_type == "select_dice_reroll"
        session.submit_option(
            request_id=request.request_id, result_id="battle-lust:solo", option_id="decline"
        )
    _decline_command_reroll(session)
    result = _resolved_roll(session)
    assert not result.roll_state.rerolls
    modifier_delta = 2 if scope == "solo" else 1
    assert result.value == min(12, result.roll_state.current_total + modifier_delta)
    assert sum(modifier.operand for modifier in result.request.roll_modifiers) == modifier_delta


def _charge_session(
    development_session: LocalGameSession,
    *,
    equipped: bool = True,
    attached: bool = True,
    leader_abilities: tuple[DatasheetAbilityDescriptor, ...] = (),
) -> LocalGameSession:
    config = development_session.lifecycle.config
    if leader_abilities:
        catalog = config.army_catalog
        config = replace(
            config,
            army_catalog=replace(
                catalog,
                datasheets=tuple(
                    replace(sheet, abilities=(*sheet.abilities, *leader_abilities))
                    if sheet.datasheet_id == LEADER_DATASHEET
                    else sheet
                    for sheet in catalog.datasheets
                ),
            ),
        )
    original = load_player_army_list(ROSTER_PATH)
    battle_lust = source.battle_lust_definition()
    (price,) = (
        row
        for detachment in mfm_2026_10.faction_record(original.faction_id).detachments
        if detachment.detachment_id == source.BERZERKER_WARBAND_ID
        for row in detachment.enhancements
        if row.enhancement_id == "battle-lust"
    )
    assert battle_lust.points == price.points
    alpha_ids = (LEADER, BODYGUARD)
    beta_ids = ("angron", ENEMY)
    requests: list[ArmyMusterRequest] = []
    for player, army, selected_ids, warlord in (
        (
            "player-a",
            "army-alpha",
            alpha_ids,
            WarlordSelection(LEADER_PROFILE, 1, LEADER, "fixture"),
        ),
        ("player-b", "army-beta", beta_ids, original.warlord_selection),
    ):
        enhance = equipped and player == "player-a"
        units = tuple(
            replace(unit, declared_points=unit.declared_points + price.points)
            if enhance and unit.selection.unit_selection_id == LEADER
            else unit
            for unit in original.units
            if unit.selection.unit_selection_id in selected_ids
        )
        roster = replace(
            original,
            units=units,
            declared_total_points=sum(unit.declared_points for unit in units),
            detachment_selection=replace(
                original.detachment_selection,
                detachment_ids=(source.BERZERKER_WARBAND_ID,),
                enhancement_ids=(battle_lust.enhancement_id,) if enhance else (),
            ),
            warlord_selection=warlord,
            enhancement_assignments=(
                EnhancementAssignment(
                    enhancement_id=battle_lust.enhancement_id,
                    target_unit_selection_id=LEADER,
                    model_profile_id=LEADER_PROFILE,
                    model_index=1,
                    source_id=price.source_id,
                ),
            )
            if enhance
            else (),
            attachment_declarations=tuple(
                declaration
                for declaration in original.attachment_declarations
                if attached and declaration.bodyguard_unit_selection_id in selected_ids
            ),
            dedicated_transport_manifests=(),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=config.army_catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=army,
                player_id=player,
            )
        )
    config = replace(
        config,
        game_id="battle-lust-native",
        private_rng_seed="b4" * 32,
        mission_setup=mission_setup(),
        army_muster_requests=tuple(requests),
    )
    lifecycle, _ = fight_lifecycle(
        alpha_unit_ids=alpha_ids,
        enemy_unit_ids=beta_ids,
        origins={
            LEADER: Pose.at(12, 11.5),
            BODYGUARD: Pose.at(10, 10),
            ENEMY: Pose.at(19, 10),
            "angron": Pose.at(40, 30),
        },
        battle_phase=BattlePhase.COMMAND,
        config=config,
        game_id=config.game_id,
        record_deployment=True,
    )
    return LocalGameSession(lifecycle)


def _reach_charge(session: LocalGameSession, *, blessing_active: bool) -> None:
    blessing = reach(session, "select_faction_rule_battle_round_option")
    chosen = next(
        option.option_id
        for option in blessing.options
        if (
            option.option_id == "world_eaters:blessings:unbridled_bloodlust"
            if blessing_active
            else "unbridled_bloodlust" not in option.option_id
        )
    )
    session.submit_option(
        request_id=blessing.request_id, result_id="battle-lust:blessing", option_id=chosen
    )
    for _ in range(40):
        request = pending_request(session)
        if request.decision_type == "select_charging_unit":
            return
        if request.decision_type == "select_shooting_unit":
            session.submit_option(
                request_id=request.request_id,
                result_id="battle-lust:skip-shooting",
                option_id=COMPLETE_SHOOTING_PHASE_OPTION_ID,
            )
        else:
            submit_gameplay_request(session, request)
    raise AssertionError("Charge selection was not reached.")


def _select_charger(session: LocalGameSession, unit_id: str) -> None:
    selection = pending_request(session)
    assert selection.decision_type == "select_charging_unit"
    session.submit_option(
        request_id=selection.request_id, result_id="battle-lust:charger", option_id=unit_id
    )


def _decline_command_reroll(session: LocalGameSession) -> None:
    command = pending_request(session)
    assert command.decision_type == "use_stratagem"
    assert any("command-reroll" in option.option_id for option in command.options)
    session.submit_option(
        request_id=command.request_id,
        result_id="battle-lust:skip-command-reroll",
        option_id="decline_stratagem_window",
    )


def _resolved_roll(session: LocalGameSession) -> ChargeRollResult:
    (event,) = events(session, "charge_roll_resolved")
    return ChargeRollResult.from_payload(cast(ChargeRollResultPayload, event["roll_result"]))


def _catalog_reroll_abilities() -> tuple[DatasheetAbilityDescriptor, ...]:
    fixture_datasheet = "test-advance-charge-unit"
    abilities: list[DatasheetAbilityDescriptor] = []
    for package, name, fixture_id in (
        (advance_charge_package(), "Lead the Hunt", "battle-lust:lead-the-hunt"),
        (model_reroll_package(), "Swift Instincts", "battle-lust:swift-instincts"),
    ):
        (ability,) = (
            descriptor
            for descriptor in package.army_catalog.datasheet_by_id(fixture_datasheet).abilities
            if descriptor.name == name
        )
        abilities.append(replace(ability, ability_id=fixture_id))
    return tuple(abilities)


def _grant_persisting_charge_reroll(
    session: LocalGameSession,
    *,
    selections: tuple[tuple[int, ...], ...] | None,
    source_id: str = "fixture:component-charge-reroll",
) -> None:
    state = session.lifecycle.state
    assert state is not None
    state.record_persisting_effect(
        PersistingEffect(
            effect_id=source_id,
            source_rule_id=source_id,
            owner_player_id="player-a",
            target_unit_instance_ids=(ATTACHED,),
            started_battle_round=state.battle_round,
            started_phase=BattlePhase.COMMAND,
            expiration=EffectExpiration.end_battle_round(battle_round=state.battle_round),
            effect_payload=source_backed_reroll_permission_effect_payload(
                target_unit_instance_ids=(ATTACHED,),
                source_payload={},
                permission=RerollPermission(
                    source_id=source_id,
                    timing_window="after_charge_roll",
                    owning_player_id="player-a",
                    eligible_roll_type="charge_roll",
                    component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL
                    if selections is None
                    else RerollComponentSelectionPolicy.COMPONENT_SELECTION,
                    allowed_component_selections=selections,
                ),
            ),
        )
    )


def _grant_conditional_leader_charge_rerolls(session: LocalGameSession) -> None:
    state = session.lifecycle.state
    assert state is not None
    leader_id = f"army-alpha:{LEADER}"
    for source_id in ("fixture:leading-charge:first", "fixture:leading-charge:second"):
        state.record_persisting_effect(
            PersistingEffect(
                effect_id=source_id,
                source_rule_id=source_id,
                owner_player_id="player-a",
                target_unit_instance_ids=(leader_id,),
                started_battle_round=state.battle_round,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload={
                    "descriptor_id": CONDITIONAL_LEADING_ROLL_REROLL_DESCRIPTOR_ID,
                    "context": {"source_unit_instance_id": leader_id},
                    "effect": {"parameters": [{"key": "roll_type", "value": "charge_roll"}]},
                },
            )
        )
