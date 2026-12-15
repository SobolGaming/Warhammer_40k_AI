"""Current MFM Cult assignments on the provisional foot Prince used by test_december_prince."""

from dataclasses import replace

import pytest
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    SETUP,
    assert_exact_replay,
    config_for_cult,
    cult_deployment_pose,
)
from tests.factions.world_eaters.unit.vessels_enhancements_scenarios import (
    FOOT,
    build_prince_rows,
    build_v995_roster,
    build_vessels_package,
)
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import catalog_with_mfm_points
from warhammer40k_core.engine.enhancement_effects import restore_mustered_enhancement_grants
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    reactions,
    rule,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)


def _prince_pose(index: int, player: str, model: str) -> Pose:
    if FOOT in model:
        return Pose.at(16.8, 56.56) if player == "player-a" else Pose.at(27.2, 3.44)
    return cult_deployment_pose(index, player, model, forward=False)


def _choose_idol(session: LocalGameSession) -> None:
    choices = ContinuationChoices()
    for _ in range(26):
        request = pending_request(session)
        family = request.decision_type
        result_id = f"prince:{request.request_id}"
        if family == "submit_deployment_placement":
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=request, pose_factory=_prince_pose
                ),
            )
        else:
            if family in ("select_deployment_unit", "resolve_sequencing_order"):
                option = request.options[0].option_id
            elif family in SETUP:
                option = SETUP[family]
            elif family == "select_faction_rule_command_phase_start_option":
                assert request.actor_id == "player-a"
                option = f"{rule.HOOK}:{cult.RAGE}"
            else:
                option = choices.choose_option(request=request)
            status = session.submit_option(
                request_id=request.request_id, result_id=result_id, option_id=option
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
        if family == "select_faction_rule_command_phase_start_option":
            return
    pytest.fail("No opening Idol window for the Chosen bearer.")


def test_cult_prince_uses_december_price_grants_and_bearer_restrictions() -> None:
    # Reuse the existing provisional sculpt and profiles only. Reprice both armies below.
    old = build_v995_roster()
    rows = build_prince_rows(old)
    package = build_vessels_package(old, rows)
    bindings = december.bindings_from_source_package(prices.faction_package())
    bound = bindings.bind_catalog(package.army_catalog)
    prince = bound.datasheet_by_id(FOOT)
    config = config_for_cult()
    base = config.army_catalog
    assert base is not None
    catalog = catalog_with_mfm_points(
        catalog=replace(
            base,
            datasheets=(*base.datasheets, prince),
            wargear=(
                *base.wargear,
                *(w for w in bound.wargear if w.wargear_id.startswith(FOOT + ":")),
            ),
            detachments=tuple(
                replace(d, unit_datasheet_ids=(*d.unit_datasheet_ids, FOOT))
                if d.detachment_id == cult.DETACHMENT
                else d
                for d in base.detachments
            ),
        ),
        faction_id=cult.FACTION,
        source_package=prices.source_package(),
    )
    (leader,) = (u for u in rows if u.selection.datasheet_id == FOOT)
    (profile,) = leader.selection.model_profile_selections
    (geometry,) = (
        g for g in package.model_geometries if g.model_profile_id == profile.model_profile_id
    )
    assert config.model_geometries is not None
    geometries = (*config.model_geometries, geometry)
    roster = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    (escort,) = (u for u in roster.units if u.selection.unit_selection_id == "jakhals")
    faction = prices.source_package().faction_by_id(cult.FACTION)
    (detachment,) = (d for d in faction.detachments if d.detachment_id == cult.DETACHMENT)
    (cost,) = (u for u in faction.units if u.unit_id == leader.selection.unit_selection_id)
    points = cost.cost_brackets[0].rows[0].points
    assert points == 180
    requests: list[ArmyMusterRequest] = []
    for side, key in (("a", cult.CHOSEN), ("b", cult.FORM)):
        (upgrade,) = (e for e in detachment.enhancements if e.enhancement_id == key)
        selection = leader.selection.unit_selection_id
        model = profile.model_profile_id
        army = replace(
            roster,
            army_list_id=f"cult-prince-{side}",
            units=(replace(leader, declared_points=points + upgrade.points), escort),
            declared_total_points=points + upgrade.points + escort.declared_points,
            detachment_selection=replace(
                roster.detachment_selection,
                detachment_ids=(cult.DETACHMENT,),
                enhancement_ids=(key,),
            ),
            force_disposition_id="priority-assets",
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            enhancement_assignments=(
                EnhancementAssignment(model, 1, key, selection, upgrade.source_id),
            ),
            warlord_selection=WarlordSelection(model, 1, selection, "cult-prince:warlord"),
            provenance=replace(roster.provenance, source_format="reviewed-december-test-subset"),
        )
        request = army_muster_request_from_player_army_list(
            catalog=catalog,
            army_list=army,
            points_source_package=prices.source_package(),
            army_id=f"cult-{side}",
            player_id=f"player-{side}",
        )
        requests.append(request)
        assert validate_roster_legality(
            catalog=catalog, request=request, model_geometries=geometries
        ).is_legal
        control = config.army_muster_requests[0]
        (epic,) = (u for u in control.unit_selections if u.unit_selection_id == "angron")
        (assignment,) = request.enhancement_assignments
        (charge,) = request.enhancement_point_values
        invalid = replace(
            control,
            detachment_selection=request.detachment_selection,
            enhancement_assignments=(
                replace(
                    assignment,
                    target_unit_selection_id=epic.unit_selection_id,
                    model_profile_id=epic.model_profile_selections[0].model_profile_id,
                ),
            ),
            enhancement_point_values=(
                replace(charge, target_unit_selection_id=epic.unit_selection_id),
            ),
        )
        report = validate_roster_legality(
            catalog=base, request=invalid, model_geometries=config.model_geometries
        )
        assert {(v.violation_code, v.unit_selection_id) for v in report.violations} == {
            ("epic_hero_enhancement_forbidden", "angron")
        }
    session = LocalGameSession()
    session.start(
        replace(
            config,
            army_catalog=catalog,
            model_geometries=geometries,
            army_muster_requests=tuple(requests),
        )
    )
    pending_request(session)
    state = session.lifecycle.state
    assert state is not None
    for definition, expected in zip(state.army_definitions, (10, 11), strict=True):
        unit = definition.unit_by_id(f"{definition.army_id}:{leader.selection.unit_selection_id}")
        (bearer,) = unit.own_models
        assert "MONSTER" in bearer.keywords
        assert "EPIC HERO" not in bearer.keywords
        toughness = bearer.characteristic(Characteristic.TOUGHNESS)
        assert isinstance(toughness, CharacteristicValue)
        assert toughness.final == expected
        sources = state.feel_no_pain_sources_for_model(model_instance_id=bearer.model_instance_id)
        assert any(
            s.threshold == 5 and s.source_id.startswith(cult.FORM_SOURCE) for s in sources
        ) == (expected == 11)
    _choose_idol(session)
    # Both distances exceed the printed 6 inches. Chosen extends only the Aura.
    assert rule.active(state, "cult-a:jakhals", cult.RAGE)
    assert not reactions.near_idol(state, "cult-a:jakhals")
    assert not rule.active(state, "cult-b:jakhals", cult.RAGE)
    assert_exact_replay(session)
    # A characteristic grant must also have an authenticated installation receipt.
    bare = tuple(
        muster_army(catalog=catalog, request=req, model_geometries=geometries) for req in requests
    )
    with pytest.raises(GameLifecycleError, match="grant differs from its muster authority"):
        restore_mustered_enhancement_grants(
            state=state, config=session.lifecycle.config, armies=bare, event_records=()
        )
