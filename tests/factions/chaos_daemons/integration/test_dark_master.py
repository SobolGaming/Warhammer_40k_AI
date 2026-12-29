"""Exercise enemy Dark Master Shadow through the native Battle-shock window."""

from dataclasses import replace
from pathlib import Path

import pytest

from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.battle_shock_batch04 import health
from tests.support.faction_batch01 import anchor, events, locate, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section11_fixtures import begin, choose
from tests.support.selected_source_index_fixtures import catalog_and_ability_sources
from tests.support.wahapedia_source_fixtures import (
    bridge_package_id,
    catalog_package_id,
    catalog_version,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.engine.catalog_fight_start_battle_shock import TARGETS_EVENT
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    army_rule,
    shadow_objective_authority,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_component_unit,
)
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_cavalcade_2026_11,
    faction_detachments_2026_27,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.july_faction_packs_2026_07 import (  # noqa: E501
    sloppity_bilepiper_disease_of_mirth as mirth,
)
from warhammer40k_core.rules.wahapedia_bridge import (
    ModelHeightOverride,
    build_wahapedia_canonical_bridge_artifacts,
)
from warhammer40k_core.rules.wahapedia_datasheet_ability_bridge import bridge_datasheet_abilities

BELAKOR = "000001148"
BILEPIPER = "000001468"
BLOODLETTERS = "000001114"


@pytest.fixture(scope="module")
def dark_master_definitions(selected_army_source_index: Path | None) -> Section02Definitions:
    names = {BILEPIPER: ("Sloppity Bilepiper",), BLOODLETTERS: ("Bloodletters", "Bloodreaper")}
    artifacts, ability_sources = catalog_and_ability_sources(
        selected_army_source_index, catalog_ids=tuple(names), ability_ids=(BILEPIPER,)
    )
    tables = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=artifacts,
        bridge_package_id=bridge_package_id(),
        datasheet_ids=tuple(names),
        height_overrides=tuple(
            ModelHeightOverride(
                datasheet_id=sheet_id,
                model_name=name,
                height=30.0,
                height_units=GeometrySourceUnits.MILLIMETERS,
                height_source_id=f"test:dark-master:{name.lower()}:height",
                height_document_reference="Test-only height for native Fight-start range",
                reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
                evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
            )
            for sheet_id, model_names in names.items()
            for name in model_names
        ),
    )
    package = build_canonical_catalog_report(
        package_id=catalog_package_id(), catalog_version=catalog_version(), source_artifacts=tables
    ).require_success()
    catalog = package.army_catalog
    piper = catalog.datasheet_by_id(BILEPIPER)
    (source_row,) = (
        row
        for row in bridge_datasheet_abilities(
            source_artifacts=ability_sources, datasheet_ids=(BILEPIPER,)
        )
        if row.source_row_id == "000001468:5"
    )
    reviewed = mirth.reviewed_ability(source_row.descriptor)
    piper = replace(
        piper,
        abilities=tuple(
            reviewed if row.ability_id == reviewed.ability_id else row for row in piper.abilities
        ),
    )

    cavalcade = chaos_daemons_cavalcade_2026_11.catalog_package()
    source = next(
        row
        for row in faction_detachments_2026_27.detachment_rows()
        if row.detachment_id == "cavalcade-of-chaos"
    )
    (faction,) = catalog.factions
    faction = replace(faction, faction_id=army_rule.CHAOS_DAEMONS_FACTION_ID)
    detachment = DetachmentDefinition(
        canonical_detachment_id=source.detachment_id,
        detachment_id=source.detachment_id,
        name=source.name,
        faction_id=faction.faction_id,
        detachment_point_cost=source.detachment_point_cost,
        unit_datasheet_ids=(BELAKOR, BILEPIPER, BLOODLETTERS),
        force_disposition_ids=("purge-the-foe", "take-and-hold"),
        source_ids=source.source_ids,
    )
    return Section02Definitions(
        replace(
            package,
            army_catalog=replace(
                catalog,
                factions=(faction,),
                detachments=(detachment,),
                datasheets=(
                    cavalcade.army_catalog.datasheet_by_id(BELAKOR),
                    piper,
                    catalog.datasheet_by_id(BLOODLETTERS),
                ),
                wargear=(
                    *catalog.wargear,
                    *(
                        row
                        for row in cavalcade.army_catalog.wargear
                        if row.wargear_id.startswith(f"{BELAKOR}:")
                    ),
                ),
            ),
            model_geometries=(
                *package.model_geometries,
                *(
                    row
                    for row in cavalcade.model_geometries
                    if row.model_profile_id.startswith(f"{BELAKOR}:")
                ),
            ),
        ),
        0.0,
    )


@pytest.mark.parametrize(
    ("belakor_xy", "overlap", "seed", "under_terror", "passes"),
    [
        pytest.param((23.4, 15.1), False, 1, True, False, id="dark-master-only"),
        pytest.param((12.5, 22.0), False, 1, False, False, id="outside-aura"),
        pytest.param((23.4, 15.1), True, 1, True, False, id="overlapping-terror"),
        pytest.param((23.4, 15.1), False, 3, True, True, id="pass-in-dark-master"),
    ],
)
def test_fight_dark_master_applies_terror_to_enemy(
    dark_master_definitions: Section02Definitions,
    belakor_xy: tuple[float, float],
    overlap: bool,
    seed: int,
    under_terror: bool,
    passes: bool,
) -> None:
    definitions = dark_master_definitions
    target_id = "foe:target"
    battle = scene(
        definitions,
        (selection(definitions, BILEPIPER, "piper"), selection(definitions, BELAKOR, "bel")),
        (selection(definitions, BLOODLETTERS, "target"),),
        phase=BattlePhase.CHARGE,
        active="owner",
        seed="roll-review:dark-master",
        rng_seed_label=f"review:edge-seed:{seed}",
    )
    if overlap:
        assert battle.state.mission_setup is not None
        home = min(battle.state.mission_setup.objective_markers, key=lambda marker: marker.x_inches)
        x, y = home.x_inches, home.y_inches
        target_xy, piper_xy = (x + 1.7, y + 10), (x + 3.3, y + 8.15)
        belakor_xy = (x - 2.4, y + 12.1)
    else:
        target_xy, piper_xy = (27.5, 13.0), (27.5, 20.5)
    x, y = target_xy
    locate(
        battle, target_id, tuple(Pose.at(x + 1.4 * (i % 2), y + 1.4 * (i // 2)) for i in range(10))
    )
    locate(battle, "own:bel", (Pose.at(*belakor_xy),))
    locate(battle, "own:piper", (Pose.at(*piper_xy),))
    anchor(battle)
    assert army_rule.shadow_regions_for_player(state=battle.state, player_id="owner") == (
        army_rule.ShadowRegion.OWN_DEPLOYMENT_ZONE,
    )

    assert (
        shadow_objective_authority.unit_intersects_deployment_zones(
            state=battle.state, unit_instance_id=target_id, player_id="owner", owner_zone=True
        )
        is overlap
    )
    (belakor,) = placed_alive_geometry_models_for_component_unit(
        state=battle.state, component_unit_instance_id="own:bel"
    )
    targets = placed_alive_geometry_models_for_component_unit(
        state=battle.state, component_unit_instance_id=target_id
    )
    distance = min(
        shapely_backend.base_footprint_distance(belakor.base, belakor.pose, model.base, model.pose)
        for model in targets
    )
    assert (distance <= 6) is under_terror
    assert not army_rule.unit_within_shadow_of_chaos(
        state=battle.state, player_id="opponent", unit_instance_id=target_id
    )

    session = session_from_casualty_checkpoint(battle.session.lifecycle)
    before = health(session, target_id)
    pending = begin(session)
    if pending.decision_type == "select_charging_unit":
        pending = choose(session, "complete_charge_phase", result_id="dark-master:charge")
    (targeting,) = events(session, TARGETS_EVENT)
    assert targeting["source_rule_id"] == mirth.SOURCE_ID
    assert targeting["targets"] == [target_id]
    (row,) = events(session, "battle_shock_test_resolved")
    outcome = row["battle_shock_result"]
    assert isinstance(outcome, dict)
    modified = outcome["modified_roll"]
    assert isinstance(modified, dict)
    modifiers = modified["modifiers"]
    assert isinstance(modifiers, list)
    assert len(modifiers) == int(under_terror)
    if under_terror:
        (modifier,) = modifiers
        assert isinstance(modifier, dict)
        assert modifier["source_id"] == army_rule.JULY_SOURCE_RULE_ID
        assert modifier["operand"] == -1
    assert (
        army_rule.unit_within_shadow_of_chaos(
            state=battle.state, player_id="owner", unit_instance_id=target_id
        )
        is under_terror
    )
    assert outcome["passed"] is passes

    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="enemy-dark-master"))
        .run()
        .reproduced_exactly
    )
    for current in (session, restored):
        request = pending
        if under_terror and not passes:
            assert request.decision_type == "select_mortal_wound_model"
            assert request.actor_id == "opponent"
            for index in range(3):
                if request.decision_type != "select_mortal_wound_model":
                    break
                request = choose(
                    current, request.options[0].option_id, result_id=f"dark-master:wound:{index}"
                )
            (applied,) = events(current, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
            assert applied["source_rule_id"] == army_rule.JULY_SOURCE_RULE_ID
            assert applied["player_id"] == "owner"
            assert applied["target_unit_instance_id"] == target_id
            d3 = applied["d3_result"]
            assert isinstance(d3, dict)
            amount = d3["value"]
            assert type(amount) is int
            assert 1 <= amount <= 3
            assert health(current, target_id) == before - amount
        else:
            assert events(current, "chaos_daemons_daemonic_terror_mortal_wounds_pending") == []
            assert events(current, "chaos_daemons_daemonic_terror_mortal_wounds_applied") == []
            assert health(current, target_id) == before
        assert request.decision_type == "submit_movement_proposal"
    assert restored.to_persistence_payload() == session.to_persistence_payload()
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="enemy-dark-master-resolved"))
        .run()
        .reproduced_exactly
    )
