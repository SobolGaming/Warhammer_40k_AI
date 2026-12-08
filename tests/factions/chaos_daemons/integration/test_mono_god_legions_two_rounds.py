"""Strict October Strike Force rosters for the mono-god Daemons smoke matchups."""

from dataclasses import dataclass

import pytest

from tests.deployment_submission_helpers import deployment_proposal_for_request
from tests.support.daemons_v995_native_smoke import assert_completed_phases
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
    muster_army,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.deployment import (
    SUBMIT_DEPLOYMENT_PLACEMENT_DECISION_TYPE,
    DeploymentPlacementRequest,
    resolve_deployment_placement,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    MusteringOptionSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListProvenance,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_rosters_2026_09 as roster_catalog,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10

_PRINCE = "000001149"
_WINGED_PRINCE = "000002758"
_SOUL_GRINDER = "000001151"
_ALLEGIANCE = (_PRINCE, _WINGED_PRINCE, _SOUL_GRINDER)


@dataclass(frozen=True)
class Squadron:
    name: str
    datasheet_id: str
    profiles: tuple[tuple[str, int], ...]
    occurrence_points: tuple[int, ...]


@dataclass(frozen=True)
class Legion:
    detachment_id: str
    god_keyword: str
    disposition: str
    squadrons: tuple[Squadron, ...]
    enhancements: tuple[tuple[str, str], ...] = ()


def _single(name: str, datasheet_id: str, model_label: str, *points: int) -> Squadron:
    return Squadron(name, datasheet_id, ((f"{datasheet_id}:{model_label}", 1),), points)


def _princes(*points: int) -> Squadron:
    return _single("prince", _PRINCE, "daemon-prince-of-chaos", *points)


def _winged_princes(*points: int) -> Squadron:
    return _single("winged-prince", _WINGED_PRINCE, "daemon-prince-of-chaos-with-wings", *points)


def _grinders(*points: int) -> Squadron:
    return _single("soul-grinder", _SOUL_GRINDER, "soul-grinder", *points)


_EXCESS = Legion(
    source.LEGION_OF_EXCESS,
    "SLAANESH",
    "priority-assets",
    (
        _single("shalaxi", "000001648", "shalaxi-helbane-epic-hero", 315),
        Squadron(
            "seekers",
            "000001145",
            (("000001145:heartseeker", 1), ("000001145:seekers", 4)),
            (85, 85, 85),
        ),
        _princes(165, 165, 165),
        _winged_princes(190, 190),
        _grinders(180, 180, 195),
    ),
)
_PLAGUE = Legion(
    source.PLAGUE_LEGION,
    "NURGLE",
    "take-and-hold",
    (
        _single("rotigus", "000001465", "rotigus-epic-hero", 280),
        Squadron(
            "plaguebearers",
            "000001132",
            (("000001132:plagueridden", 1), ("000001132:plaguebearers", 9)),
            (115,),
        ),
        Squadron("nurglings", "000001133", (("000001133:nurgling-swarms", 6),), (90, 90)),
        _princes(165, 165, 165),
        _winged_princes(190, 190, 190),
        _grinders(180, 180),
    ),
)
_SCINTILLATING = Legion(
    source.SCINTILLATING_LEGION,
    "TZEENTCH",
    "priority-assets",
    (
        _single("kairos", "000001117", "kairos-fateweaver-epic-hero", 305),
        _single("lord-of-change", "000001120", "lord-of-change", 320, 320, 340),
        _princes(165, 165, 165),
        _grinders(180),
    ),
    (
        ("lord-of-change-1", source.INESCAPABLE_EYE_ENHANCEMENT_ID),
        ("lord-of-change-2", source.NEVERBLADE_ENHANCEMENT_ID),
    ),
)
_LEGIONS = (_EXCESS, _PLAGUE, _SCINTILLATING)


def _muster_request(legion: Legion, player_id: str) -> ArmyMusterRequest:
    catalog = roster_catalog.catalog_package().army_catalog
    points = mfm_2026_10.source_package()
    selected_enhancements = dict(legion.enhancements)
    definitions = {row.enhancement_id: row for row in catalog.enhancements}
    units: list[PlayerArmyListUnit] = []
    enhancements: list[EnhancementAssignment] = []
    for squadron in legion.squadrons:
        for ordinal, cost in enumerate(squadron.occurrence_points, start=1):
            selection_id = f"{squadron.name}-{ordinal}"
            unit = UnitMusterSelection(
                unit_selection_id=selection_id,
                datasheet_id=squadron.datasheet_id,
                model_profile_selections=tuple(
                    ModelProfileSelection(profile_id, number)
                    for profile_id, number in squadron.profiles
                ),
                mustering_option_selections=(
                    MusteringOptionSelection(
                        f"{squadron.datasheet_id}:daemonic-allegiance:{legion.god_keyword.lower()}"
                    ),
                )
                if squadron.datasheet_id in _ALLEGIANCE
                else (),
            )
            if selection_id in selected_enhancements:
                enhancement = definitions[selected_enhancements[selection_id]]
                enhancements.append(
                    EnhancementAssignment(
                        enhancement_id=enhancement.enhancement_id,
                        target_unit_selection_id=selection_id,
                        model_profile_id=squadron.profiles[0][0],
                        model_index=1,
                        source_id=enhancement.source_id,
                    )
                )
                assert enhancement.points is not None
                cost += enhancement.points
            units.append(PlayerArmyListUnit(unit, cost))
    leader = units[0].selection
    army_list = PlayerArmyList(
        army_list_id=legion.detachment_id,
        name=legion.detachment_id,
        faction_id="chaos-daemons",
        detachment_selection=DetachmentSelection(
            faction_id="chaos-daemons",
            detachment_ids=(legion.detachment_id,),
            enhancement_ids=tuple(assignment.enhancement_id for assignment in enhancements),
        ),
        force_disposition_id=legion.disposition,
        battle_size=BattleSize.STRIKE_FORCE,
        declared_total_points=2000,
        units=tuple(units),
        enhancement_assignments=tuple(enhancements),
        warlord_selection=WarlordSelection(
            unit_selection_id=leader.unit_selection_id,
            model_profile_id=leader.model_profile_selections[0].model_profile_id,
            model_index=1,
            source_id=f"player-army-list:{legion.detachment_id}:warlord",
        ),
        provenance=PlayerArmyListProvenance(
            source_format="source-reviewed-mono-god-test-roster",
            app_version="v995",
            data_version="v995",
            points_source_package_id=points.source_package_id,
        ),
    )
    return army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=army_list,
        points_source_package=points,
        army_id=f"{legion.detachment_id}-{player_id}",
        player_id=player_id,
    )


@pytest.mark.parametrize("legion", _LEGIONS, ids=[row.detachment_id for row in _LEGIONS])
def test_mono_god_legion_musters_exactly_2000_points(legion: Legion) -> None:
    package = roster_catalog.catalog_package()
    request = _muster_request(legion, "player-a")
    assert request.roster_legality_required
    army = muster_army(
        catalog=package.army_catalog, request=request, model_geometries=package.model_geometries
    )
    assert army.detachment_selection.detachment_ids == (legion.detachment_id,)
    (detachment,) = (
        row for row in package.army_catalog.detachments if row.detachment_id == legion.detachment_id
    )
    assert detachment.detachment_point_cost == 2
    assert all(legion.god_keyword in unit.keywords for unit in army.units)


def _start_matchup(attacker: Legion, defender: Legion) -> LocalGameSession:
    package = roster_catalog.catalog_package()
    players = ("player-a", "player-b")
    layout = f"{attacker.disposition}-vs-{defender.disposition}-layout-1"
    session = LocalGameSession()
    session.start(
        GameConfig(
            game_id=f"mono-god-{attacker.detachment_id}-vs-{defender.detachment_id}",
            private_rng_seed="a5" * 32,
            ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                descriptor_version="chaos-daemons-mono-god-october-2026"
            ),
            army_catalog=package.army_catalog,
            army_muster_requests=tuple(
                _muster_request(legion, player)
                for legion, player in zip((attacker, defender), players, strict=True)
            ),
            player_ids=players,
            turn_order=players,
            fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
            model_geometries=package.model_geometries,
            mission_setup=MissionSetup.from_mission_pack(
                mission_pack=warhammer_event_companion_2026_07_mission_pack(),
                mission_pool_entry_id=f"mission-{layout}",
                terrain_layout_id=layout,
                attacker_player_id=players[0],
                attacker_force_disposition_id=attacker.disposition,
                defender_player_id=players[1],
                defender_force_disposition_id=defender.disposition,
            ),
        )
    )
    return session


# Each tuple specifies the first model's table coordinates and the formation width.
# The formations spread the Stealth auras across the retained October layouts.
_DEPLOYMENT_ANCHORS = {
    ("take-and-hold-vs-priority-assets-layout-1", "player-a"): {
        "nurglings-1": (8, 50, 2),
        "nurglings-2": (13, 45, 3),
        "plaguebearers-1": (1, 46, 3),
        "prince-1": (2, 34, 3),
        "prince-2": (11, 58, 3),
        "prince-3": (38, 58, 3),
        "rotigus-1": (9, 46, 3),
        "soul-grinder-1": (4, 42, 3),
        "soul-grinder-2": (4, 55, 3),
        "winged-prince-1": (2, 37, 3),
        "winged-prince-2": (8, 38, 3),
        "winged-prince-3": (8, 58, 3),
    },
    ("take-and-hold-vs-priority-assets-layout-1", "player-b"): {
        "prince-1": (7, 2, 3),
        "prince-2": (34, 2, 3),
        "prince-3": (41, 25, 3),
        "seekers-1": (24, 6, 2),
        "seekers-2": (25, 2, 3),
        "seekers-3": (34, 5, 3),
        "shalaxi-1": (27, 14, 3),
        "soul-grinder-1": (13, 4, 3),
        "soul-grinder-2": (20, 4, 3),
        "soul-grinder-3": (33, 15, 3),
        "winged-prince-1": (31, 4, 3),
        "winged-prince-2": (34, 9, 3),
    },
    ("priority-assets-vs-priority-assets-layout-1", "player-a"): {
        "kairos-1": (3, 6, 3),
        "lord-of-change-1": (3, 11, 3),
        "lord-of-change-2": (3, 26, 3),
        "lord-of-change-3": (3, 35, 3),
        "prince-1": (2, 31, 3),
        "prince-2": (4, 2, 3),
        "prince-3": (11, 58, 3),
        "soul-grinder-1": (4, 20, 3),
    },
    ("priority-assets-vs-priority-assets-layout-1", "player-b"): {
        "prince-1": (33, 3, 3),
        "prince-2": (38, 58, 3),
        "prince-3": (42, 30, 3),
        "seekers-1": (32, 5, 2),
        "seekers-2": (32, 10, 1),
        "seekers-3": (38, 34, 2),
        "shalaxi-1": (39, 40, 3),
        "soul-grinder-1": (37, 19, 3),
        "soul-grinder-2": (40, 10, 3),
        "soul-grinder-3": (40, 25, 3),
        "winged-prince-1": (32, 19, 3),
        "winged-prince-2": (35, 28, 3),
    },
}


def _deploy_unit(session: LocalGameSession, request: DecisionRequest) -> None:
    state = session.lifecycle.state
    assert state is not None
    context = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
    anchors = _DEPLOYMENT_ANCHORS[context.mission_setup.terrain_layout_id, context.player_id]
    unit_selection_id = context.unit_instance_id.split(":", 1)[1]
    x, y, columns = anchors[unit_selection_id]
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
    facing = Pose.at(0, 0).facing
    bases = tuple(model.geometry.base_shape() for model in unit.own_models)
    x_spacing = max(base.radius_at_angle(0, facing) for base in bases) * 2 + 0.15
    y_spacing = max(base.radius_at_angle(90, facing) for base in bases) * 2 + 0.15

    def pose_factory(index: int, _player: str, _model: str) -> Pose:
        row, column = divmod(index, columns)
        return Pose.at(x + column * x_spacing, y + row * y_spacing)

    proposal = deployment_proposal_for_request(
        session.lifecycle, request=request, pose_factory=pose_factory
    )
    resolution = resolve_deployment_placement(
        state=state,
        ruleset_descriptor=session.lifecycle.config.ruleset_descriptor,
        request=context,
        proposal=proposal,
    )
    assert resolution.is_valid, (context.unit_instance_id, resolution.violations)
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        payload=validate_json_value(proposal.to_payload()),
        result_id=f"{request.request_id}:strict-deployment",
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status


_PHASE_CHOICES = {
    "select_secondary_missions": "fixed:assassination:bring_it_down",
    "select_reserve_declaration": "complete_reserve_declarations",
    "select_prebattle_action": "complete_prebattle_actions",
    "select_movement_action": "remain_stationary",
    "select_shooting_unit": "complete_shooting_phase",
    "select_charging_unit": "complete_charge_phase",
    "resolve_reaction_window": "decline",
    "use_stratagem": "decline_stratagem_window",
}


@pytest.mark.parametrize(
    ("attacker", "defender"),
    [(_PLAGUE, _EXCESS), (_SCINTILLATING, _EXCESS)],
    ids=["plague-vs-excess", "scintillating-vs-excess"],
)
def test_mono_god_legions_play_two_rounds_on_official_layout(
    attacker: Legion, defender: Legion
) -> None:
    session = _start_matchup(attacker, defender)
    for _ in range(350):
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.battle_round == 3:
            assert state.stage is GameLifecycleStage.BATTLE
            assert_completed_phases(session)
            return

        request = status.decision_request
        assert request is not None, status
        if request.decision_type == SUBMIT_DEPLOYMENT_PLACEMENT_DECISION_TYPE:
            _deploy_unit(session, request)
            continue
        result_id = f"{request.request_id}:strict-battle"
        if request.decision_type == "submit_stratagem_target_proposal":
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                payload=stratagem_decline_payload(),
                result_id=result_id,
            )
        else:
            assert not request.is_parameterized_submission_request(), request
            option = _PHASE_CHOICES.get(request.decision_type, request.options[0].option_id)
            if (
                request.decision_type == "select_catalog_any_phase_once_per_battle_ability"
                and isinstance(request.payload, dict)
                and request.payload.get("ability_id") == "000001149:unholy-vigour"
            ):
                (option,) = (
                    row.option_id for row in request.options if row.option_id.endswith(":use")
                )
            assert option in {row.option_id for row in request.options}, (request, option)
            status = session.submit_option(
                request_id=request.request_id, option_id=option, result_id=result_id
            )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    pytest.fail("No round-three boundary after 350 legal decisions")
