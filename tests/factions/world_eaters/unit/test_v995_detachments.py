"""Source inventory and native decision coverage for the v995 detachments."""

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    declare_mirror_melee,
    staged_mirror_fight,
)
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.attack_completion_authority import (
    ATTACK_COMPLETION_STATE_EVENT,
    completed_attack_sequence,
)
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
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
