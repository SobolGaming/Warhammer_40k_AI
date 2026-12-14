"""December Fight-start selection and attack allocation for Virulent Blessing."""

import pytest

from tests.factions.chaos_daemons.december import december_definitions
from tests.support.faction_batch01 import anchor, locate, scene, selection
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    AllocatedAttackDamageModifierContext,
)
from warhammer40k_core.engine.attack_damage_modifier_selection import (
    damage_value_from_operations,
    generic_allocated_damage_characteristic_operations,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize(
    ("active", "accept"), [("owner", True), ("opponent", True), ("owner", False)]
)
def test_december_virulent_blessing_allocation(active: str, accept: bool) -> None:
    definitions = december_definitions()
    catalog = definitions.package.army_catalog
    fixture = scene(
        definitions,
        (
            selection(definitions, "000001465", "rotigus"),
            selection(definitions, "000001117", "kairos"),
        ),
        (selection(definitions, "000001117", "target"), selection(definitions, "000001105", "far")),
        phase=BattlePhase.FIGHT,
        active=active,
        seed="blessing",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    for uid, x, y in (
        ("own:rotigus", 10, 10),
        ("own:kairos", 10, 22),
        ("foe:target", 16, 10),
        ("foe:far", 50, 20),
    ):
        locate(fixture, uid, (Pose.at(x, y),))
    anchor(fixture)
    session = fixture.session
    for i in range(12):
        request = begin(session)
        if request.decision_type == "select_faction_rule_fight_phase_start_option":
            break
        assert request.decision_type == "resolve_sequencing_order", request.decision_type
        choose(session, request.options[0].option_id, result_id=f"order:{i}")
    else:
        raise AssertionError("Virulent Blessing was not offered.")
    assert request.actor_id == "owner"
    assert len(request.options) == 2
    assert {o.label for o in request.options} == {"Select foe:target", "Do not use this ability"}
    selected = next(o for o in request.options if o.option_id.endswith(":decline") != accept)
    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    choose(session, selected.option_id, result_id="blessing")
    state = session.lifecycle.state
    assert state is not None
    mods = session.lifecycle._require_runtime_content_bundle().runtime_modifier_registry  # pyright: ignore[reportPrivateUsage]
    for attacker, weapon, expected in (
        ("own:rotigus", "000001465:gnarlrod", int(accept)),
        ("own:kairos", "000001117:staff-of-tomorrow", 0),
    ):
        profile = next(w for w in catalog.wargear if w.wargear_id == weapon).weapon_profiles[0]
        model = fixture.units[attacker].own_models[0].model_instance_id
        for target in ("foe:target", "foe:far"):
            declared = mods.modified_weapon_profile(
                WeaponProfileModifierContext(
                    state, BattlePhase.FIGHT, attacker, model, target, profile
                )
            )
            assert declared.damage_profile == profile.damage_profile
            context = AllocatedAttackDamageModifierContext(
                state,
                BattlePhase.FIGHT,
                attacker,
                model,
                target,
                fixture.units[target].own_models[0].model_instance_id,
                declared,
                3,
            )
            operations = generic_allocated_damage_characteristic_operations(
                context, attack_strength=8, target_toughness=10
            )
            assert damage_value_from_operations(3, operations) == 3 + (
                expected if target == "foe:target" else 0
            )
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="blessing"))
        .run()
        .reproduced_exactly
    )
