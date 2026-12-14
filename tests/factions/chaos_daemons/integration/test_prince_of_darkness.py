"""Prince of Darkness in the December shooting selection window."""

from dataclasses import replace

from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.list_validation import MusteringOptionSelection
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.stealth import rules_unit_stealth_sources
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_december as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_rosters_2026_09 as legacy,
)


def test_prince_of_darkness_snapshots_aura_on_enemy_selection() -> None:
    catalog, geometry = source.prince_catalog()
    original = legacy.catalog_package()
    old = original.army_catalog.datasheet_by_id(source.PRINCE_ID)
    assert any(a.ability_id == source.DARKNESS_ID and a.rule_ir_payload for a in old.abilities)
    assert all(
        source.PRINCE_ID not in d.unit_datasheet_ids
        for d in catalog.detachments
        if d.detachment_id == "shadow-legion"
    )
    definitions = Section02Definitions(
        replace(
            original,
            army_catalog=replace(
                catalog,
                detachments=tuple(
                    replace(d, force_disposition_ids=("take-and-hold", "purge-the-foe"))
                    if d.detachment_id == "daemonic-incursion"
                    else d
                    for d in catalog.detachments
                ),
            ),
            model_geometries=geometry,
        ),
        0.0,
    )
    prince = replace(
        selection(definitions, source.PRINCE_ID, "prince"),
        mustering_option_selections=(
            MusteringOptionSelection(f"{source.PRINCE_ID}:daemonic-allegiance:nurgle"),
        ),
    )
    fixture = scene(
        definitions,
        (
            prince,
            selection(definitions, "000001117", "near"),
            selection(definitions, "000001465", "outside"),
        ),
        (
            selection(definitions, "000001117", "shooter"),
            selection(definitions, "000001465", "alternate"),
        ),
        phase=BattlePhase.SHOOTING,
        active="opponent",
        seed="december-prince",
        detachment_id_by_faction={"chaos-daemons": "daemonic-incursion"},
    )
    for uid, x, y in (
        ("foe:shooter", 56, 4),
        ("foe:alternate", 4, 4),
        ("own:prince", 20, 4),
        ("own:near", 20, 13),
        ("own:outside", 20, 24),
    ):
        locate(fixture, uid, (Pose.at(x, y),))

    def distance(first: str, second: str) -> float:
        (a,) = placed_alive_geometry_models_for_rules_unit(
            state=fixture.state, unit_instance_id=first
        )
        (b,) = placed_alive_geometry_models_for_rules_unit(
            state=fixture.state, unit_instance_id=second
        )
        return a.range_to(b)

    near_y = 13 + (6 - distance("own:near", "own:prince"))
    locate(fixture, "own:near", (Pose.at(20, near_y),))
    alternate_x = 4 + (distance("foe:alternate", "own:prince") - 12)
    locate(fixture, "foe:alternate", (Pose.at(alternate_x, 4),))
    assert distance("own:near", "own:prince") == 6
    assert distance("foe:alternate", "own:prince") == 12
    assert distance("foe:alternate", "own:near") > 12
    assert distance("own:outside", "own:prince") > 6
    assert distance("foe:shooter", "own:prince") > 12
    anchor(fixture)
    session = fixture.session
    for i in range(12):
        request = begin(session)
        if request.decision_type == "select_shooting_unit":
            break
        if request.decision_type == "select_catalog_any_phase_once_per_battle_ability":
            choose(
                session,
                next(o.option_id for o in request.options if o.option_id.endswith(":use")),
                result_id=f"lead:{i}",
            )
            continue
        option = {
            "start_mission_action": "continue_to_shooting",
            "use_stratagem": "decline_stratagem_window",
            "resolve_sequencing_order": request.options[0].option_id,
        }[request.decision_type]
        choose(session, option, result_id=f"lead:{i}")
    else:
        raise AssertionError("No shooting selection.")

    def protected(current: LocalGameSession, uid: str) -> bool:
        state = current.lifecycle.state
        assert state is not None
        bundle = current.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
        return (
            rules_unit_stealth_sources(
                state=state,
                target_unit_instance_id=uid,
                runtime_modifier_registry=bundle.runtime_modifier_registry,
            )
            is not None
        )

    assert not protected(session, "own:near")
    choose(session, "foe:shooter", result_id="shoot")
    grants = events(session, "shooting_unit_selected_effect_granted")
    assert len(grants) == 1
    effect = grants[0]["persisting_effect"]
    assert isinstance(effect, dict)
    assert effect["source_rule_id"] == source.SOURCE_ID
    assert effect["target_unit_instance_ids"] == ["own:near", "own:prince"]
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert protected(restored, "own:near")
    assert protected(restored, "own:prince")
    assert not protected(restored, "own:outside")
    assert not protected(restored, "foe:shooter")
    choose(restored, "normal", result_id="targetless-shot")
    assert begin(restored).decision_type == "select_shooting_unit"
    assert not protected(restored, "own:prince")
    assert not protected(restored, "own:near")
    choose(restored, "foe:alternate", result_id="alternate")
    assert not protected(restored, "own:prince")
    assert protected(restored, "own:near")
    assert not protected(restored, "own:outside")
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="prince"))
        .run()
        .reproduced_exactly
    )
