"""Native single-detachment rosters using December MFM and the v1008 overlay."""

from dataclasses import replace

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import EnhancementAssignment
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    ec_additional_v1008 as additional,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as december
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.ec_detachments_v1008 import (
    detachment_catalog,
)

FACTION = "emperors-children"
BRUTES = "elegant-brutes"
HOST = "frenzied-host"
PLAYERS = ("player-a", "player-b")
LAYOUT = "take-and-hold-vs-reconnaissance-layout-1"


def _bare_units(base: PlayerArmyList, catalog: ArmyCatalog) -> dict[str, PlayerArmyListUnit]:
    units = {u.selection.unit_selection_id: u for u in base.units}
    costs = {e.enhancement_id: e.points for e in catalog.enhancements}
    for assignment in base.enhancement_assignments:
        key = assignment.target_unit_selection_id
        cost = costs[assignment.enhancement_id]
        assert cost is not None
        units[key] = replace(units[key], declared_points=units[key].declared_points - cost)
    assert sum(u.declared_points for u in units.values()) == 1915
    return units


def _candidate(
    base: PlayerArmyList,
    catalog: ArmyCatalog,
    detachment_id: str,
    disposition: str,
    units: dict[str, PlayerArmyListUnit],
    attachments: tuple[AttachmentDeclaration, ...],
    choices: tuple[tuple[str, str], ...],
) -> PlayerArmyList:
    entries = {e.enhancement_id: e for e in catalog.enhancements}
    assignments: list[EnhancementAssignment] = []
    for target, key in choices:
        entry = entries[key]
        assert entry.points is not None
        unit = units[target]
        units[target] = replace(unit, declared_points=unit.declared_points + entry.points)
        assignments.append(
            EnhancementAssignment(
                enhancement_id=key,
                source_id=entry.source_id,
                target_unit_selection_id=target,
                model_profile_id=unit.selection.model_profile_selections[0].model_profile_id,
                model_index=1,
            )
        )
    assert base.warlord_selection is not None
    return replace(
        base,
        army_list_id=f"{detachment_id}-december-{choices[0][1] if choices else 'base'}",
        name=f"{detachment_id} December muster control",
        detachment_selection=DetachmentSelection(
            faction_id=FACTION,
            detachment_ids=(detachment_id,),
            enhancement_ids=tuple(a.enhancement_id for a in assignments),
        ),
        force_disposition_id=disposition,
        declared_total_points=sum(u.declared_points for u in units.values()),
        units=tuple(units.values()),
        attachment_declarations=attachments,
        enhancement_assignments=tuple(assignments),
        warlord_selection=replace(
            base.warlord_selection, source_id=f"player-army-list:{detachment_id}:warlord"
        ),
    )


def elegant_brutes(base: PlayerArmyList, catalog: ArmyCatalog) -> PlayerArmyList:
    units = _bare_units(base, catalog)
    del units["flawless-blades-2"], units["lord-kakophonist-2"]
    # One enhancement per attached squad. The second squad carries the upgrade.
    for key in ("terminators-1", "terminators-2"):
        units[key] = PlayerArmyListUnit(
            selection=UnitMusterSelection(
                unit_selection_id=key,
                datasheet_id="000004081",
                model_profile_selections=(
                    ModelProfileSelection("000004081:chaos-terminators", 4),
                    ModelProfileSelection("000004081:terminator-champion", 1),
                ),
            ),
            declared_points=155,
        )
    attachments = tuple(
        replace(a, bodyguard_unit_selection_id="terminators-1")
        if a.source_unit_selection_id == "lord-kakophonist-1"
        else a
        for a in base.attachment_declarations
        if a.source_unit_selection_id in units
    )
    return _candidate(
        base,
        catalog,
        BRUTES,
        "take-and-hold",
        units,
        attachments,
        (
            ("lord-kakophonist-1", "cacophonic-accompaniment"),
            ("terminators-2", "frenzied-ferocity"),
        ),
    )


def frenzied_host(base: PlayerArmyList, catalog: ArmyCatalog, enhancement: str) -> PlayerArmyList:
    units = _bare_units(base, catalog)
    del units["maulerfiend"]
    for original in ("lord-exultant", "infractors"):
        unit = units[original]
        key = f"{original}-2"
        units[key] = replace(unit, selection=replace(unit.selection, unit_selection_id=key))
    attachments = (
        *base.attachment_declarations,
        AttachmentDeclaration("lord-exultant-2", "infractors-2"),
    )
    return _candidate(
        base,
        catalog,
        HOST,
        "reconnaissance",
        units,
        attachments,
        (("lord-exultant-2", enhancement),),
    )


def muster_config(host_enhancement: str = "euphoric-crown", *, layout: str = LAYOUT) -> GameConfig:
    base_catalog, geometries = december.roster_catalog("court-of-slaughter")
    catalog = detachment_catalog(base_catalog)
    base = player_army_list_from_json_bytes(december.roster_bytes("court-of-slaughter"))
    rosters = (elegant_brutes(base, catalog), frenzied_host(base, catalog, host_enhancement))
    return _mission_config(layout, catalog, geometries, rosters, host_enhancement)


RAPID_LAYOUT = "disruption-vs-disruption-layout-2"
PEERLESS_LAYOUT = "priority-assets-vs-priority-assets-layout-1"


def paired_config(
    layout: str = "disruption-vs-priority-assets-layout-1",
    *,
    peerless_enhancement: str = "distortion",
) -> GameConfig:
    base_catalog, geometries = december.roster_catalog("court-of-slaughter")
    catalog = additional.detachment_catalog(base_catalog)
    base = player_army_list_from_json_bytes(december.roster_bytes("court-of-slaughter"))
    rosters = (
        _candidate(
            base,
            catalog,
            additional.RAPID,
            "disruption",
            _bare_units(base, catalog),
            base.attachment_declarations,
            (),
        ),
        _candidate(
            base,
            catalog,
            additional.PEERLESS,
            "priority-assets",
            _bare_units(base, catalog),
            base.attachment_declarations,
            (("lord-exultant", peerless_enhancement),),
        ),
    )
    rapid, peerless = rosters
    if layout == RAPID_LAYOUT:
        rosters = (rapid, rapid)
    elif layout == PEERLESS_LAYOUT:
        rosters = (peerless, peerless)
    return _mission_config(layout, catalog, geometries, rosters, "rapid-peerless")


def _mission_config(
    layout: str,
    catalog: ArmyCatalog,
    geometries: tuple[ModelGeometryCatalogRecord, ...],
    rosters: tuple[PlayerArmyList, PlayerArmyList],
    label: str,
) -> GameConfig:
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{layout}",
        attacker_player_id=PLAYERS[0],
        defender_player_id=PLAYERS[1],
        attacker_force_disposition_id=rosters[0].force_disposition_id,
        defender_force_disposition_id=rosters[1].force_disposition_id,
    )
    return GameConfig(
        game_id=f"december-ec-muster-{label}-{layout}",
        private_rng_seed="c7" * 32,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_list=roster,
                army_id=f"ec-{player[-1]}",
                player_id=player,
            )
            for player, roster in zip(PLAYERS, rosters, strict=True)
        ),
        player_ids=PLAYERS,
        turn_order=PLAYERS,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=geometries,
        mission_setup=mission,
    )


def rapid_transport_config(
    *, focused: bool = False, cargo: tuple[str, ...] = ("tormentors",)
) -> GameConfig:
    """Dedicated Rapid mirror with a single same-kit launcher Rhino per side."""
    from warhammer40k_core.engine.army_mustering import (
        DedicatedTransportCapacityProfile,
        DedicatedTransportManifest,
    )
    from warhammer40k_core.engine.wargear_selections import WargearSelection
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_rhino_v1008 as rhino

    base_catalog, geometries = december.roster_catalog("court-of-slaughter")
    catalog = additional.detachment_catalog(base_catalog)
    base = player_army_list_from_json_bytes(december.roster_bytes("court-of-slaughter"))
    units = _bare_units(base, catalog)
    units["chaos-rhino"] = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id="chaos-rhino",
            datasheet_id=rhino.RHINO,
            model_profile_selections=(ModelProfileSelection(rhino.MODEL, 1),),
            wargear_selections=(
                WargearSelection(
                    option_id=f"{rhino.RHINO}:equipment-choice:option-1",
                    model_profile_id=rhino.MODEL,
                    wargear_ids=(f"{rhino.RHINO}:combi-weapon",),
                ),
                WargearSelection(
                    option_id=f"{rhino.RHINO}:havoc-launcher:option-2",
                    model_profile_id=rhino.MODEL,
                    wargear_ids=(f"{rhino.RHINO}:havoc-launcher",),
                ),
            ),
        ),
        declared_points=75,
    )
    manifest = DedicatedTransportManifest(
        transport_unit_selection_id="chaos-rhino",
        embarked_unit_selection_ids=cargo,
        capacity_profile=DedicatedTransportCapacityProfile(
            transport_datasheet_id=rhino.RHINO,
            max_model_count=12,
            required_keywords=("INFANTRY", "EMPEROR'S CHILDREN"),
            excluded_keywords=("TERMINATOR", "FLAWLESS BLADE", "FLAWLESS BLADES"),
            source_id=rhino.SOURCE,
        ),
        source_id="player-army-list:rapid-evisceration:starting-transport",
    )
    if focused:
        units = {k: units[k] for k in ("fulgrim", "chaos-rhino", "tormentors", "maulerfiend")}
    roster = replace(
        _candidate(
            base,
            catalog,
            additional.RAPID,
            "disruption",
            units,
            () if focused else base.attachment_declarations,
            (),
        ),
        dedicated_transport_manifests=(manifest,),
    )
    if not focused:
        assert roster.declared_total_points == 1990
    return _mission_config(RAPID_LAYOUT, catalog, geometries, (roster, roster), "rapid-transport")


def unholy_fortune_config() -> GameConfig:
    """One December Coterie bearer with its actual attached bodyguard and a Peerless Prince."""
    from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
    from warhammer40k_core.engine.army_mustering import WarlordSelection

    base_catalog, geometry = december.roster_catalog("court-of-slaughter")
    catalog = additional.detachment_catalog(base_catalog)
    base = player_army_list_from_json_bytes(december.roster_bytes("court-of-slaughter"))
    faction = december.source_package().faction_by_id(FACTION)
    (det,) = (d for d in faction.detachments if d.detachment_id == "coterie-of-the-conceited")
    (pledge,) = (e for e in det.enhancements if e.enhancement_id == "pledge-of-unholy-fortune")
    assert pledge.points == 30
    # The registered runtime uses the stable rule ID. Pricing and assignment retain the MFM source.
    enhancement = EnhancementDefinition(
        enhancement_id="000010014005",
        name=pledge.name,
        points=pledge.points,
        source_id=pledge.source_id,
        target_required_faction_keywords=("EMPEROR'S CHILDREN",),
    )
    detachment = DetachmentDefinition(
        detachment_id=det.detachment_id,
        canonical_detachment_id=det.detachment_id,
        name=det.name,
        faction_id=FACTION,
        detachment_point_cost=det.detachment_point_cost,
        force_disposition_ids=det.allowed_force_disposition_ids,
        source_ids=(det.source_id,),
        enhancement_ids=(enhancement.enhancement_id,),
    )
    catalog = replace(
        catalog,
        catalog_id="december-ec-unholy-fortune",
        detachments=(*catalog.detachments, detachment),
        enhancements=(*catalog.enhancements, enhancement),
    )
    bare = _bare_units(base, catalog)
    lord, guard, prince = "lord-kakophonist-1", "noise-marines-1", "daemon-prince-of-slaanesh"
    (pair,) = (a for a in base.attachment_declarations if a.source_unit_selection_id == lord)
    assert pair.bodyguard_unit_selection_id == guard

    def roster(detachment_id: str, leader: str, *, attached: bool) -> PlayerArmyList:
        profile = bare[leader].selection.model_profile_selections[0]
        return _candidate(
            replace(
                base,
                warlord_selection=WarlordSelection(
                    profile.model_profile_id, 1, leader, f"player-army-list:{detachment_id}:warlord"
                ),
            ),
            catalog,
            detachment_id,
            "priority-assets",
            {k: bare[k] for k in ((lord, guard) if attached else (prince,))},
            (pair,) if attached else (),
            ((lord, enhancement.enhancement_id),) if attached else (),
        )

    rosters = (
        roster(detachment.detachment_id, lord, attached=True),
        roster(additional.PEERLESS, prince, attached=False),
    )
    return _mission_config(PEERLESS_LAYOUT, catalog, geometry, rosters, "pledge")
