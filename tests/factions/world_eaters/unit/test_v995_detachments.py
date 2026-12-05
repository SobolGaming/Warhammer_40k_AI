"""Source inventory and native decision coverage for the v995 detachments."""

from collections.abc import Callable
from functools import partial

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    declare_mirror_melee,
    staged_mirror_fight,
)
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.factions.world_eaters.unit import (
    apoplectic_frenzy_scenarios as frenzy,
)
from tests.factions.world_eaters.unit import (
    battle_lust_scenarios as battle_lust,
)
from tests.factions.world_eaters.unit import (
    berzerker_glaive_scenarios as glaive,
)
from tests.factions.world_eaters.unit import (
    berzerkers_v995_roster_source_scenarios as roster_fight,
)
from tests.factions.world_eaters.unit import (
    berzerkers_wrath_scenarios as berzerkers_wrath,
)
from tests.factions.world_eaters.unit import (
    blood_offering_scenarios as blood_offering,
)
from tests.factions.world_eaters.unit import (
    favoured_of_khorne_scenarios as favoured,
)
from tests.factions.world_eaters.unit import (
    frenzied_resilience_scenarios as resilience,
)
from tests.factions.world_eaters.unit import (
    helm_of_brazen_ire_scenarios as helm,
)
from tests.factions.world_eaters.unit import (
    relentless_rage_scenarios as rage,
)
from tests.factions.world_eaters.unit import (
    scorn_the_witch_scenarios as scorn,
)
from tests.factions.world_eaters.unit import (
    skulls_for_the_skull_throne_scenarios as skulls,
)
from tests.factions.world_eaters.unit import (
    vessels_enhancements_scenarios as vessels,
)
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.support.section02_fixtures import Section02Definitions
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.weapon_profiles import AbilityKind
from warhammer40k_core.engine.attack_completion_authority import (
    ATTACK_COMPLETION_STATE_EVENT,
    completed_attack_sequence,
)
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    DECLINE_FIGHT_UNIT_GRANT_OPTION_ID,
    SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import PlayerArmyList, load_player_army_list
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
from warhammer40k_core.engine.weapon_abilities import weapon_ability_int_value
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

PLAYER = "player-a"
FORMATION = "attached-unit:berzerkers-a:exalted-eightbound-1"
LEADER = "berzerkers-a:slaughterbound"
BODYGUARD = "berzerkers-a:exalted-eightbound-1"
TARGET = "berzerkers-b:exalted-eightbound-2"
ASPIRE = f"use-stratagem:{source.ASPIRE_TO_INFAMY_STRATAGEM_ID}:target:"
POSITIONS = {
    LEADER: ((65.0, 30.0),),
    BODYGUARD: ((64.0, 31.75), (62.2, 31.75), (62.2, 29.95)),
    "berzerkers-b:slaughterbound": ((97.0, 54.5),),
    "berzerkers-b:exalted-eightbound-1": ((99.0, 54.5), (100.8, 54.5), (100.8, 56.3)),
    TARGET: ((62.2, 28.0), (62.2, 26.2), (64.0, 28.0)),
}


@pytest.mark.parametrize(
    ("detachment_id", "detachment_points", "enhancements", "stratagems"),
    [
        pytest.param(
            "berzerker-warband",
            2,
            {
                "Battle-lust": 20,
                "Berzerker Glaive": 35,
                "Favoured of Khorne": 20,
                "Helm of Brazen Ire": 30,
            },
            {
                "Apoplectic Frenzy": 1,
                "Berzerker's Wrath": 1,
                "Blood Offering": 1,
                "Frenzied Resilience": 2,
                "Hack and Slash": 1,
                "Skulls for the Skull Throne!": 1,
            },
            id="berzerker-warband",
        ),
        pytest.param(
            "vessels-of-wrath",
            1,
            {"Archslaughterer": 30, "Gateways to Glory": 10},
            {"Aspire to Infamy": 1, "Punish the Craven": 1, "Scorn the Witch": 1},
            id="vessels-of-wrath",
        ),
    ],
)
def test_v995_detachment_inventory_is_available_to_the_native_roster(
    development_session: LocalGameSession,
    detachment_id: str,
    detachment_points: int,
    enhancements: dict[str, int],
    stratagems: dict[str, int],
) -> None:
    lifecycle = development_session.lifecycle
    state = lifecycle.state
    assert state is not None
    config = lifecycle.config
    (detachment,) = (
        row for row in config.army_catalog.detachments if row.detachment_id == detachment_id
    )
    assert detachment.detachment_point_cost == detachment_points
    assert {
        row.name: row.points
        for row in config.army_catalog.enhancements
        if row.enhancement_id in detachment.enhancement_ids
    } == enhancements

    runtime = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    for player in state.player_ids:
        records = tuple(
            row
            for row in runtime.stratagem_indexes_by_player_id[player].all_records()
            if row.detachment_id == detachment_id
        )
        assert len(records) == len(stratagems)
        assert {
            row.definition.name: row.definition.command_point_cost for row in records
        } == stratagems
        assert {row.definition.stratagem_id for row in records} == set(detachment.stratagem_ids)


@pytest.mark.parametrize("accept", [False, True], ids=["decline", "accept"])
def test_aspire_to_infamy_modifies_only_character_melee_and_replays(
    development_session: LocalGameSession, accept: bool
) -> None:
    session = staged_mirror_fight(
        development_session,
        fixture_id="aspire-to-infamy",
        positions=POSITIONS,
        command_points={"player-a": 1},
    )
    choice_made = False
    for _ in range(48):
        request = pending_request(session)
        options = tuple(
            option.option_id for option in request.options if option.option_id.startswith(ASPIRE)
        )
        if request.actor_id == PLAYER and options:
            assert not choice_made
            assert options == (f"{ASPIRE}{FORMATION}",)
            state = session.lifecycle.state
            assert state is not None
            assert state.command_point_total(PLAYER) == 1
            count = session.decision_record_count()
            with pytest.raises(DecisionError, match="not in the finite action space"):
                session.submit_option(
                    request_id=request.request_id,
                    result_id=f"{request.request_id}:invalid-target",
                    option_id=f"{ASPIRE}{TARGET}",
                )
            assert session.lifecycle.pending_decision_request() == request
            assert session.decision_record_count() == count
            assert state.command_point_total(PLAYER) == 1

            checkpoint = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(checkpoint)
            assert session.to_persistence_payload() == checkpoint
            viewer = session.view(viewer_player_id=PLAYER)["pending_decision"]
            assert viewer is not None
            assert viewer["decision_type"] == request.decision_type
            status = session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:aspire",
                option_id=options[0] if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
            choice_made = True
        elif any(
            option.option_id == DECLINE_STRATAGEM_WINDOW_OPTION_ID for option in request.options
        ):
            status = session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:decline",
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
        elif request.decision_type == "submit_melee_declaration":
            melee = MeleeDeclarationProposalRequest.from_decision_request(request)
            assert melee.unit_instance_id == FORMATION
            declare_mirror_melee(
                session,
                request,
                melee,
                lambda _model, _targets: TARGET,
                result_id=f"{request.request_id}:aspire-melee",
            )
        else:
            submit_fixture_request(session, request)

        completion = next(
            (
                event.payload
                for event in session.lifecycle.decision_controller.event_log.records
                if event.event_type == ATTACK_COMPLETION_STATE_EVENT
                and isinstance(event.payload, dict)
                and event.payload["attacking_unit_instance_id"] == FORMATION
            ),
            None,
        )
        if completion is not None:
            break
    else:
        pytest.fail("The attached Slaughterbound must complete its native Fight attack.")

    assert choice_made
    events = session.lifecycle.decision_controller.event_log.records
    spends = [
        event.payload["applied_amount"]
        for event in events
        if event.event_type == "command_points_spent"
        and isinstance(event.payload, dict)
        and event.payload["player_id"] == PLAYER
    ]
    assert spends == ([1] if accept else [])
    sequence_id = completion["sequence_id"]
    assert isinstance(sequence_id, str)
    pools = completed_attack_sequence(event_records=events, sequence_id=sequence_id).attack_pools
    original = {
        profile.profile_id: profile
        for gear in session.lifecycle.config.army_catalog.wargear
        for profile in gear.weapon_profiles
    }
    effects: set[bool] = set()
    for pool in pools:
        is_character = pool.attacker_model_instance_id.startswith(f"{LEADER}:")
        effects.add(is_character)
        profile = pool.weapon_profile
        base = original[profile.profile_id]
        assert base.attack_profile.fixed_attacks is not None
        assert profile.attack_profile.fixed_attacks == (
            base.attack_profile.fixed_attacks + int(accept and is_character) + 1
        )
        assert profile.strength.final == base.strength.final + 2 * int(accept and is_character)
    assert effects == {False, True}

    artifact = session.replay_artifact(artifact_id="v995-aspire-to-infamy")
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly


@pytest.fixture(scope="module")
def glaive_opening() -> LocalGameSession:
    roster = glaive.build_roster()
    return glaive.build_opening(glaive.build_package(roster), roster)


@pytest.fixture(scope="module")
def submitted_package() -> CanonicalCatalogPackage:
    roster = load_player_army_list(ROSTER_PATH)
    return build_catalog_package(roster, retained_source_rows(roster))


@pytest.fixture(scope="module")
def favoured_package() -> CanonicalCatalogPackage:
    return favoured.build_development_catalog()


@pytest.fixture(scope="module")
def frenzy_roster() -> tuple[PlayerArmyList, Section02Definitions]:
    return frenzy.build_v995()


@pytest.fixture(scope="module")
def shooting(development_session: LocalGameSession) -> LocalGameSession:
    return berzerkers_wrath.build_shooting_session(development_session)


@pytest.fixture(scope="module")
def blood_offering_package() -> CanonicalCatalogPackage:
    return blood_offering.build_native_package()


@pytest.mark.parametrize(
    "exercise",
    [
        pytest.param(
            rage.exercise_relentless_rage_resolves_native_fight_on_the_opponents_turn,
            id="relentless-rage-melee",
        ),
        pytest.param(
            rage.exercise_native_wrath_of_khorne_excludes_invocatus_formation,
            id="wrath-of-khorne-attached-epic-hero",
        ),
        pytest.param(
            partial(
                rage.exercise_native_relentless_rage_uses_the_selected_detachment_rule,
                september_rule=False,
            ),
            id="relentless-rage-ineligible-detachment-provenance",
        ),
        pytest.param(
            battle_lust.exercise_native_catalog_battle_lust_cost_and_bearer_eligibility,
            id="battle-lust-bearer",
        ),
        pytest.param(
            partial(
                battle_lust.exercise_battle_lust_attached_charge_whole_roll_choice_and_replay,
                blessing_active=True,
                accept=True,
                competing_permission="explicit-selection",
            ),
            id="battle-lust-accept",
        ),
        pytest.param(
            partial(
                battle_lust.exercise_battle_lust_attached_charge_whole_roll_choice_and_replay,
                blessing_active=True,
                accept=False,
                competing_permission="explicit-selection",
            ),
            id="battle-lust-decline",
        ),
        pytest.param(
            partial(
                battle_lust.exercise_battle_lust_requires_a_living_assigned_bearer_in_the_charging_unit,
                scope="dead-bearer",
            ),
            id="battle-lust-ineligible-bearer",
        ),
        pytest.param(
            helm.exercise_stock_helm_cost_and_eligibility, id="helm-of-brazen-ire-eligibility"
        ),
        pytest.param(
            partial(
                helm.exercise_native_allocated_damage_and_replay,
                equipped=True,
                attached=False,
                expected_damage=1,
            ),
            id="helm-of-brazen-ire-bearer",
        ),
        pytest.param(
            partial(
                helm.exercise_native_allocated_damage_and_replay,
                equipped=True,
                attached=True,
                expected_damage=2,
            ),
            id="helm-of-brazen-ire-bodyguard-control",
        ),
        pytest.param(
            partial(
                helm.exercise_native_allocated_damage_and_replay,
                equipped=False,
                attached=False,
                expected_damage=2,
            ),
            id="helm-of-brazen-ire-unequipped-control",
        ),
        pytest.param(
            resilience.exercise_stock_frenzied_resilience_protects_both_fight_activations,
            id="frenzied-resilience-accept",
        ),
        pytest.param(
            partial(
                resilience.exercise_stock_frenzied_resilience_protects_both_fight_activations,
                accept=False,
            ),
            id="frenzied-resilience-decline",
        ),
        pytest.param(
            partial(
                roster_fight.exercise_punish_the_craven_native_fall_back,
                variant="paid",
                enemy_name="chaos-rhino",
                shocked=True,
                expected_mortals=3,
            ),
            id="punish-the-craven-accept",
        ),
        pytest.param(
            partial(
                roster_fight.exercise_punish_the_craven_native_fall_back,
                variant="decline",
                enemy_name="chaos-rhino",
                shocked=False,
                expected_mortals=0,
            ),
            id="punish-the-craven-decline",
        ),
        pytest.param(
            partial(
                roster_fight.exercise_punish_the_craven_native_fall_back,
                variant="no_engaged_character",
                enemy_name="chaos-rhino",
                shocked=False,
                expected_mortals=0,
            ),
            id="punish-the-craven-no-fall-back-trigger",
        ),
        pytest.param(
            partial(
                roster_fight.exercise_punish_the_craven_native_fall_back,
                variant="no_character",
                enemy_name="chaos-rhino",
                shocked=False,
                expected_mortals=0,
            ),
            id="punish-the-craven-fall-back-without-engaged-character",
        ),
        pytest.param(
            partial(
                scorn.exercise_scorn_the_witch_interrupts_native_mortal_wound_allocation,
                accept=True,
                revive=False,
            ),
            id="scorn-the-witch-accept",
        ),
        pytest.param(
            partial(
                scorn.exercise_scorn_the_witch_interrupts_native_mortal_wound_allocation,
                accept=False,
                revive=False,
            ),
            id="scorn-the-witch-decline",
        ),
    ],
)
def test_v995_detachment_session_clauses(
    development_session: LocalGameSession, exercise: Callable[[LocalGameSession], None]
) -> None:
    exercise(development_session)


@pytest.mark.parametrize(
    "exercise",
    [
        pytest.param(
            glaive.exercise_glaive_fight_modifies_only_the_bearers_eligible_weapons,
            id="berzerker-glaive-melee-and-extra-attacks",
        ),
        pytest.param(
            glaive.exercise_glaive_does_not_modify_the_bearers_plasma_pistol,
            id="berzerker-glaive-pistol-control",
        ),
    ],
)
def test_v995_berzerker_glaive(
    glaive_opening: LocalGameSession, exercise: Callable[[LocalGameSession], None]
) -> None:
    exercise(glaive_opening)


@pytest.mark.parametrize(
    ("off_board", "decline"),
    [(False, False), (False, True), (True, False)],
    ids=["select-two-dice", "decline", "off-board-control"],
)
def test_v995_favoured_of_khorne(
    favoured_package: CanonicalCatalogPackage, off_board: bool, decline: bool
) -> None:
    favoured.exercise_favoured_native_blessings_roll(favoured_package, off_board, decline=decline)


@pytest.mark.parametrize(
    "exercise",
    [
        pytest.param(
            frenzy.exercise_frenzy_offers_before_roll_and_decline_preserves_cp, id="decline"
        ),
        pytest.param(
            frenzy.exercise_frenzy_grants_attached_unit_a_legal_charge_until_turn_end, id="accept"
        ),
        pytest.param(
            frenzy.exercise_frenzy_requires_cp_and_own_movement, id="ineligible-timing-or-cp"
        ),
    ],
)
def test_v995_apoplectic_frenzy(
    frenzy_roster: tuple[PlayerArmyList, Section02Definitions],
    exercise: Callable[[tuple[PlayerArmyList, Section02Definitions]], None],
) -> None:
    exercise(frenzy_roster)


@pytest.mark.parametrize(
    "command_points", [None, 0, 1], ids=["accept-decline-replay", "no-cp", "no-surge"]
)
def test_v995_berzerkers_wrath(shooting: LocalGameSession, command_points: int | None) -> None:
    if command_points is None:
        berzerkers_wrath.exercise_berzerkers_wrath_pays_once_replaces_the_roll_and_replays(shooting)
    else:
        berzerkers_wrath.exercise_berzerkers_wrath_requires_cp_and_a_native_surge_grant(
            shooting, command_points
        )


@pytest.mark.parametrize(
    "exercise",
    [
        pytest.param(
            partial(
                blood_offering.exercise_blood_offering_native_death_accept_decline_restore_and_replay,
                hazard=False,
            ),
            id="allocated-attack",
        ),
        pytest.param(
            partial(
                blood_offering.exercise_blood_offering_native_death_accept_decline_restore_and_replay,
                hazard=True,
            ),
            id="hazardous",
        ),
        pytest.param(
            blood_offering.exercise_blood_offering_native_desperate_escape_uses_pre_removal_range,
            id="desperate-escape-fall-back",
        ),
        pytest.param(
            partial(
                blood_offering.exercise_blood_offering_does_not_offer_without_both_authorities_and_cp,
                cp=1,
                in_range=False,
                enabled=True,
            ),
            id="out-of-range-despite-previous-control",
        ),
    ],
)
def test_v995_blood_offering(
    blood_offering_package: CanonicalCatalogPackage,
    exercise: Callable[[CanonicalCatalogPackage], None],
) -> None:
    exercise(blood_offering_package)


@pytest.mark.parametrize(
    "exercise",
    [
        pytest.param(
            roster_fight.exercise_hack_and_slash_later_fight_window_changes_armour_saves_and_expires,
            id="pay-change-saves-expire",
        ),
        pytest.param(
            roster_fight.exercise_hack_and_slash_reopens_after_an_eligible_fight_pass,
            id="decline-and-reopen",
        ),
    ],
)
def test_v995_hack_and_slash(
    submitted_package: CanonicalCatalogPackage, exercise: Callable[[CanonicalCatalogPackage], None]
) -> None:
    exercise(submitted_package)


@pytest.mark.parametrize("accept", [True, False], ids=["accept", "decline"])
def test_v995_skulls_for_the_skull_throne(accept: bool) -> None:
    skulls.exercise_fight_casualty_offers_skulls_to_its_destroying_unit(accept)


def test_v995_skulls_excludes_vehicle_casualty() -> None:
    skulls.exercise_fight_destruction_of_vehicle_model_never_offers_skulls()


def test_v995_archslaughterer() -> None:
    vessels.exercise_archslaughterer_activates_only_for_attached_unit_and_spends_army_use(
        vessels.build_v995_roster()
    )


@pytest.mark.parametrize(
    "bearer_id", [vessels.FOOT, vessels.WINGS, None], ids=["foot", "wings", "ineligible-bearers"]
)
def test_v995_gateways_to_glory(bearer_id: str | None) -> None:
    roster = vessels.build_v995_roster()
    princes = vessels.build_prince_rows(roster)
    package = vessels.build_vessels_package(roster, princes)
    if bearer_id is None:
        vessels.exercise_gateways_rejects_a_non_prince_and_archslaughterer_cannot_use_full_export(
            roster, package
        )
    else:
        vessels.exercise_gateways_is_legal_on_source_princes_and_grants_native_mobile_and_charge(
            roster, princes, package, bearer_id
        )


@pytest.mark.parametrize(("accept", "competing_fnp"), [(False, False), (True, False), (True, True)])
def test_v995_scorn_the_witch_hazardous_replay(accept: bool, competing_fnp: bool) -> None:
    scorn.exercise_scorn_resumes_native_hazardous_after_restore_and_replay(accept, competing_fnp)


@pytest.mark.parametrize("choice", ["cleave", "ap", None], ids=["cleave", "improve-ap", "decline"])
def test_v995_wrath_of_khorne_native_fight(
    development_session: LocalGameSession, choice: str | None
) -> None:
    session = staged_mirror_fight(
        development_session,
        fixture_id="wrath-of-khorne",
        positions=POSITIONS,
        command_points={},
    )
    chosen = False
    for _ in range(48):
        request = pending_request(session)
        if (
            request.decision_type == SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE
            and request.actor_id == PLAYER
        ):
            assert not chosen
            options = {
                option.option_id.rsplit(":", 1)[-1]: option.option_id for option in request.options
            }
            assert "cleave" in options
            assert "ap" in options
            count = session.decision_record_count()
            with pytest.raises(DecisionError, match="not in the finite action space"):
                session.submit_option(
                    request_id=request.request_id,
                    result_id=f"{request.request_id}:invalid-grant",
                    option_id=f"{options['cleave']}:different-unit",
                )
            assert session.lifecycle.pending_decision_request() == request
            assert session.decision_record_count() == count
            saved = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(saved)
            assert session.to_persistence_payload() == saved
            status = session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:wrath-of-khorne",
                option_id=options[choice] if choice else DECLINE_FIGHT_UNIT_GRANT_OPTION_ID,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
            chosen = True
        elif any(
            option.option_id == DECLINE_STRATAGEM_WINDOW_OPTION_ID for option in request.options
        ):
            status = session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:decline",
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
        elif request.decision_type == "submit_melee_declaration":
            melee = MeleeDeclarationProposalRequest.from_decision_request(request)
            assert chosen
            assert melee.unit_instance_id == FORMATION
            declare_mirror_melee(
                session,
                request,
                melee,
                lambda _model, _targets: TARGET,
                result_id=f"{request.request_id}:wrath-of-khorne-melee",
            )
        else:
            submit_fixture_request(session, request)

        events = session.lifecycle.decision_controller.event_log.records
        sequence_id = next(
            (
                event.payload["sequence_id"]
                for event in events
                if event.event_type == ATTACK_COMPLETION_STATE_EVENT
                and isinstance(event.payload, dict)
                and event.payload["attacking_unit_instance_id"] == FORMATION
            ),
            None,
        )
        if sequence_id is not None:
            break
    else:
        pytest.fail("The Wrath of Khorne formation must finish its native Fight attack.")

    assert chosen
    assert isinstance(sequence_id, str)
    profiles = {
        profile.profile_id: profile
        for gear in session.lifecycle.config.army_catalog.wargear
        for profile in gear.weapon_profiles
    }
    models: set[bool] = set()
    for pool in completed_attack_sequence(
        event_records=events, sequence_id=sequence_id
    ).attack_pools:
        is_character = pool.attacker_model_instance_id.startswith(f"{LEADER}:")
        models.add(is_character)
        profile = pool.weapon_profile
        base = profiles[profile.profile_id]
        base_cleave = weapon_ability_int_value(base, AbilityKind.CLEAVE)
        expected_cleave = (
            max(1, base_cleave or 0) if is_character and choice == "cleave" else base_cleave
        )
        assert weapon_ability_int_value(profile, AbilityKind.CLEAVE) == expected_cleave
        assert profile.armor_penetration.final == base.armor_penetration.final - int(
            is_character and choice == "ap"
        )
    assert models == {True, False}
    artifact = session.replay_artifact(artifact_id="v995-wrath-of-khorne")
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly


@pytest.mark.parametrize(
    ("selection_id", "left", "right", "epic"),
    [
        pytest.param("angron", ((60.0, 22.0),), ((64.3, 22.0),), True, id="epic-hero"),
        pytest.param(
            "exalted-eightbound-2",
            ((60.0, 22.0), (58.2, 22.0), (58.2, 23.8)),
            ((61.9, 22.0), (63.7, 22.0), (63.7, 23.8)),
            False,
            id="non-character",
        ),
    ],
)
def test_v995_wrath_of_khorne_excludes_ineligible_native_fighters(
    development_session: LocalGameSession,
    selection_id: str,
    left: tuple[tuple[float, float], ...],
    right: tuple[tuple[float, float], ...],
    epic: bool,
) -> None:
    unit_by_player = {
        "player-a": f"berzerkers-a:{selection_id}",
        "player-b": f"berzerkers-b:{selection_id}",
    }
    positions: dict[str, tuple[tuple[float, float], ...]] = {
        unit: poses for unit, poses in POSITIONS.items() if unit != TARGET
    }
    positions.update({unit_by_player["player-a"]: left, unit_by_player["player-b"]: right})
    session = staged_mirror_fight(
        development_session,
        fixture_id=f"wrath-of-khorne-ineligible-{selection_id}",
        positions=positions,
        command_points={},
    )
    state = session.lifecycle.state
    assert state is not None
    for unit_id in unit_by_player.values():
        keywords = rules_unit_view_by_id(state=state, unit_instance_id=unit_id).keywords
        assert ("CHARACTER" in keywords) is epic
        assert ("EPIC HERO" in keywords) is epic

    selected_unit: str | None = None
    for _ in range(30):
        request = pending_request(session)
        assert all(
            not option.option_id.startswith(source.WRATH_OF_KHORNE_RULE_ID)
            for option in request.options
        )
        if request.decision_type == "select_fight_activation":
            assert selected_unit is None
            assert request.actor_id is not None
            selected_unit = unit_by_player[request.actor_id]
            (activation,) = [
                option for option in request.options if option.option_id.endswith(selected_unit)
            ]
            status = session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:ineligible-wrath-activation",
                option_id=activation.option_id,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
        elif request.decision_type == "submit_melee_declaration":
            assert selected_unit is not None
            declaration = MeleeDeclarationProposalRequest.from_decision_request(request)
            assert declaration.unit_instance_id == selected_unit
            assert declaration.available_weapons
            return
        else:
            submit_fixture_request(session, request)
    pytest.fail("The selected ineligible fighter must reach its native melee declaration.")
