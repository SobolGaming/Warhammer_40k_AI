"""Test-only Blood Tithe source and occurrence checks against a split shooting checkpoint."""

from dataclasses import replace
from hashlib import sha256

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.unit.blood_offering_scenarios import advance_to_death
from tests.factions.world_eaters.world_eaters_helpers import _fixed_secondary_choice
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.faction_batch01 import unit_placement

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.descriptor_hash import canonical_payload_sha256
from warhammer40k_core.core.dice import DiceExpression, DiceRollResult, DiceRollSpec
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.destruction_provenance import DestructionAttackKind
from warhammer40k_core.engine.destruction_source_attribution import (
    validate_destruction_source_identity,
)
from warhammer40k_core.engine.event_log import EventLog
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.lifecycle_restore_consistency import validate_payload_consistency
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.model_destruction_cause_authority import (
    ModelDestructionCauseKind,
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, GameLifecycleStage
from warhammer40k_core.engine.primary_historical_events import (
    PRIMARY_UNIT_DESTRUCTION_RECORDED_EVENT,
    primary_destruction_recorded_state_payload,
)
from warhammer40k_core.engine.primary_historical_evidence import (
    validate_primary_historical_evidence_state,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_daemonkin_v1008 as pact,
)


def _request(
    catalog: ArmyCatalog, army: str, player: str, units: dict[str, str]
) -> ArmyMusterRequest:
    choices = tuple(
        UnitMusterSelection(
            key,
            uid,
            tuple(
                ModelProfileSelection(c.model_profile_id, c.min_models)
                for c in catalog.datasheet_by_id(uid).composition
            ),
        )
        for key, uid in units.items()
    )
    request = ArmyMusterRequest(
        army_id=army,
        player_id=player,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection("world-eaters", ("khorne-daemonkin",)),
        force_disposition_id="reconnaissance",
        unit_selections=choices,
        warlord_selection=WarlordSelection(
            choices[0].model_profile_selections[0].model_profile_id,
            1,
            choices[0].unit_selection_id,
            "fixture:warlord",
        ),
        battle_size=BattleSize.STRIKE_FORCE,
        roster_legality_required=True,
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=request)
    return replace(
        request,
        unit_points=cost.roster_unit_point_values(),
        points_source_package_id=prices.source_package().source_package_id,
    )


@pytest.fixture(scope="module")
def battle() -> LocalGameSession:
    catalog, geometry = prices.roster_catalog("berzerkers", detachment_id="khorne-daemonkin")
    requests = (
        _request(catalog, "own", "owner", {"victim": "000004103", "second-victim": "000004103"}),
        _request(catalog, "foe", "opponent", {"warlord": "000002621", "shooter": "000002638"}),
    )
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="opponent",
        defender_player_id="owner",
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="reconnaissance",
    )
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="pact-fixture",
        deployment_map_id="pact-fixture",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    config = GameConfig(
        game_id="pact-history",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=geometry,
        army_muster_requests=requests,
        player_ids=("owner", "opponent"),
        turn_order=("opponent", "owner"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    lc = GameLifecycle()
    lc.start(config)
    state = lc.state
    assert state is not None
    coords = {
        "own:victim": (16, 20),
        "own:second-victim": (16, 25),
        "foe:warlord": (37, 43),
        "foe:shooter": (26, 22),
    }
    placed: list[PlacedArmy] = []
    for req in requests:
        army = muster_army(catalog=catalog, request=req, model_geometries=geometry)
        # Declare two previously wounded units at the shooting checkpoint.
        if army.player_id == "owner":
            army = replace(
                army,
                units=tuple(
                    replace(
                        u, own_models=tuple(replace(m, wounds_remaining=1) for m in u.own_models)
                    )
                    for u in army.units
                ),
            )
        state.record_army_definition(army)
        state.record_secondary_mission_choice(_fixed_secondary_choice(player_id=army.player_id))
        placed.append(
            PlacedArmy(
                army.army_id,
                army.player_id,
                tuple(
                    unit_placement(
                        army.army_id, army.player_id, u, (Pose.at(*coords[u.unit_instance_id]),)
                    )
                    for u in army.units
                ),
            )
        )
    state.record_battlefield_state(
        BattlefieldRuntimeState(
            config.game_id,
            mission.battlefield_width_inches,
            mission.battlefield_depth_inches,
            placed_armies=tuple(placed),
            terrain_features=mission.terrain_features,
        )
    )
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.battle_round = 1
    state.active_player_id = "opponent"
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)
    session = LocalGameSession(GameLifecycle.from_payload(lc.to_payload()))
    assert _preview(session) == ()
    assert advance_to_death(session, hazard=False, duplicate=True) is None
    return session


_PAGE = "faction-app:blood-legions:detachment:khorne-daemonkin"
_CAPTURE = "b0b5e9cd004ed9168f6e8a6784db93d21f744ffe0ae4df0a6eb4d7213870e254"


def test_scoped_receipts() -> None:
    """Character offsets into operative_text, including costs and payment windows."""
    assert _PAGE in pact.faction_package().evidence_required_source_ids
    (page,) = (p for p in pact.source_audit().observations if p.source_id == _PAGE)
    assert page.app_version == "1008"
    assert page.capture_sha256 == _CAPTURE
    text = page.operative_text
    fields = (
        (357, 1110, "af1e1424d5daeedd69a2def0fe3ba3b7e1dc54d74155e8269cc47840e43c6fe2"),
        (1125, 1438, "c400605625d32accff43a58d9ace92b7693e3c39c837aab147d621b36ff88212"),
        (1440, 1611, "f8867d3e9cbda766fd332793de3f81838763e3483b12c6639bd1964c46e2627f"),
        (3184, 3582, "feb9845adbe1e6850672481f5e2073c1ddd06d1aaf23947b03e3f7e3b4ed7d0a"),
    )
    for start, end, digest in fields:
        assert sha256(text[start:end].encode()).hexdigest() == digest
    rule, blade, armour, skull = (text[start:end] for start, end, _ in fields)
    assert "on a 3+" in rule
    assert "At the start of the Command phase" in rule
    assert "bearer\u2019s unit destroys an enemy unit with a melee attack" in blade
    assert "automatically gain 1 Blood Tithe point instead" in blade
    assert "If the bearer is destroyed" in armour
    assert "as a result of those attacks" in skull
    assert "D3BTP" in skull
    assert skull.endswith("\n\n1")


def _preview(
    session: LocalGameSession, prior: tuple[DiceRollResult, ...] = ()
) -> tuple[DiceRollResult, ...]:
    """Test oracle for direct attacks in this fixture only. Never credit a live balance."""
    lc = session.lifecycle
    state = lc.state
    assert state is not None
    decisions = lc.decision_controller
    events = decisions.event_log.records
    validate_payload_consistency(
        state=state,
        config=lc.config,
        event_records=events,
        decision_records=decisions.records,
        pending_decision_requests=decisions.queue.pending_requests,
    )
    validate_primary_historical_evidence_state(state)
    # Read the actual committed ordering, rather than relying on state-list order.
    recorded = {d.destruction_id: d for d in state.primary_unit_destruction_states}
    by_id = {event.event_id: event for event in events}
    requests: list[DiceRollSpec] = []
    for event in events:
        if event.event_type != PRIMARY_UNIT_DESTRUCTION_RECORDED_EVENT:
            continue
        assert isinstance(event.payload, dict)
        key = primary_destruction_recorded_state_payload(
            event.payload["primary_unit_destruction_state"]
        )["destruction_id"]
        death = recorded[key]
        attr = death.destruction_attribution
        if attr is None or attr.destroying_player_id == death.destroyed_player_id:
            continue
        player = attr.destroying_player_id
        army = state.army_definition_for_player(player)
        assert army is not None
        assert army.detachment_selection == DetachmentSelection(pact.FACTION, (pact.DETACHMENT,))
        assert not army.enhancement_assignments
        witness = death.source_rules_unit_objective_proximity_witness
        assert witness is not None
        assert witness.rules_unit_instance_id == attr.source_rules_unit_instance_id
        validate_destruction_source_identity(
            state=state,
            source_rules_unit_instance_id=attr.source_rules_unit_instance_id,
            source_model_instance_id=attr.source_model_instance_id,
            destroying_player_id=player,
        )
        (unit_id,) = witness.component_unit_instance_ids
        unit = army.source_unit_by_id(unit_id)
        assert attr.source_model_instance_id in unit.own_model_ids()
        assert {"WORLD EATERS", pact.KEYWORD}.intersection(unit.faction_keywords)
        assert death.source_model_destroyed_event_id is not None
        cause = consumed_model_destruction_cause_authority_for_event(
            state=state, event=by_id[death.source_model_destroyed_event_id]
        )
        assert cause.source_authority_finalized
        assert cause.cause_kind is ModelDestructionCauseKind.ATTACK_DAMAGE
        assert attr.destruction_provenance.attack_kind is DestructionAttackKind.RANGED
        assert (
            cause.producer_context["attack_context_id"]
            == attr.destruction_provenance.attack_context_id
        )
        # Owner, source, occurrence and cause stay separate from the source label.
        occurrence = canonical_payload_sha256(
            {
                "capture": _CAPTURE,
                "game": state.game_id,
                "destruction": key,
                "owner": player,
                "event": death.source_model_destroyed_event_id,
                "cause": cause.cause_id,
                "attribution": attr.to_payload(),
            }
        )
        requests.append(
            DiceRollSpec(
                DiceExpression(1, 6), _PAGE + ":blood-tithe:" + occurrence, "blood_tithe", player
            )
        )
    assert len({spec.reason for spec in requests}) == len(requests)
    # Reproduce a speculative suffix from the same checkpoint on a private copy.
    log = EventLog.from_payload(decisions.event_log.to_payload())
    dice = DiceRollManager(state.private_rng_seed, event_log=log)
    results = tuple(dice.roll(spec).original_result for spec in requests)
    if results[: len(prior)] != prior:
        raise GameLifecycleError("Mismatched detached result prefix.")
    return results[len(prior) :]


def test_committed_split_attack_once_per_enemy_rules_unit(battle: LocalGameSession) -> None:
    before = battle.to_persistence_payload()
    results = _preview(battle)
    assert len(results) == 2
    assert {r.spec.actor_id for r in results} == {"opponent"}
    assert len({r.spec.reason for r in results}) == 2
    assert all(r.source == "rng" for r in results)
    assert tuple(r.total for r in results) == (2, 3)
    assert tuple(r.total >= 3 for r in results) == (False, True)
    assert _preview(battle, results[:1]) == results[1:]
    assert _preview(battle, results) == ()
    restored = LocalGameSession.from_persistence_payload(before)
    retained = tuple(DiceRollResult.from_payload(r.to_payload()) for r in results)
    assert _preview(restored) == results
    assert _preview(restored, retained) == ()
    assert battle.to_persistence_payload() == before
    assert_exact_replay(battle)


def test_victim_cannot_claim_destroyer_authority(battle: LocalGameSession) -> None:
    state = battle.lifecycle.state
    assert state is not None
    for death in state.primary_unit_destruction_states:
        attr = death.destruction_attribution
        assert attr is not None
        assert death.destroyed_player_id == "owner"
        with pytest.raises(GameLifecycleError, match="must belong to the destroying player"):
            validate_destruction_source_identity(
                state=state,
                source_rules_unit_instance_id=attr.source_rules_unit_instance_id,
                source_model_instance_id=attr.source_model_instance_id,
                destroying_player_id=death.destroyed_player_id,
            )


def test_forged_prior_cannot_suppress_a_roll(battle: LocalGameSession) -> None:
    first, second = _preview(battle)
    wrong_owner = replace(first, spec=replace(first.spec, actor_id="owner"))
    wrong_value = replace(first, values=(7 - first.total,), total=7 - first.total)
    for prefix in ((second,), (first, first), (wrong_owner,), (wrong_value,)):
        with pytest.raises(GameLifecycleError, match="prefix"):
            _preview(battle, prefix)


@pytest.mark.parametrize("tamper", ["occurrence", "cause", "source"])
def test_missing_or_mismatched_authority_rejected(battle: LocalGameSession, tamper: str) -> None:
    restored = LocalGameSession(GameLifecycle.from_payload(battle.lifecycle.to_payload()))
    state = restored.lifecycle.state
    assert state is not None
    if tamper == "occurrence":
        state.primary_unit_destruction_states.pop()
    elif tamper == "cause":
        state.model_destruction_cause_authorities.pop()
    else:
        first, second = state.primary_unit_destruction_states
        state.primary_unit_destruction_states[0] = replace(
            first, source_model_destroyed_event_id=second.source_model_destroyed_event_id
        )
    with pytest.raises(GameLifecycleError):
        _preview(restored)
