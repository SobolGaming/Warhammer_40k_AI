from __future__ import annotations

from dataclasses import replace

from tests.factions.emperors_children.court_spectacle_v995 import PLAYERS, ROSTER, october_catalog
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import EnhancementAssignment, muster_army
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.list_validation import DetachmentSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage
from warhammer40k_core.engine.placement import create_deterministic_battlefield_scenario
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08,
    mfm_2026_10,
)

FACTION_ID = "emperors-children"
MERCURIAL = "mercurial-host"
COTERIE = "coterie-of-the-conceited"
LAYOUT = "reconnaissance-vs-priority-assets-layout-2"

_ENHANCEMENT_IDS = {
    "steeped-in-suffering": "000009998002",
    "intoxicating-musk": "000009998003",
    "tactical-perfection": "000009998004",
    "loathsome-dexterity": "000009998005",
    "pledge-of-eternal-servitude": "000010014002",
    "pledge-of-dark-glory": "000010014003",
    "pledge-of-mortal-pain": "000010014004",
    "pledge-of-unholy-fortune": "000010014005",
}

_BARE_POINTS = {
    "flawless-blades-lucius": 190,
    "lord-exultant": 95,
    "daemon-prince-of-slaanesh": 165,
    "flawless-blades-2": 190,
    "flawless-blades-3": 190,
}


def _catalog(catalog: ArmyCatalog) -> ArmyCatalog:
    points = mfm_2026_10.source_package().faction_by_id(FACTION_ID)
    detachments = tuple(
        row for row in points.detachments if row.detachment_id in {MERCURIAL, COTERIE}
    )
    enhancements = tuple(
        EnhancementDefinition(
            enhancement_id=_ENHANCEMENT_IDS[row.enhancement_id],
            name=row.name,
            source_id=row.source_id,
            points=row.points,
            target_required_keywords=("CHARACTER",),
            target_required_faction_keywords=("EMPEROR'S CHILDREN",),
        )
        for detachment in detachments
        for row in detachment.enhancements
    )
    return replace(
        catalog,
        enhancements=(*catalog.enhancements, *enhancements),
        detachments=(
            *catalog.detachments,
            *(
                DetachmentDefinition(
                    detachment_id=row.detachment_id,
                    canonical_detachment_id=row.detachment_id,
                    name=row.name,
                    faction_id=FACTION_ID,
                    detachment_point_cost=row.detachment_point_cost,
                    force_disposition_ids=row.allowed_force_disposition_ids,
                    enhancement_ids=tuple(
                        _ENHANCEMENT_IDS[enhancement.enhancement_id]
                        for enhancement in row.enhancements
                    ),
                    source_ids=(row.source_id,),
                )
                for row in detachments
            ),
        ),
    )


def _roster(
    catalog: ArmyCatalog,
    detachment_id: str,
    force_disposition_id: str,
    assignments: tuple[tuple[str, str], ...],
    omitted_unit_ids: tuple[str, ...] = (),
) -> PlayerArmyList:
    base = load_player_army_list(ROSTER)
    enhancements = {entry.enhancement_id: entry for entry in catalog.enhancements}
    bearer_enhancement_ids = {bearer: _ENHANCEMENT_IDS[slug] for bearer, slug in assignments}
    units: list[PlayerArmyListUnit] = []
    selected: list[EnhancementAssignment] = []
    for row in base.units:
        selection = row.selection
        unit_id = selection.unit_selection_id
        if unit_id in omitted_unit_ids:
            continue
        points = _BARE_POINTS.get(unit_id, row.declared_points)
        if unit_id == "flawless-blades-3":
            (profile,) = selection.model_profile_selections
            selection = replace(
                selection, model_profile_selections=(replace(profile, model_count=6),)
            )
        if unit_id in bearer_enhancement_ids:
            enhancement = enhancements[bearer_enhancement_ids[unit_id]]
            assert enhancement.points is not None
            points += enhancement.points
            (bearer_profile,) = selection.model_profile_selections
            selected.append(
                EnhancementAssignment(
                    enhancement_id=enhancement.enhancement_id,
                    target_unit_selection_id=unit_id,
                    model_profile_id=bearer_profile.model_profile_id,
                    model_index=1,
                    source_id=enhancement.source_id,
                )
            )
        units.append(replace(row, selection=selection, declared_points=points))
    return replace(
        base,
        army_list_id=f"{detachment_id}-strike-force-v995",
        name=f"{detachment_id} v995 Strike Force",
        detachment_selection=DetachmentSelection(
            faction_id=FACTION_ID,
            detachment_ids=(detachment_id,),
            enhancement_ids=tuple(assignment.enhancement_id for assignment in selected),
        ),
        force_disposition_id=force_disposition_id,
        declared_total_points=sum(row.declared_points for row in units),
        units=tuple(units),
        enhancement_assignments=tuple(selected),
    )


def mercurial_coterie_config(
    *,
    mercurial_assignments: tuple[tuple[str, str], ...] = (
        ("lord-exultant", "loathsome-dexterity"),
        ("lord-kakophonist-1", "tactical-perfection"),
    ),
    mercurial_omitted_unit_ids: tuple[str, ...] = (),
    coterie_assignments: tuple[tuple[str, str], ...] = (
        ("lord-kakophonist-1", "pledge-of-dark-glory"),
    ),
    coterie_omitted_unit_ids: tuple[str, ...] = (),
) -> GameConfig:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    catalog = _catalog(october_catalog(package.army_catalog))
    rosters = (
        _roster(
            catalog,
            MERCURIAL,
            "reconnaissance",
            mercurial_assignments,
            omitted_unit_ids=mercurial_omitted_unit_ids,
        ),
        _roster(
            catalog,
            COTERIE,
            "priority-assets",
            coterie_assignments,
            omitted_unit_ids=coterie_omitted_unit_ids,
        ),
    )
    mission = MissionSetup.from_mission_pack(
        mission_pack=warhammer_event_companion_2026_07_mission_pack(),
        mission_pool_entry_id=f"mission-{LAYOUT}",
        terrain_layout_id=LAYOUT,
        attacker_player_id=PLAYERS[0],
        defender_player_id=PLAYERS[1],
        attacker_force_disposition_id=rosters[0].force_disposition_id,
        defender_force_disposition_id=rosters[1].force_disposition_id,
    )
    return GameConfig(
        game_id="mercurial-coterie-strike-force-v995",
        private_rng_seed="c7" * 32,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=f"wave2-{player[-1]}",
                player_id=player,
            )
            for player, roster in zip(PLAYERS, rosters, strict=True)
        ),
        player_ids=PLAYERS,
        turn_order=PLAYERS,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=package.model_geometries,
        mission_setup=mission,
    )


def phase_fixture(
    config: GameConfig,
    *,
    phase: BattlePhase,
    player_id: str,
    private_rng_seed: str = "12" * 32,
    with_mission: bool = False,
) -> tuple[GameState, RuntimeContentBundle, RulesetDescriptor]:
    assert config.army_catalog is not None
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    runtime = build_runtime_content_bundle_for_armies(config=config, armies=armies)
    descriptor = (
        config.ruleset_descriptor if with_mission else RulesetDescriptor.warhammer_40000_eleventh()
    )
    state = GameState.from_config(
        replace(
            config,
            mission_setup=config.mission_setup if with_mission else None,
            ruleset_descriptor=descriptor,
            private_rng_seed=private_rng_seed,
        )
    )
    for army in armies:
        state.record_army_definition(army)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = player_id
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    battlefield = create_deterministic_battlefield_scenario(
        battlefield_id="queue8-phase-test", armies=armies
    ).battlefield_state
    if state.mission_setup is not None:
        mission = state.mission_setup
        battlefield = replace(
            battlefield,
            battlefield_width_inches=mission.battlefield_width_inches,
            battlefield_depth_inches=mission.battlefield_depth_inches,
            terrain_features=mission.terrain_features,
        )
    state.battlefield_state = battlefield
    return state, runtime, descriptor
