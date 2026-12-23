"""December component attacks using the retained Monster Mash geometry and profiles."""

import pytest

from tests.factions.chaos_daemons.december import december_definitions
from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    continue_mortal_wound_application,
    model_by_id,
)
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12


@pytest.mark.parametrize(
    ("sheet", "slug", "weapon", "minimum", "maximum"),
    [
        ("000001117", "kairos-fateweaver", "infernal-gateway:witchfire", 4, 9),
        ("000001120", "lord-of-change", "bolt-of-change:witchfire", 9, 9),
        ("000001148", "belakor", "betraying-shades:witchfire", 9, 9),
        ("000001465", "rotigus", "streams-of-brackish-filth:standard", 2, 12),
        ("000001648", "shalaxi-helbane", "lash-of-slaanesh:standard", 6, 6),
    ],
)
@pytest.mark.parametrize("wounds", [7, 8])
def test_december_damaged_hits_at_threshold(
    sheet: str, slug: str, weapon: str, minimum: int, maximum: int, wounds: int
) -> None:
    (card,) = (
        c
        for c in mfm_2026_12.source_audit().observations
        if c.source_id == "faction-app:chaos-daemons:datasheet:" + slug
    )
    assert card.app_version == "1008"
    assert "DAMAGED: 1-7 WOUNDS REMAINING" in card.operative_text
    assert (
        "While this model has 1-7 wounds remaining, "
        "each time this model makes an attack, subtract 1 from the Hit roll." in card.operative_text
    )
    d = december_definitions()
    s = scene(
        d,
        (selection(d, sheet, "attacker"),),
        (selection(d, "000001117", "target"),),
        phase=BattlePhase.SHOOTING,
        seed="damaged",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    locate(s, "own:attacker", (Pose.at(10, 10),))
    locate(s, "foe:target", (Pose.at(20, 10),))
    unit = s.units["own:attacker"]
    (model,) = unit.own_models
    (effect,) = unit.damaged_effects
    assert (effect.damaged_effect_id, effect.wounds_min, effect.wounds_max, effect.modifier) == (
        sheet + ":damaged:001",
        1,
        7,
        -1,
    )
    anchor(s)
    # Record actual wound applications after placement. Any prevention leaves
    # a smaller remaining amount for the next independent fixture application.
    for step in range(12):
        current = model_by_id(state=s.state, model_instance_id=model.model_instance_id)
        if current.current_wounds == wounds:
            break
        remaining = current.current_wounds - wounds
        assert remaining > 0
        result = continue_mortal_wound_application(
            state=s.state,
            decisions=s.session.lifecycle.decision_controller,
            dice_manager=DiceRollManager(
                s.state.private_rng_seed,
                event_log=s.session.lifecycle.decision_controller.event_log,
            ),
            request_id=f"prior-damage-{step}",
            progress=MortalWoundApplicationProgress.start(
                application_id=f"prior-damage-{step}",
                source_rule_id="constructed:prior-damage",
                source_context={"source_kind": "fixture_preexisting_casualties"},
                destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                    state=s.state,
                    destroying_player_id="opponent",
                    source_rules_unit_instance_id=None,
                    source_model_instance_id=None,
                    destruction_source_kind=DestructionSourceKind.ABILITY,
                    action_phase=BattlePhase.SHOOTING,
                    source_step="fixture_preexisting_casualties",
                ),
                target_unit_instance_id=unit.unit_instance_id,
                defender_player_id="owner",
                mortal_wounds=remaining,
                spill_over=True,
            ),
        )
        assert result.request is None
        assert result.application is not None
    assert (
        model_by_id(state=s.state, model_instance_id=model.model_instance_id).current_wounds
        == wounds
    )
    session = s.session
    q = begin(session)
    if slug == "lord-of-change":
        assert q.decision_type == "select_faction_rule_shooting_phase_start_option"
        (spell,) = (o for o in q.options if o.option_id.endswith("_ignores_cover"))
        q = choose(session, spell.option_id, result_id="magicks")
    assert q.decision_type == "select_shooting_unit"
    choose(session, unit.unit_instance_id, result_id="shooter")
    declaration = choose(session, "normal", result_id="normal")
    assert declaration.decision_type == "submit_shooting_declaration"
    profile = sheet + ":" + weapon
    (row,) = (r for r in weapon_rows(declaration) if r["weapon_profile_id"] == profile)
    assert row["model_instance_id"] == model.model_instance_id
    status = submit(session, [row], ["foe:target"], "normal")
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    for i in range(32):
        if events(session, "attack_sequence_completed"):
            break
        request = begin(session)
        token = {
            "select_psychic_attack_modifier_ignores": "keep-all-modifiers",
            "use_stratagem": "decline_stratagem_window",
        }[request.decision_type]
        choose(session, token, result_id=f"resolve-{i}")
    assert len(events(session, "attack_sequence_completed")) == 1
    hits = [e["payload"] for e in events(session, "attack_sequence_step") if e["step"] == "hit"]
    assert minimum <= len(hits) <= maximum
    for hit in hits:
        assert isinstance(hit, dict)
        assert hit["weapon_profile_id"] == profile
        if slug == "rotigus":
            assert "TORRENT" in card.operative_text
            assert hit["skipped"] is hit["successful"] is True
            assert hit["critical"] is False
            assert hit["roll_state"] is hit["unmodified_roll"] is hit["final_roll"] is None
            assert hit["modifier"] == hit["capped_modifier"] == 0
        else:
            delta = -1 if wounds == 7 else 0
            assert hit["modifier"] == hit["capped_modifier"] == delta
            raw = hit["unmodified_roll"]
            assert isinstance(raw, int)
            assert hit["final_roll"] == max(1, raw + delta)
            assert hit["target_number"] == 2
            assert hit["successful"] is (raw + delta >= 2)
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="damaged-hits"))
        .run()
        .reproduced_exactly
    )
