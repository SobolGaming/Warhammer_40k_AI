"""Staged December Fight, using the Vehicle Zerkers provisional 7.5 x 5 inch hull.

No movement, terrain interaction, setup traversal or physical certification is implied.
"""

import json
from dataclasses import replace
from hashlib import sha256

import pytest
from tests.support.faction_batch01 import Scene, anchor, events, locate, request, scene
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section04_fixtures import finish_attacks

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.fight_resolution import (
    MeleeDeclarationProposal,
    MeleeDeclarationProposalRequest,
    MeleeTargetAllocation,
    MeleeWeaponDeclaration,
)
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.data_package import CatalogVersion, DataPackageId
from warhammer40k_core.rules.source_catalog import SourceArtifactHash
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LORD = "own:khorne-lord-of-skulls"
TARGET = "foe:angron"
GEAR = "000002642:great-cleaver-of-khorne"
STRIKE = GEAR + ":strike"
SWEEP = GEAR + ":sweep"
SOURCE = "faction-app:world-eaters:datasheet:khorne-lord-of-skulls"


def _fight(remaining: int) -> Scene:
    named = current_tournament_muster("vehicle-zerkers", army_id="own", player_id="owner")
    # The small component scene uses Take and Hold for the owner.
    catalog = replace(
        named.catalog,
        detachments=tuple(
            replace(d, force_disposition_ids=(*d.force_disposition_ids, "take-and-hold"))
            if d.detachment_id == "berzerker-warband"
            else d
            for d in named.catalog.detachments
        ),
    )
    package = CanonicalCatalogPackage(
        package_id=DataPackageId("fixture", "december-cleaver", "v1008"),
        catalog_version=CatalogVersion("v1008", "2026-12-09"),
        source_edition="warhammer-40000-11th",
        source_artifacts=(
            SourceArtifactHash(
                "army-list-vehicle-zerkers.json",
                sha256(prices.roster_bytes("vehicle-zerkers")).hexdigest(),
            ),
        ),
        army_catalog=catalog,
        model_geometries=named.model_geometries,
    )
    units = {u.unit_selection_id: u for u in named.request.unit_selections}
    s = scene(
        Section02Definitions(package, 0.0),
        (units["khorne-lord-of-skulls"],),
        (units["angron"], units["maulerfiend-1"]),
        phase=BattlePhase.FIGHT,
        active="owner",
        seed="cleaver-december",
        detachment_id_by_faction={"world-eaters": "berzerker-warband"},
    )
    # A 3.75" half-length against a 100 mm base leaves a gap of about 0.38".
    locate(s, LORD, (Pose.at(15, 15),))
    locate(s, TARGET, (Pose.at(21.1, 15),))
    locate(s, "foe:maulerfiend-1", (Pose.at(35, 23),))
    anchor(s)
    # Staged non-attack damage predates the replay. It still needs a real receipt.
    apply_direct_mortal_wounds_to_unit(
        state=s.state,
        decisions=s.session.lifecycle.decision_controller,
        application_id=f"fixture:prior-damage:{LORD}",
        source_rule_id="fixture:prior-damage",
        source_context={"source_kind": "fixture_preexisting_casualties"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=s.state,
            destroying_player_id="opponent",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.FIGHT,
            source_step="fixture_preexisting_casualties",
        ),
        target_unit_instance_id=LORD,
        mortal_wounds=24 - remaining,
    )
    return s


def _cleaver(
    p: MeleeDeclarationProposalRequest, target: str, profile: str = STRIKE, *, both: bool = False
) -> JsonValue:
    (row,) = (
        r for r in p.available_weapons if isinstance(r, dict) and r["weapon_profile_id"] == profile
    )
    assert row["engaged_target_unit_instance_ids"] == [TARGET]
    assert row["wargear_id"] == GEAR
    model = row["model_instance_id"]
    instance = row["weapon_instance_id"]
    assert isinstance(model, str)
    assert isinstance(instance, str)
    declaration = MeleeWeaponDeclaration(
        attacker_model_instance_id=model,
        wargear_id=GEAR,
        weapon_profile_id=profile,
        weapon_instance_id=instance,
        target_allocations=(MeleeTargetAllocation(target),),
    )
    return validate_json_value(
        MeleeDeclarationProposal(
            p.request_id,
            p.proposal_kind,
            p.actor_id,
            p.battle_round,
            p.unit_instance_id,
            p.source_decision_request_id,
            p.source_decision_result_id,
            (declaration, replace(declaration, weapon_profile_id=STRIKE))
            if both
            else (declaration,),
        ).to_payload()
    )


def _wounds(game: LocalGameSession, unit: str) -> int:
    state = game.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("owner" if unit == LORD else "opponent")
    assert army is not None
    (model,) = army.source_unit_by_id(unit).own_models
    return model.current_wounds


def _declare(g: LocalGameSession) -> MeleeDeclarationProposalRequest:
    status = g.advance_until_decision_or_terminal()
    for i in range(2):
        step = request(status, "submit_movement_proposal")
        move = MovementProposalRequest.from_decision_request_payload(step.payload)
        assert move.proposal_kind == ProposalKind.PILE_IN
        assert isinstance(move.context, dict)
        status = g.submit_parameterized_payload(
            request_id=step.request_id,
            result_id=f"pile-{i}",
            payload=validate_json_value(
                {
                    "proposal_request_id": step.request_id,
                    "proposal_kind": move.proposal_kind.value,
                    "unit_instance_id": move.unit_instance_id,
                    "movement_phase_action": move.movement_phase_action,
                    "movement_mode": move.context["movement_mode"],
                }
            ),
        )
    choice = request(status, "select_fight_activation")
    assert choice.actor_id == "owner"
    (first,) = choice.options
    status = g.submit_option(
        request_id=choice.request_id, option_id=first.option_id, result_id="swing"
    )
    step = request(status, "submit_melee_declaration")
    p = MeleeDeclarationProposalRequest.from_decision_request(step)
    assert p.unit_instance_id == LORD
    assert p.target_unit_instance_ids == (TARGET,)
    return p


@pytest.mark.parametrize(("remaining", "modifier"), [(9, 0), (8, -1)])
def test_great_cleaver_strike(remaining: int, modifier: int) -> None:
    (card,) = (row for row in prices.vehicle_audit().observations if row.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "c073298e03be463c4b3cc7fe3fb9e65f4169cb247747ca28c49b5332786977de"
    assert "Great cleaver of Khorne (strike)\n6\n3+\n16\n-4\n8\n" in card.operative_text
    s = _fight(remaining)
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=s.state, unit_instance_id=LORD
    ) == (TARGET,)
    g = s.session
    initial = g.lifecycle.to_payload()
    assert _wounds(g, LORD) == remaining
    p = _declare(g)
    step = g.lifecycle.pending_decision_request()
    assert step is not None
    saved = g.to_persistence_payload()
    if remaining == 8:
        invalid = g.submit_parameterized_payload(
            request_id=p.request_id,
            payload=_cleaver(p, "foe:maulerfiend-1"),
            result_id="out-of-reach",
        )
        assert invalid.status_kind is LifecycleStatusKind.INVALID
        assert not events(g, "attack_sequence_step")
        assert _wounds(g, TARGET) == 16
        assert _wounds(g, "foe:maulerfiend-1") == 12
    game = LocalGameSession.from_persistence_payload(saved)
    assert game.lifecycle.pending_decision_request() == step
    status = game.submit_parameterized_payload(
        request_id=p.request_id,
        payload=_cleaver(p, TARGET),
        result_id="strike",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    finish_attacks(game)
    (receipt,) = events(game, "attack_sequence_completion_state_recorded")
    sequence_id = receipt["sequence_id"]
    assert isinstance(sequence_id, str)
    completed = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records, sequence_id=sequence_id
    )
    assert completed.attacking_unit_instance_id == LORD
    assert completed.source_phase == BattlePhase.FIGHT
    (pool,) = completed.attack_pools
    assert pool.weapon_profile_id == STRIKE
    assert pool.target_unit_instance_id == TARGET
    assert pool.attacks == 7
    hits: list[int] = []
    damage: list[JsonValue] = []
    for row in events(game, "attack_sequence_step"):
        assert row["sequence_id"] == sequence_id
        data = row["payload"]
        assert isinstance(data, dict)
        if row["step"] == "damage":
            assert data["weapon_profile_id"] == STRIKE
            application = data["damage_application"]
            assert isinstance(application, dict)
            assert application["target_unit_instance_id"] == TARGET
            assert application["requested_damage"] == application["wounds_lost"] == 8
            damage.append(application["final_wounds_remaining"])
        if row["step"] != "hit":
            continue
        assert data["weapon_profile_id"] == STRIKE
        assert data["modifier"] == data["capped_modifier"] == modifier
        assert data["target_number"] == 3
        raw = data["unmodified_roll"]
        assert isinstance(raw, int)
        assert data["final_roll"] == max(1, raw + modifier)
        assert data["successful"] is (raw + modifier >= 3)
        hits.append(raw)
    assert len(hits) == pool.attacks
    # The same natural three hits at nine wounds and misses at eight.
    assert 3 in hits
    assert _wounds(game, "foe:maulerfiend-1") == 12
    if remaining == 9:
        return
    assert damage == [8, 0]
    assert _wounds(game, TARGET) == 0
    restored = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
    assert restored.lifecycle.to_payload() == game.lifecycle.to_payload()
    artifact = ReplayArtifact.capture(
        artifact_id="cleaver",
        initial_lifecycle_payload=initial,
        final_lifecycle=restored.lifecycle,
    )
    replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
    assert replay.reproduced_exactly, replay.to_payload()


def test_great_cleaver_sweep_excludes_simultaneous_strike() -> None:
    (card,) = (row for row in prices.vehicle_audit().observations if row.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "c073298e03be463c4b3cc7fe3fb9e65f4169cb247747ca28c49b5332786977de"
    assert "Great cleaver of Khorne (sweep)\n18\n3+\n8\n-2\n2\n" in card.operative_text
    s = _fight(9)
    g = s.session
    initial = g.lifecycle.to_payload()
    p = _declare(g)
    modes = [w for w in p.available_weapons if isinstance(w, dict) and w["wargear_id"] == GEAR]
    profiles = [w["weapon_profile_id"] for w in modes]
    assert STRIKE in profiles
    assert SWEEP in profiles
    assert len(modes) == 2
    assert modes[0]["weapon_instance_id"] == modes[1]["weapon_instance_id"]
    saved = g.to_persistence_payload()
    invalid = g.submit_parameterized_payload(
        request_id=p.request_id,
        payload=_cleaver(p, TARGET, SWEEP, both=True),
        result_id="duplicate",
    )
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert not events(g, "attack_sequence_step")
    assert _wounds(g, TARGET) == 16

    game = LocalGameSession.from_persistence_payload(saved)
    status = game.submit_parameterized_payload(
        request_id=p.request_id,
        payload=_cleaver(p, TARGET, SWEEP),
        result_id="sweep",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    finish_attacks(game)
    hits = 0
    damage = 0
    for row in events(game, "attack_sequence_step"):
        if row["step"] not in ("hit", "damage"):
            continue
        data = row["payload"]
        assert isinstance(data, dict)
        assert data["weapon_profile_id"] == SWEEP
        if row["step"] == "hit":
            assert data["target_number"] == 3
            hits += 1
        else:
            application = data["damage_application"]
            save = data["saving_throw"]
            assert isinstance(save, dict)
            if application is None:
                assert save["successful"] is True
                continue
            assert save["successful"] is False
            assert isinstance(application, dict)
            assert application["target_unit_instance_id"] == TARGET
            assert application["requested_damage"] == application["wounds_lost"] == 2
            damage += 2
    # Berzerker Warband adds one attack to the chosen mode only.
    assert hits == 19
    assert damage > 0
    assert _wounds(game, TARGET) == 16 - damage
    assert _wounds(game, "foe:maulerfiend-1") == 12
    artifact = ReplayArtifact.capture(
        artifact_id="cleaver-sweep",
        initial_lifecycle_payload=initial,
        final_lifecycle=game.lifecycle,
    )
    replay = ReplayRunner.from_payload(json.loads(json.dumps(artifact.to_payload()))).run()
    assert replay.reproduced_exactly, replay.to_payload()
