"""December Daemons muster shared by psychic attack scenarios."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_game import december_config
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    swallow_energy,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection


def epitome_daemonettes_config(*, attached: bool) -> GameConfig:
    base = december_config()
    catalog = base.army_catalog
    assert catalog is not None
    ours, theirs = base.army_muster_requests
    assert ours.warlord_selection is not None
    assert theirs.warlord_selection is not None
    package_id = ours.points_source_package_id
    assert package_id is not None
    assert theirs.points_source_package_id == package_id
    ours = replace(
        ours,
        unit_selections=(
            UnitMusterSelection(
                unit_selection_id="epitome",
                datasheet_id=swallow_energy.DATASHEET,
                model_profile_selections=(ModelProfileSelection(swallow_energy.MODEL_PROFILE, 1),),
            ),
            UnitMusterSelection(
                unit_selection_id="daemonettes",
                datasheet_id="000001142",
                model_profile_selections=(
                    ModelProfileSelection("000001142:alluress", 1),
                    ModelProfileSelection("000001142:daemonettes", 9),
                ),
            ),
        ),
        warlord_selection=replace(
            ours.warlord_selection,
            unit_selection_id="epitome",
            model_profile_id=swallow_energy.MODEL_PROFILE,
        ),
        attachment_declarations=(AttachmentDeclaration("epitome", "daemonettes"),)
        if attached
        else (),
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
        enhancement_assignments=(),
        detachment_selection=replace(ours.detachment_selection, enhancement_ids=()),
    )
    theirs = replace(
        theirs,
        unit_selections=tuple(
            s for s in theirs.unit_selections if s.unit_selection_id == "belakor"
        ),
        attachment_declarations=(),
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
        enhancement_assignments=(),
        detachment_selection=replace(theirs.detachment_selection, enhancement_ids=()),
    )
    return replace(
        base,
        private_rng_seed="01" * 32,
        army_muster_requests=tuple(
            replace(
                request,
                points_source_package_id=package_id,
                unit_points=calculate_mfm_army_points(
                    catalog=catalog, request=request
                ).roster_unit_point_values(),
                enhancement_point_values=(),
            )
            for request in (ours, theirs)
        ),
    )
