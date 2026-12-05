"""Source-scoped Vessels Enhancement tests using legal development rosters."""

from __future__ import annotations

import json

import pytest
from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
from tests.factions.world_eaters.unit.vessels_enhancements_scenarios import (
    CONTROL,
    FOOT,
    FORMATION,
    SLAUGHTERBOUND,
    WINGS,
    build_prince_rows,
    build_v995_roster,
    build_vessels_package,
    exercise_archslaughterer_activates_only_for_attached_unit_and_spends_army_use,
    exercise_gateways_is_legal_on_source_princes_and_grants_native_mobile_and_charge,
    exercise_gateways_rejects_a_non_prince_and_archslaughterer_cannot_use_full_export,
    pick_vessels_option,
    reach_archslaughterer,
    scoped_vessels_roster,
    skip_vessels_request,
    vessels_session,
    vessels_state,
)
from tests.order83_revival_helpers import revival_proposal
from tests.psychic_modifier_helpers import pending_request
from tools.generate_berzerkers_development_catalog import (
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.weapon_profiles import RangeProfileKind
from warhammer40k_core.engine.battlefield_state import (
    ModelPlacement,
)
from warhammer40k_core.engine.catalog_any_phase_once_per_battle import (
    SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE,
)
from warhammer40k_core.engine.destruction_provenance import DestructionProvenance
from warhammer40k_core.engine.destruction_reaction_conditions import (
    optional_destruction_reaction_trigger_conditions_for_target,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
    rage_eternal,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListUnit,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_vessels_enhancements_2026_09 as pack,
)


@pytest.fixture(scope="module")
def v995_roster() -> PlayerArmyList:
    return build_v995_roster()


@pytest.fixture(scope="module")
def prince_rows(v995_roster: PlayerArmyList) -> tuple[PlayerArmyListUnit, ...]:
    return build_prince_rows(v995_roster)


@pytest.fixture(scope="module")
def vessels_package(
    v995_roster: PlayerArmyList, prince_rows: tuple[PlayerArmyListUnit, ...]
) -> CanonicalCatalogPackage:
    return build_vessels_package(v995_roster, prince_rows)


def test_archslaughterer_activates_only_for_attached_unit_and_spends_army_use(
    v995_roster: PlayerArmyList,
) -> None:
    exercise_archslaughterer_activates_only_for_attached_unit_and_spends_army_use(v995_roster)


def test_archslaughterer_total_carnage_survives_bearer_death_and_round_refresh(
    v995_roster: PlayerArmyList,
) -> None:
    units = tuple(
        row
        for row in v995_roster.units
        if row.selection.unit_selection_id
        in {SLAUGHTERBOUND, "exalted-eightbound-1", "eightbound-1"}
    )
    bearer = next(row for row in units if row.selection.unit_selection_id == SLAUGHTERBOUND)
    roster = scoped_vessels_roster(
        v995_roster,
        units,
        warlord=bearer,
        enhancement=(pack.ARCHSLAUGHTERER_ID, bearer),
        attach=True,
    )
    control = scoped_vessels_roster(v995_roster, units, warlord=bearer, attach=True)
    package = build_catalog_package(roster, retained_source_rows(roster))
    session = vessels_session(package, (control, roster))
    activation = reach_archslaughterer(session, owner="player-b")
    assert vessels_state(session).battle_round == 1
    pick_vessels_option(
        session,
        activation,
        next(row.option_id for row in activation.options if row.option_id.endswith(":use")),
    )

    target_id = FORMATION.replace("-a:", "-b:")
    state = vessels_state(session)
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    (leader,) = (
        model
        for component in target.components
        if component.role == "leader"
        for model in component.unit.own_models
    )
    _remove_player_b_model(session, model_id=leader.model_instance_id)

    for player in ("player-a", "player-b"):
        for _ in range(150):
            request = pending_request(session)
            state = vessels_state(session)
            if (
                state.battle_round == 2
                and state.active_player_id == player
                and state.current_battle_phase is BattlePhase.MOVEMENT
            ):
                break
            skip_vessels_request(session, request)
        else:
            raise AssertionError(f"Round two Movement not reached for {player}")
        target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
        assert all(
            model.model_instance_id != leader.model_instance_id for model in target.alive_models()
        )
        model = target.alive_models()[0]
        profile = next(
            profile
            for item in package.army_catalog.wargear
            if item.wargear_id in model.wargear_ids
            for profile in item.weapon_profiles
            if profile.range_profile.kind is RangeProfileKind.MELEE
        )
        (reaction,) = (
            reaction
            for reaction in state.destruction_reaction_sources_for_model(
                model_instance_id=model.model_instance_id
            )
            if reaction.source_id.startswith(army_rule.TOTAL_CARNAGE_HOOK_ID)
        )
        assert isinstance(reaction.payload, dict)
        assert reaction.payload["battle_round"] == 2
        assert (
            army_rule.BlessingOfKhorne.TOTAL_CARNAGE
            not in army_rule.active_blessings_for_player(state, player_id="player-b")
        )
        assert optional_destruction_reaction_trigger_conditions_for_target(
            state=state,
            target_unit_instance_id=target_id,
            destruction_provenance=DestructionProvenance.for_attack(
                weapon_profile=profile, attack_context_id="vessels-tests:next-round-melee"
            ),
            descriptor=reaction.payload,
        ) is (player == "player-a")


def _remove_player_b_model(session: LocalGameSession, *, model_id: str) -> ModelPlacement:
    # Keep the already-issued movement request valid by choosing the unaffected unit.
    control_id = CONTROL.replace("-a:", "-b:")
    for _ in range(25):
        selection = pending_request(session)
        if selection.decision_type == "select_movement_unit":
            (control_option,) = (
                option
                for option in selection.options
                if isinstance(option.payload, dict)
                and option.payload.get("unit_instance_id") == control_id
            )
            break
        skip_vessels_request(session, selection)
    else:
        raise AssertionError("Player B movement selection not reached")

    state = vessels_state(session)
    assert state.battlefield_state is not None
    placement = state.battlefield_state.model_placement_by_id(model_id)
    casualty = destroy_rule_model_for_fixture(
        state=state,
        decisions=session.lifecycle.decision_controller,
        model_id=model_id,
        destroying_player_id="player-a",
        source_unit_id=None,
        source_model_id=None,
    )
    assert casualty.event_type == "model_destroyed"
    pick_vessels_option(session, selection, control_option.option_id)
    return placement


def test_archslaughterer_grants_total_carnage_to_a_bodyguard_returned_by_rage_eternal(
    v995_roster: PlayerArmyList,
) -> None:
    units = tuple(
        row
        for row in v995_roster.units
        if row.selection.unit_selection_id
        in {SLAUGHTERBOUND, "exalted-eightbound-1", "eightbound-1"}
    )
    bearer = next(row for row in units if row.selection.unit_selection_id == SLAUGHTERBOUND)
    roster = scoped_vessels_roster(
        v995_roster,
        units,
        warlord=bearer,
        enhancement=(pack.ARCHSLAUGHTERER_ID, bearer),
        attach=True,
    )
    control = scoped_vessels_roster(v995_roster, units, warlord=bearer, attach=True)
    package = build_catalog_package(roster, retained_source_rows(roster))
    session = vessels_session(package, (control, roster))
    activation = reach_archslaughterer(session, owner="player-b")
    assert vessels_state(session).battle_round == 1
    pick_vessels_option(
        session,
        activation,
        next(
            option.option_id
            for option in activation.options
            if option.option_id.endswith(":decline")
        ),
    )

    target_id = FORMATION.replace("-a:", "-b:")
    target = rules_unit_view_by_id(state=vessels_state(session), unit_instance_id=target_id)
    bodyguard = next(
        model
        for component in target.components
        if component.role == "bodyguard"
        for model in component.unit.own_models
    )
    removed = _remove_player_b_model(session, model_id=bodyguard.model_instance_id)

    for _ in range(160):
        request = pending_request(session)
        assert request.decision_type != SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE
        if (
            isinstance(request.payload, dict)
            and request.payload.get("hook_id") == rage_eternal.HOOK_ID
        ):
            break
        skip_vessels_request(session, request)
    else:
        raise AssertionError("Rage Eternal was not offered before Archslaughterer")
    assert request.actor_id == "player-b"
    assert vessels_state(session).battle_round == 2
    assert vessels_state(session).current_battle_phase is BattlePhase.COMMAND
    pick_vessels_option(session, request, "use")
    placement = pending_request(session)
    assert placement.decision_type == "submit_healing_revival_placement"
    result = session.submit_parameterized_payload(
        request_id=placement.request_id,
        result_id=f"{placement.request_id}:returned-bodyguard",
        payload=revival_proposal(placement, removed, removed.pose),
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, json.dumps(result.to_payload())
    assert bodyguard.model_instance_id in {
        model.model_instance_id
        for model in rules_unit_view_by_id(
            state=vessels_state(session), unit_instance_id=target_id
        ).alive_models()
    }
    activation = reach_archslaughterer(session, owner="player-b")
    pick_vessels_option(
        session,
        activation,
        next(
            option.option_id for option in activation.options if option.option_id.endswith(":use")
        ),
    )

    _assert_returned_bodyguard_total_carnage(
        session,
        package.army_catalog,
        target_id=target_id,
        returned_id=bodyguard.model_instance_id,
        expected=True,
    )
    for player, expected in (("player-a", True), ("player-b", False)):
        for _ in range(150):
            pending = pending_request(session)
            state = vessels_state(session)
            assert pending.decision_type != SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE
            if (
                state.battle_round == 3
                and state.active_player_id == player
                and state.current_battle_phase is BattlePhase.MOVEMENT
            ):
                break
            skip_vessels_request(session, pending)
        else:
            raise AssertionError(f"Round three Movement not reached for {player}")
        _assert_returned_bodyguard_total_carnage(
            session,
            package.army_catalog,
            target_id=target_id,
            returned_id=bodyguard.model_instance_id,
            expected=expected,
        )


def _assert_returned_bodyguard_total_carnage(
    session: LocalGameSession,
    catalog: ArmyCatalog,
    *,
    target_id: str,
    returned_id: str,
    expected: bool,
) -> None:
    state = vessels_state(session)
    ordinary = army_rule.active_blessings_for_player(state, player_id="player-b")
    assert army_rule.BlessingOfKhorne.TOTAL_CARNAGE not in ordinary
    assert army_rule.active_blessings_for_unit(state, unit_instance_id=target_id) == (
        tuple(army_rule.BlessingOfKhorne) if expected else ordinary
    )
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    returned = target.model_by_id(returned_id)
    assert returned.is_alive
    teammate = next(
        model for model in target.alive_models() if model.model_instance_id != returned_id
    )
    for model in (returned, teammate):
        profile = next(
            profile
            for item in catalog.wargear
            if item.wargear_id in model.wargear_ids
            for profile in item.weapon_profiles
            if profile.range_profile.kind is RangeProfileKind.MELEE
        )
        (source,) = (
            item
            for item in state.destruction_reaction_sources_for_model(
                model_instance_id=model.model_instance_id
            )
            if item.source_id.startswith(army_rule.TOTAL_CARNAGE_HOOK_ID)
        )
        assert isinstance(source.payload, dict)
        assert source.payload["battle_round"] == state.battle_round
        assert source.payload["trigger_roll_threshold"] == 4
        assert (
            optional_destruction_reaction_trigger_conditions_for_target(
                state=state,
                target_unit_instance_id=target_id,
                destruction_provenance=DestructionProvenance.for_attack(
                    weapon_profile=profile,
                    attack_context_id="vessels-tests:revived-bodyguard-melee",
                ),
                descriptor=source.payload,
            )
            is expected
        )


@pytest.mark.parametrize("bearer_id", [FOOT, WINGS])
def test_gateways_is_legal_on_source_princes_and_grants_native_mobile_and_charge(
    v995_roster: PlayerArmyList,
    prince_rows: tuple[PlayerArmyListUnit, ...],
    vessels_package: CanonicalCatalogPackage,
    bearer_id: str,
) -> None:
    exercise_gateways_is_legal_on_source_princes_and_grants_native_mobile_and_charge(
        v995_roster, prince_rows, vessels_package, bearer_id
    )


def test_gateways_rejects_a_non_prince_and_archslaughterer_cannot_use_full_export(
    v995_roster: PlayerArmyList, vessels_package: CanonicalCatalogPackage
) -> None:
    exercise_gateways_rejects_a_non_prince_and_archslaughterer_cannot_use_full_export(
        v995_roster, vessels_package
    )
