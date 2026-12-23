"""Stock December Slimux and Beast of Nurgle formations."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_game import december_config
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection


def slimux_config(
    *, attached: bool, gnarlmaw: bool = False, opposed_casters: bool = False
) -> GameConfig:
    base = december_config()
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    package = ours.points_source_package_id
    assert package is not None
    assert theirs.points_source_package_id == package
    roster = [("horticulous-slimux", "000001466"), ("beasts-of-nurgle", "000001134")]
    if gnarlmaw:
        roster.append(("feculent-gnarlmaw", "000001470"))
    if opposed_casters:
        roster.append(("changecaster", "000001462"))
    ours = replace(
        ours,
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
        attachment_declarations=(AttachmentDeclaration("horticulous-slimux", "beasts-of-nurgle"),)
        if attached
        else (),
        unit_selections=tuple(
            UnitMusterSelection(
                unit_selection_id=key,
                datasheet_id=sheet,
                model_profile_selections=(ModelProfileSelection(f"{sheet}:{key}", 1),),
            )
            for key, sheet in roster
        ),
        warlord_selection=replace(
            ours.warlord_selection,
            unit_selection_id="horticulous-slimux",
            model_profile_id="000001466:horticulous-slimux",
        ),
    )
    theirs = replace(
        theirs,
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
        unit_selections=tuple(
            u for u in theirs.unit_selections if u.unit_selection_id == "belakor"
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
        detachment_selection=replace(theirs.detachment_selection, enhancement_ids=()),
    )
    if opposed_casters:
        theirs = replace(
            theirs,
            unit_selections=(
                *theirs.unit_selections,
                UnitMusterSelection(
                    unit_selection_id="enemy",
                    datasheet_id="000001462",
                    model_profile_selections=(ModelProfileSelection("000001462:changecaster", 1),),
                ),
            ),
        )
    requests: list[ArmyMusterRequest] = []
    for request in (ours, theirs):
        points = calculate_mfm_army_points(catalog=base.army_catalog, request=request)
        if gnarlmaw and request is ours:
            (fort,) = (line for line in points.unit_lines if line.datasheet_id == "000001470")
            assert fort.total_points == 100
        requests.append(
            replace(
                request,
                points_source_package_id=package,
                unit_points=points.roster_unit_point_values(),
            )
        )
    return replace(base, army_muster_requests=tuple(requests))
