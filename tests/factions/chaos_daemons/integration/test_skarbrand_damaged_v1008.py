"""December Chaos Daemons Slaughter and Carnage in the native attack sequence."""

import pytest

from tests.factions.chaos_daemons.december import december_definitions
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section04_fixtures import finish_attacks, weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import decline_moves, melee_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.healing import HealingEffect, resolve_healing_until_blocked
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

SHEET = "000001105"
OWNER = "own:skarbrand"
TARGET = "foe:target"
SOURCE = "faction-app:chaos-daemons:datasheet:skarbrand"
AXES = SHEET + ":slaughter-and-carnage"
BELLOW = SHEET + ":bellow-of-endless-fury:standard"


def _wounded(*, ranged: bool, recover: bool) -> LocalGameSession:
    defs = december_definitions()
    phase = BattlePhase.SHOOTING if ranged else BattlePhase.FIGHT
    battle = scene(
        defs,
        (selection(defs, SHEET, "skarbrand"),),
        (selection(defs, "000001117", "target"),),
        phase=phase,
        seed="slaughter",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    locate(battle, OWNER, (Pose.at(10, 10),))
    locate(battle, TARGET, (Pose.at(20 if ranged else 14.4, 10),))
    anchor(battle)
    life = battle.session.lifecycle
    apply_direct_mortal_wounds_to_unit(
        state=battle.state,
        decisions=life.decision_controller,
        application_id="fixture:prior-damage",
        source_rule_id="fixture:prior-damage",
        source_context={"source_kind": "fixture_preexisting_casualties"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=battle.state,
            destroying_player_id="opponent",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=phase,
            source_step="fixture_preexisting_casualties",
        ),
        target_unit_instance_id=OWNER,
        mortal_wounds=13,
    )
    if recover:
        healed, request = resolve_healing_until_blocked(
            state=battle.state,
            decisions=life.decision_controller,
            ruleset_descriptor=life.config.ruleset_descriptor,
            effect=HealingEffect("fixture:heal", OWNER, 1, "opponent"),
        )
        assert request is None
        (step,) = healed.resolved_steps
        assert (step.starting_wounds_remaining, step.final_wounds_remaining) == (7, 8)
    return session_from_casualty_checkpoint(life)


@pytest.mark.parametrize("mode", ["strike", "sweep", "bellow"])
@pytest.mark.parametrize("recover", [False, True], ids=["seven", "healed-eight"])
def test_skarbrand_attacks(mode: str, recover: bool) -> None:
    ranged = mode == "bellow"
    game = _wounded(ranged=ranged, recover=recover)
    state = game.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("owner")
    assert army is not None
    (model,) = army.source_unit_by_id(OWNER).own_models
    assert model.current_wounds == (8 if recover else 7)
    profile = BELLOW if ranged else AXES + ":" + mode
    if ranged:
        assert begin(game).decision_type == "select_shooting_unit"
        choose(game, OWNER, result_id="fire")
        req = choose(game, "normal", result_id="normal")
    else:
        activation = decline_moves(game)
        assert activation.decision_type == "select_fight_activation"
        assert activation.actor_id == "owner", activation
        (option,) = activation.options
        assert isinstance(option.payload, dict)
        assert option.payload["unit_instance_id"] == OWNER
        choose(game, option.option_id, result_id="activate")
        req = decline_moves(game)
        assert req.decision_type == "submit_melee_declaration"
    (row,) = (r for r in weapon_rows(req) if r["weapon_profile_id"] == profile)
    saved = game.to_persistence_payload()
    game = LocalGameSession.from_persistence_payload(saved)
    assert game.to_persistence_payload() == saved
    if ranged:
        status = submit(game, [row], [TARGET], "normal")
    else:
        payload = melee_payload(req, attack=False)
        assert isinstance(payload, dict)
        declaration: dict[str, JsonValue] = {
            "attacker_model_instance_id": row["model_instance_id"],
            "wargear_id": row["wargear_id"],
            "weapon_profile_id": profile,
            "weapon_instance_id": row["weapon_instance_id"],
            "selected_weapon_ability_ids": [],
            "target_allocations": [{"target_unit_instance_id": TARGET}],
        }
        payload["declarations"] = [declaration]
        status = game.submit_parameterized_payload(
            request_id=req.request_id, result_id="swing", payload=payload
        )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    finish_attacks(game)
    (receipt,) = events(game, "attack_sequence_completion_state_recorded")
    sequence = receipt["sequence_id"]
    assert isinstance(sequence, str)
    completed = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records, sequence_id=sequence
    )
    (pool,) = completed.attack_pools
    assert pool.weapon_profile_id == profile
    assert pool.attacker_model_instance_id == model.model_instance_id
    attacks = pool.weapon_profile.attack_profile
    if ranged:
        assert not attacks.modifiers
        dice = attacks.dice_expression
        assert dice is not None
        assert (dice.quantity, dice.sides, dice.modifier) == (2, 6, 0)
        assert 2 <= pool.attacks <= 12
    else:
        base = 8 if mode == "strike" else 16
        assert attacks.source_fixed_value == base
        assert attacks.fixed_attacks == pool.attacks == base + 1 + (0 if recover else 2)
        effects = {m.modifier_id: m for m in attacks.modifiers}
        aura_id = SHEET + ":rage-embodied-aura"
        aura = effects[aura_id + ":attacks"]
        assert (aura.source_id, aura.operand) == (aura_id, 1)
        assert (SHEET + ":damaged:001" in effects) is not recover
        if not recover:
            bonus = effects[SHEET + ":damaged:001"]
            assert bonus.operand == 2
            assert bonus.source_id == SOURCE
    replay = ReplayRunner.from_payload(game.replay_artifact(artifact_id="slaughter")).run()
    assert replay.reproduced_exactly, replay.diagnostics


@pytest.mark.parametrize("owner", ["monster-mash", "cavalcade-shadow-bloodthirster"])
def test_skarbrand_damage_uses_both_printed_profiles(owner: str) -> None:
    (page,) = (o for o in mfm_2026_12.source_audit().observations if o.source_id == SOURCE)
    assert page.app_version == "1008"
    assert (
        "While this model has 1-7 wounds remaining, add 2 to the Attacks characteristic "
        "of this model\u2019s Slaughter and Carnage." in page.operative_text
    )
    catalog, _ = mfm_2026_12.roster_catalog(owner)
    sheet = catalog.datasheet_by_id(SHEET)
    (damaged,) = sheet.damaged_effects
    assert damaged.source_id == page.source_id
    assert damaged.source_id in sheet.source_ids
    assert (damaged.wounds_min, damaged.wounds_max, damaged.modifier) == (1, 7, 2)
    (axes,) = (w for w in catalog.wargear if w.wargear_id == AXES)
    assert damaged.weapon_names == tuple(p.name for p in axes.weapon_profiles)
    assert tuple(p.profile_id for p in axes.weapon_profiles) == (AXES + ":strike", AXES + ":sweep")
    for mode, count in (("strike", 8), ("sweep", 16)):
        assert f"Slaughter and Carnage ({mode})\n{count}\n" in page.operative_text
