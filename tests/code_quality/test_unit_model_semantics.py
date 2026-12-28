from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_PACKAGE = ROOT / "src" / "warhammer40k_core"
CORE = ROOT / "src" / "warhammer40k_core" / "core"
ENGINE = ROOT / "src" / "warhammer40k_core" / "engine"
GAME_STATE = ENGINE / "game_state.py"
RESERVES = ENGINE / "reserves.py"
PRIMARY_BATTLEFIELD_DEPARTURE = ENGINE / "primary_battlefield_departure.py"
PRIMARY_RESERVE_ARRIVAL_INTEGRITY = ENGINE / "primary_reserve_arrival_integrity.py"
STRATAGEMS_CORE_HANDLERS = ENGINE / "stratagems_core_handlers.py"
STRATAGEMS_GENERIC_RULE_IR = ENGINE / "stratagems_generic_rule_ir.py"
MOVEMENT_LEGALITY = ROOT / "src" / "warhammer40k_core" / "engine" / "movement_legality.py"
MOVEMENT_PHASE = ROOT / "src" / "warhammer40k_core" / "engine" / "phases" / "movement.py"
MOVEMENT_PHASE_FILES = (
    MOVEMENT_PHASE,
    *sorted(MOVEMENT_PHASE.parent.glob("movement_*.py")),
)
MOVEMENT_REINFORCEMENTS = MOVEMENT_PHASE.parent / "movement_reinforcements.py"
PATHING = ROOT / "src" / "warhammer40k_core" / "geometry" / "pathing.py"
DEADLY_DEMISE = ROOT / "src" / "warhammer40k_core" / "engine" / "deadly_demise.py"
RULE_MODEL_DESTRUCTION = ROOT / "src" / "warhammer40k_core" / "engine" / "rule_model_destruction.py"
CATALOG_SELECTED_TARGET_MORTAL_WOUNDS = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "catalog_selected_target_mortal_wounds.py"
)
CATALOG_SELECTED_TARGET_EVENT = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "catalog_selected_target_event.py"
)
CATALOG_SELECTED_TARGET_EFFECTS_SUPPORT = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "catalog_selected_target_effects_support.py"
)
CATALOG_CONDITIONAL_CHARGE_RUNTIME = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "catalog_conditional_charge_runtime.py"
)
CATALOG_DESPERATE_ESCAPE = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "catalog_desperate_escape.py"
)
CATALOG_RULE_CONSUMPTION = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "catalog_rule_consumption.py"
)
CATALOG_UNIT_MOVE_COMPLETED_BATTLE_SHOCK_RUNTIME = (
    ROOT
    / "src"
    / "warhammer40k_core"
    / "engine"
    / "catalog_unit_move_completed_battle_shock_runtime.py"
)
CULT_AMBUSH_MARKER_REMOVAL = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "cult_ambush_marker_removal.py"
)
PRIMARY_MISSION_STATE_RUNTIME = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "primary_mission_state_runtime.py"
)
PRIMARY_MISSION_BOUNDARY_PHYSICAL_AUTHORITY = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "primary_mission_boundary_physical_authority.py"
)
FIGHT_RULES_UNIT_MOVEMENT_TYPES = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "fight_rules_unit_movement_types.py"
)
FIGHT_RULES_UNIT_MOVEMENT = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "fight_rules_unit_movement.py"
)
FIGHT_ACTIVATION_HISTORY_INTEGRITY = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "fight_activation_history_integrity.py"
)
FIGHT_MODEL_AUTHORITY_HISTORY = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "fight_model_authority_history.py"
)
FIGHT_MOVEMENT_TARGET_AUTHORITY = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "fight_movement_target_authority.py"
)
FIGHT_MOVEMENT_MODE_AUTHORITY = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "fight_movement_mode_authority.py"
)
FIGHT_GEOMETRY = ROOT / "src" / "warhammer40k_core" / "engine" / "fight_geometry.py"
FIGHT_RESOLUTION = ROOT / "src" / "warhammer40k_core" / "engine" / "fight_resolution.py"
PHYSICAL_ENGAGEMENT = ROOT / "src" / "warhammer40k_core" / "engine" / "physical_engagement.py"
SELECTED_FIGHT_PROXIMITY = ENGINE / "selected_fight_proximity_modifiers.py"
CHARGE_PHASE = ROOT / "src" / "warhammer40k_core" / "engine" / "phases" / "charge.py"
MOVEMENT_GEOMETRY = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "phases" / "movement_geometry.py"
)
SHOOTING_TARGETING = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "phases" / "shooting_targeting.py"
)
SHOOTING_TARGETS = ROOT / "src" / "warhammer40k_core" / "engine" / "shooting_targets.py"
VISIBILITY = ROOT / "src" / "warhammer40k_core" / "core" / "visibility.py"
VISIBILITY_QUERY = ROOT / "src" / "warhammer40k_core" / "geometry" / "visibility_query.py"
TERRAIN_AREA_VISIBILITY = (
    ROOT / "src" / "warhammer40k_core" / "geometry" / "terrain_area_visibility.py"
)
STRATAGEMS_GEOMETRY = ROOT / "src" / "warhammer40k_core" / "engine" / "stratagems_geometry.py"
AELDARI_ARMY_RULE = (
    ROOT
    / "src"
    / "warhammer40k_core"
    / "engine"
    / "faction_content"
    / "warhammer_40000_11th"
    / "aeldari"
    / "army_rule.py"
)
CORSAIR_STRATAGEMS = AELDARI_ARMY_RULE.parent / "detachments" / "corsair_coterie" / "stratagems.py"
CHAOS_DAEMONS_DATASHEETS = (
    ROOT
    / "src"
    / "warhammer40k_core"
    / "engine"
    / "faction_content"
    / "warhammer_40000_11th"
    / "chaos_daemons"
    / "datasheets.py"
)
SHADOW_LEGION_ENHANCEMENTS = (
    CHAOS_DAEMONS_DATASHEETS.parent / "detachments" / "shadow_legion" / "enhancements.py"
)
TRIGGERED_MOVEMENT = ROOT / "src" / "warhammer40k_core" / "engine" / "triggered_movement.py"
TRIGGERED_MOVEMENT_RESOLUTION = (
    ROOT / "src/warhammer40k_core/engine/triggered_movement_resolution.py"
)
TRIGGERED_MOVEMENT_PHYSICAL_AUTHORITY = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "triggered_movement_physical_authority.py"
)
TRANSPORTS = ROOT / "src" / "warhammer40k_core" / "engine" / "transports.py"
TRANSPORT_EMBARK_GROUPS = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "transport_embark_groups.py"
)
TRANSPORT_CARGO_DESTRUCTION = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "transport_cargo_destruction.py"
)
MOVEMENT_TRANSPORTS = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "phases" / "movement_transports.py"
)
MOVEMENT_VALIDATION = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "phases" / "movement_validation.py"
)
MOVEMENT_FALL_BACK_EMBARK = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "phases" / "movement_fall_back_embark.py"
)
PRIMARY_BATTLEFIELD_DEPARTURE_INTEGRITY = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "primary_battlefield_departure_integrity.py"
)
DAMAGE_ALLOCATION = ROOT / "src" / "warhammer40k_core" / "engine" / "damage_allocation.py"
RULES_UNIT_PLACEMENT = ROOT / "src" / "warhammer40k_core" / "engine" / "rules_unit_placement.py"
PRIMARY_RESERVE_ENTRY_PROVIDER = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "primary_reserve_entry_provider.py"
)
GREY_KNIGHTS_ARMY_RULE = (
    ROOT
    / "src"
    / "warhammer40k_core"
    / "engine"
    / "faction_content"
    / "warhammer_40000_11th"
    / "grey_knights"
    / "army_rule.py"
)
DAEMONIC_INCURSION_RULE = (
    ROOT
    / "src"
    / "warhammer40k_core"
    / "engine"
    / "faction_content"
    / "warhammer_40000_11th"
    / "chaos_daemons"
    / "detachments"
    / "daemonic_incursion"
    / "rule.py"
)
TURN_START_ENGAGEMENT = ROOT / "src" / "warhammer40k_core" / "engine" / "turn_start_engagement.py"
UNIT_PROXIMITY = ROOT / "src" / "warhammer40k_core" / "engine" / "unit_proximity.py"
UNIT_MODULES = (
    CORE / "unit.py",
    CORE / "attached_unit.py",
    CORE / "unit_group.py",
)

DIRECT_ENGAGEMENT_RANGE_CALL_ALLOWLIST: Counter[tuple[str, str]] = Counter(
    {
        # One physical part pair must satisfy both coherency axes for multipart models.
        ("src/warhammer40k_core/engine/unit_coherency.py", "_models_within_coherency_limits"): 1,
        ("src/warhammer40k_core/geometry/movement_envelope.py", "_models_are_coherent_pair"): 1,
        # Reconstructed per-model endpoint geometry at the completed event,
        # not a query against current whole-unit battlefield authority.
        (
            "src/warhammer40k_core/engine/surge_history.py",
            "validate_surge_history",
        ): 1,
        (
            "src/warhammer40k_core/engine/catalog_selected_target_effects_support.py",
            "any_models_satisfy_distance",
        ): 1,
        (
            "src/warhammer40k_core/engine/deployment_geometry.py",
            "append_geometry_violations",
        ): 1,
        (
            "src/warhammer40k_core/engine/fight_geometry.py",
            "attack_targetable_engaged_enemy_unit_ids",
        ): 1,
        (
            "src/warhammer40k_core/engine/fight_geometry.py",
            "model_engaged_with_any",
        ): 1,
        (
            "src/warhammer40k_core/engine/fight_resolution.py",
            "fight_unit_is_engaged_with_any",
        ): 1,
        (
            "src/warhammer40k_core/engine/fight_resolution.py",
            "_engaged_enemy_unit_ids",
        ): 1,
        (
            "src/warhammer40k_core/engine/fight_resolution.py",
            "_engaged_model_ids_for_model_and_target_unit_or_empty",
        ): 1,
        (
            "src/warhammer40k_core/engine/fight_rules_unit_movement.py",
            "_engaged_enemy_rules_unit_ids",
        ): 1,
        (
            "src/warhammer40k_core/engine/fight_rules_unit_movement.py",
            "_rules_unit_engaged_with_targets",
        ): 1,
        (
            "src/warhammer40k_core/engine/fight_rules_unit_movement.py",
            "_model_engaged",
        ): 1,
        (
            "src/warhammer40k_core/engine/charge_move_geometry.py",
            "_model_groups_are_engaged",
        ): 1,
        (
            "src/warhammer40k_core/engine/phases/movement_geometry.py",
            "_enemy_engagement_model_ids_for_unit",
        ): 1,
        (
            "src/warhammer40k_core/engine/physical_engagement.py",
            "geometry_models_are_physically_engaged",
        ): 1,
        (
            "src/warhammer40k_core/engine/prebattle_setup_geometry.py",
            "append_setup_geometry_violations",
        ): 1,
        (
            "src/warhammer40k_core/engine/reserves.py",
            "append_common_reserve_placement_violations",
        ): 1,
        (
            "src/warhammer40k_core/engine/return_on_death.py",
            "_placement_within_enemy_engagement_range",
        ): 1,
        (
            "src/warhammer40k_core/engine/stratagems_geometry.py",
            "_any_models_within_engagement_range",
        ): 1,
        (
            "src/warhammer40k_core/engine/transport_disembark_geometry.py",
            "append_disembark_endpoint_violations",
        ): 1,
        # Proposed Emergency Disembark endpoints, not current whole-unit authority.
        (
            "src/warhammer40k_core/engine/emergency_disembark_placement.py",
            "append_emergency_disembark_placement_violations",
        ): 1,
        (
            "src/warhammer40k_core/geometry/collision.py",
            "engagement_query",
        ): 1,
        # FRAME measurement delegates engagement to each subject's own base check.
        (
            "src/warhammer40k_core/geometry/volume.py",
            "is_within_engagement_range",
        ): 1,
        (
            "src/warhammer40k_core/geometry/pathing.py",
            "_models_are_in_enemy_engagement_range",
        ): 1,
        # Pure geometry for proposed endpoints and their complete coherency graph.
        (
            "src/warhammer40k_core/geometry/movement_reachability.py",
            "contains",
        ): 1,
        (
            "src/warhammer40k_core/geometry/movement_reachability.py",
            "_endpoint_satisfies",
        ): 2,
    }
)


def test_core_unit_modules_do_not_use_ambiguous_models_attribute() -> None:
    violations: list[str] = []

    for path in UNIT_MODULES:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "models":
                violations.append(f"{path.relative_to(ROOT)} uses .models")
            if isinstance(node, ast.FunctionDef) and node.name == "models":
                violations.append(f"{path.relative_to(ROOT)} defines models()")
            if (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "models"
            ):
                violations.append(f"{path.relative_to(ROOT)} defines models")

    assert not violations, "Use unit.own_models and unit_group.all_models():\n" + "\n".join(
        violations
    )


def test_pathing_uses_alive_group_model_ids_for_movement() -> None:
    tree = ast.parse(PATHING.read_text(encoding="utf-8"), filename=str(PATHING))
    forbidden: list[str] = []
    uses_group_movement_ids = False

    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        if node.attr == "model_ids_for_movement":
            uses_group_movement_ids = True
        if node.attr in {"all_model_ids", "all_models"}:
            forbidden.append(f"{PATHING.relative_to(ROOT)} uses {node.attr}")

    assert uses_group_movement_ids, "Pathing must use UnitGroup.model_ids_for_movement()."
    assert not forbidden, "Pathing must not move destroyed/all models:\n" + "\n".join(forbidden)


def test_movement_legality_gates_friendly_vehicle_monster_blockers_by_mover() -> None:
    tree = ast.parse(
        MOVEMENT_LEGALITY.read_text(encoding="utf-8"),
        filename=str(MOVEMENT_LEGALITY),
    )
    contexts = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "to_path_validation_context"
    ]
    assert len(contexts) == 1, "MovementLegalityContext must own pathing-context conversion."
    context = contexts[0]

    gates_on_mover_keyword = any(
        isinstance(node, ast.Attribute)
        and node.attr == "blocks_friendly_vehicle_monster_pass_through"
        for node in ast.walk(context)
    )
    passes_filtered_blockers = False
    passes_enemy_blockers = False
    for node in ast.walk(context):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Name) or node.func.id != "PathValidationContext":
            continue
        for keyword in node.keywords:
            if keyword.arg != "friendly_vehicle_monster_model_ids":
                continue
            if (
                isinstance(keyword.value, ast.Name)
                and keyword.value.id == "friendly_vehicle_monster_blockers"
            ):
                passes_filtered_blockers = True
        for keyword in node.keywords:
            if keyword.arg != "enemy_vehicle_monster_model_ids":
                continue
            if (
                isinstance(keyword.value, ast.Name)
                and keyword.value.id == "enemy_vehicle_monster_blockers"
            ):
                passes_enemy_blockers = True

    assert gates_on_mover_keyword, "Friendly VEHICLE/MONSTER transit blockers must gate on mover."
    assert passes_filtered_blockers, "Pathing must receive the filtered blocker set."
    assert passes_enemy_blockers, "Pathing must receive the filtered enemy blocker set."


def test_movement_phase_has_no_public_reinforcements_step_tokens() -> None:
    source = "\n".join(path.read_text(encoding="utf-8") for path in MOVEMENT_PHASE_FILES)
    forbidden_tokens = (
        "reinforcements_step_completed",
        "reinforcements_waiting_for_arrival_choice",
        '"reinforcements_complete"',
        "reinforcements_step_entered",
        '"step": MovementPhaseStepKind.REINFORCEMENTS.value',
    )
    violations = [token for token in forbidden_tokens if token in source]

    assert not violations, "Reserve arrivals must stay inside Move Units:\n" + "\n".join(violations)


def test_deadly_demise_enumerates_canonical_rules_units() -> None:
    function = _function_node(
        path=DEADLY_DEMISE,
        function_name="deadly_demise_target_unit_ids",
    )
    call_names = {
        node.func.id
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    assert "rules_unit_views_from_armies" in call_names


def test_rule_deadly_demise_collateral_uses_shared_destruction_continuation() -> None:
    function = _function_node(
        path=RULE_MODEL_DESTRUCTION,
        function_name="_continue_rule_deadly_demise_secondary_destroyed_models",
    )
    function_source = ast.unparse(function)
    call_names = {
        node.func.id
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    assert {
        "_continue_rule_deadly_demise_sources",
        "_remove_rule_destroyed_model_and_continue",
    }.issubset(call_names)
    assert "remove_destroyed_model_from_battlefield" not in call_names
    assert "not item.optional" in function_source
    assert "item.reaction_kind is DestructionReactionKind.DEADLY_DEMISE" in function_source


def test_rule_deadly_demise_resolution_uses_context_destruction_provenance() -> None:
    function = _function_node(
        path=RULE_MODEL_DESTRUCTION,
        function_name="_emit_rule_deadly_demise_resolution",
    )
    call_names = {
        node.func.id
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    assert "destruction_provenance_from_rule_context" in call_names


def test_model_loss_hosts_share_attached_unit_reconciliation() -> None:
    for path, function_names in (
        (RULE_MODEL_DESTRUCTION, ("finalize_rule_model_destruction",)),
        (CATALOG_SELECTED_TARGET_EVENT, ("append_selected_target_event",)),
    ):
        for function_name in function_names:
            function = _function_node(path=path, function_name=function_name)
            call_names = {
                node.func.id
                for node in ast.walk(function)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            assert "validate_attached_rules_unit_identity_after_destruction" in call_names

    mortal_wound_source = CATALOG_SELECTED_TARGET_MORTAL_WOUNDS.read_text(encoding="utf-8")
    assert "recover_starting_strength_after_attached_unit_split" not in mortal_wound_source

    forbidden_calls = {
        "recover_starting_strength_after_attached_unit_split",
        "replace_arrived_reserve_state_after_attached_unit_split",
        "split_attached_rules_unit_if_required",
        "transfer_arrived_reserve_state_after_attached_unit_split",
        "transfer_battle_shock_after_attached_unit_split",
    }
    for path in sorted((ROOT / "src" / "warhammer40k_core" / "engine").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        called_names = {
            node.func.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        called_names.update(
            node.func.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        )
        violations = forbidden_calls.intersection(called_names)
        assert not violations, (
            f"{path.relative_to(ROOT)} contains obsolete Attached Unit split calls: "
            f"{sorted(violations)}"
        )

    assert not (ENGINE / "attached_unit_split_history.py").exists()
    assert not (ENGINE / "reserve_state_attached_split.py").exists()


def test_p19_semantic_consumers_use_central_living_component_authority() -> None:
    embark_group = _function_node(
        path=TRANSPORT_EMBARK_GROUPS,
        function_name="embarking_rules_unit_placement",
    )
    embark_group_attributes = {
        node.attr for node in ast.walk(embark_group) if isinstance(node, ast.Attribute)
    }
    assert "from_battlefield" in embark_group_attributes
    assert "unit_placement_by_id" not in embark_group_attributes

    placement_tree = ast.parse(
        RULES_UNIT_PLACEMENT.read_text(encoding="utf-8"),
        filename=str(RULES_UNIT_PLACEMENT),
    )
    placement_classes = tuple(
        node
        for node in placement_tree.body
        if isinstance(node, ast.ClassDef) and node.name == "RulesUnitPlacement"
    )
    assert len(placement_classes) == 1
    placement_methods = {
        node.name: node for node in placement_classes[0].body if isinstance(node, ast.FunctionDef)
    }
    for method_name in ("validate_for_view", "from_battlefield"):
        method = placement_methods[method_name]
        attribute_names = {
            node.attr for node in ast.walk(method) if isinstance(node, ast.Attribute)
        }
        assert "living_components" in attribute_names
        assert "components" not in attribute_names

    deep_strike_authority = _function_node(
        path=TRANSPORTS.with_name("while_leading_rule_effects.py"),
        function_name="rules_unit_has_deep_strike",
    )
    authority_attributes = {
        node.attr for node in ast.walk(deep_strike_authority) if isinstance(node, ast.Attribute)
    }
    assert "living_components" in authority_attributes
    assert "components" not in authority_attributes
    for path, function_name in (
        (MOVEMENT_REINFORCEMENTS, "_reserve_placement_kinds_for_unit"),
        (STRATAGEMS_GEOMETRY, "_reserve_placement_kinds_for_unit"),
        (RESERVES, "append_reserve_state_violations"),
    ):
        consumer = _function_node(path=path, function_name=function_name)
        assert not any(
            isinstance(node, ast.Attribute) and node.attr == "components"
            for node in ast.walk(consumer)
        )
        assert any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "rules_unit_has_deep_strike"
            for node in ast.walk(consumer)
        )

    for path, function_names in (
        (TRANSPORTS.with_name("transport_embark_validation.py"), ("resolve_embark",)),
        (
            MOVEMENT_TRANSPORTS,
            (
                "_disembark_candidates_for_movement_unit",
                "_request_disembark_placement",
            ),
        ),
        (MOVEMENT_VALIDATION, ("_movement_unit_candidates",)),
        (
            GREY_KNIGHTS_ARMY_RULE,
            (
                "_rules_unit_has_gate_of_infinity",
                "_rules_unit_can_enter_strategic_reserves",
                "_assert_rules_unit_can_enter_strategic_reserves",
                "_rules_unit_within_enemy_engagement_range",
            ),
        ),
        (
            PRIMARY_RESERVE_ENTRY_PROVIDER,
            (
                "validate_primary_reserve_entry_provider_registration",
                "validate_primary_reserve_entry_source_terminal_identity",
                "_validate_catalog_rule_ir_authority",
            ),
        ),
        (
            DAEMONIC_INCURSION_RULE,
            ("_god_keywords_for_rules_unit", "_rules_unit_has_faction_keyword"),
        ),
        (MOVEMENT_REINFORCEMENTS, ("_request_reinforcement_placement",)),
        (RESERVES, ("append_unit_placement_drift_violations",)),
        (
            STRATAGEMS_CORE_HANDLERS,
            ("_apply_rapid_ingress_handler", "_apply_ingress_move_handler"),
        ),
        (
            STRATAGEMS_GENERIC_RULE_IR,
            ("_request_generic_rule_ir_strategic_reserves_placement",),
        ),
        (
            PRIMARY_RESERVE_ARRIVAL_INTEGRITY,
            ("validate_primary_reserve_placement_request_authority",),
        ),
    ):
        for function_name in function_names:
            function = _function_node(path=path, function_name=function_name)
            attribute_names = {
                node.attr for node in ast.walk(function) if isinstance(node, ast.Attribute)
            }
            assert "living_components" in attribute_names, (
                f"{path.relative_to(ROOT)}:{function_name} bypasses living-component authority."
            )
            assert "components" not in attribute_names, (
                f"{path.relative_to(ROOT)}:{function_name} scans immutable lineage components."
            )

    for path, function_name in (
        (PRIMARY_RESERVE_ARRIVAL_INTEGRITY, "validate_primary_reserve_arrival_placement_authority"),
        (ENGINE / "movement_failed_setup_authority.py", "validate_failed_placement_authority"),
    ):
        function = _function_node(path=path, function_name=function_name)
        calls = tuple(
            node
            for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "validate_primary_reserve_placement_request_authority"
        )
        assert len(calls) == 1, (
            f"{path.relative_to(ROOT)}:{function_name} bypasses shared reserve placement authority."
        )

    for path in sorted(ENGINE.rglob("*.py")):
        assert "keyword_contributing_components" not in path.read_text(encoding="utf-8"), (
            f"{path.relative_to(ROOT)} retains the superseded keyword-only component view."
        )


def test_p19_reserve_departure_is_prepared_before_authoritative_mutation() -> None:
    game_state_tree = ast.parse(
        GAME_STATE.read_text(encoding="utf-8"),
        filename=str(GAME_STATE),
    )
    reposition_matches = tuple(
        node
        for node in ast.walk(game_state_tree)
        if isinstance(node, ast.FunctionDef)
        and node.name == "reposition_unit_to_strategic_reserves"
    )
    assert len(reposition_matches) == 1
    reposition = reposition_matches[0]
    source = ast.unparse(reposition)

    assert "rules_unit_placement.component_unit_instance_ids" in source
    assert "rules_unit_view.component_unit_instance_ids" not in source
    assert source.index("prepare_primary_battlefield_departure") < source.index(
        "self.record_reserve_state"
    )
    assert source.index("prepare_primary_battlefield_departure") < source.index(
        "self.battlefield_state = updated_battlefield"
    )
    assert source.index("self.battlefield_state = updated_battlefield") < source.index(
        "record_prepared_primary_battlefield_departure"
    )

    recorder = _function_node(
        path=PRIMARY_BATTLEFIELD_DEPARTURE,
        function_name="record_primary_battlefield_departure",
    )
    call_names = {
        node.func.id
        for node in ast.walk(recorder)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {
        "prepare_primary_battlefield_departure",
        "record_prepared_primary_battlefield_departure",
    }.issubset(call_names)


def test_p19_transport_cargo_uses_physical_components_and_shared_destruction_cleanup() -> None:
    resolve_embark = _function_node(
        path=TRANSPORTS.with_name("transport_embark_validation.py"), function_name="resolve_embark"
    )
    cargo_additions = tuple(
        node
        for node in ast.walk(resolve_embark)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "with_embarked_unit"
    )
    assert len(cargo_additions) == 1
    assert ast.unparse(cargo_additions[0].args[0]) == "component_id"
    cargo_loop = next(
        node
        for node in ast.walk(resolve_embark)
        if isinstance(node, (ast.For, ast.comprehension))
        and cargo_additions[0] in tuple(ast.walk(node))
    )
    assert ast.unparse(cargo_loop.iter) == ("rules_unit_placement.component_unit_instance_ids")

    wound_mutation = _function_node(path=DAMAGE_ALLOCATION, function_name="_replace_model_wounds")
    wound_mutation_calls = {
        node.func.id
        for node in ast.walk(wound_mutation)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "reconcile_transport_cargo_after_model_destruction" in wound_mutation_calls

    cargo_cleanup = _function_node(
        path=TRANSPORT_CARGO_DESTRUCTION,
        function_name="reconcile_transport_cargo_after_model_destruction",
    )
    cleanup_attributes = {
        node.attr for node in ast.walk(cargo_cleanup) if isinstance(node, ast.Attribute)
    }
    assert {
        "replace_transport_cargo_state",
        "replace_reserve_state",
        "transport_cargo_state_for_embarked_unit",
    }.issubset(cleanup_attributes)

    embark_mutation = _function_node(
        path=ENGINE / "transport_embark_mutation.py",
        function_name="apply_embark_mutation",
    )
    embark_mutation_attributes = {
        node.attr for node in ast.walk(embark_mutation) if isinstance(node, ast.Attribute)
    }
    assert "component_unit_id_for_model" in embark_mutation_attributes
    assert "component_unit_instance_ids" not in embark_mutation_attributes
    ordinary_embark = _function_node(
        path=MOVEMENT_FALL_BACK_EMBARK, function_name="_apply_valid_embark"
    )
    assert "apply_embark_mutation" in _direct_call_names(ordinary_embark)

    cargo_integrity = _function_node(
        path=PRIMARY_BATTLEFIELD_DEPARTURE_INTEGRITY,
        function_name="_validate_embark_cargo",
    )
    cargo_integrity_source = ast.unparse(cargo_integrity)
    assert "departure.departed_component_unit_instance_ids" in cargo_integrity_source
    assert "departure.component_unit_instance_ids" not in cargo_integrity_source


def test_selected_target_canonical_identity_resolves_one_retained_rules_unit() -> None:
    function = _function_node(
        path=CATALOG_SELECTED_TARGET_EFFECTS_SUPPORT,
        function_name="canonical_rules_unit_ids",
    )
    call_names = {
        node.func.id
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    assert "current_rules_unit_views_for_identity" in call_names
    assert "current_placed_alive_rules_unit_view_for_identity" not in call_names


def test_completed_fight_move_consumers_use_canonical_identity_and_group_endpoints() -> None:
    for path, function_name in (
        (
            CULT_AMBUSH_MARKER_REMOVAL,
            "cult_ambush_marker_removal_candidates",
        ),
        (
            PRIMARY_MISSION_STATE_RUNTIME,
            "surveil_move_marker_candidates",
        ),
    ):
        function = _function_node(path=path, function_name=function_name)
        call_names = {
            node.func.id
            for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert "rules_unit_views_for_completed_move_event" in call_names
        assert "fight_rules_unit_movement_endpoint_from_completed_event" in call_names
        assert "current_rules_unit_views_for_canonical_identity" not in call_names
        assert "current_rules_unit_views_for_identity" not in call_names
        assert "rules_unit_view_by_id" not in call_names
        assert "unit_placement_by_id" not in call_names

    identity_resolver = _function_node(
        path=FIGHT_RULES_UNIT_MOVEMENT_TYPES,
        function_name="rules_unit_views_for_completed_move_event",
    )
    resolver_call_names = {
        node.func.id
        for node in ast.walk(identity_resolver)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {
        "current_rules_unit_views_for_canonical_identity",
        "current_rules_unit_views_for_identity",
    }.issubset(resolver_call_names)


def test_fight_movement_separates_selectable_targets_from_physical_geometry() -> None:
    target_inventory = _function_node(
        path=FIGHT_RULES_UNIT_MOVEMENT,
        function_name="_enemy_rules_units",
    )
    target_inventory_calls = {
        node.func.id
        for node in ast.walk(target_inventory)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "fight_present_rules_unit_views" in target_inventory_calls
    assert "placed_alive_rules_unit_views" not in target_inventory_calls

    physical_inventory = _function_node(
        path=FIGHT_RULES_UNIT_MOVEMENT,
        function_name="_physical_enemy_rules_units",
    )
    physical_inventory_calls = {
        node.func.id
        for node in ast.walk(physical_inventory)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "fight_present_rules_unit_views" in physical_inventory_calls
    assert "placed_alive_rules_unit_views" not in physical_inventory_calls

    pile_selector = _function_node(
        path=FIGHT_MOVEMENT_MODE_AUTHORITY,
        function_name="legal_pile_in_target_rules_unit_ids",
    )
    consolidation_selector = _function_node(
        path=FIGHT_MOVEMENT_MODE_AUTHORITY,
        function_name="legal_consolidation_modes",
    )
    for selector in (pile_selector, consolidation_selector):
        selector_calls = {
            node.func.id
            for node in ast.walk(selector)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert {
            "_targetable_enemy_rules_units",
            "physical_geometry_models_for_rules_unit",
            "scenario_physically_engaged_enemy_rules_unit_ids",
        }.issubset(selector_calls)

    targetable_inventory = _function_node(
        path=FIGHT_MOVEMENT_MODE_AUTHORITY,
        function_name="_targetable_enemy_rules_units",
    )
    targetable_inventory_calls = {
        node.func.id
        for node in ast.walk(targetable_inventory)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "fight_present_rules_unit_views" in targetable_inventory_calls

    physical_blockers = _function_node(
        path=FIGHT_RULES_UNIT_MOVEMENT,
        function_name="_enemy_geometry_models",
    )
    physical_blocker_calls = {
        node.func.id
        for node in ast.walk(physical_blockers)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "fight_present_rules_unit_views" in physical_blocker_calls

    measurement_geometry = _function_node(
        path=FIGHT_RULES_UNIT_MOVEMENT,
        function_name="_measurement_target_model_placements",
    )
    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "model_is_present_at_placement"
        for node in ast.walk(measurement_geometry)
    )

    standalone_target_inventory = _function_node(
        path=FIGHT_GEOMETRY,
        function_name="enemy_unit_ids_for_fight_placement",
    )
    standalone_target_calls = {
        node.func.id
        for node in ast.walk(standalone_target_inventory)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {
        "rules_unit_view_from_armies",
        "scenario_rules_unit_has_present_model",
    }.issubset(standalone_target_calls)

    standalone_physical_blockers = _function_node(
        path=FIGHT_GEOMETRY,
        function_name="enemy_geometry_models_for_player",
    )
    standalone_physical_blocker_calls = {
        node.func.id
        for node in ast.walk(standalone_physical_blockers)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "scenario_rules_unit_has_placed_alive_model" not in (standalone_physical_blocker_calls)

    for function_name in ("legal_pile_in_target_unit_ids", "legal_consolidation_modes"):
        selector = _function_node(path=FIGHT_RESOLUTION, function_name=function_name)
        selector_calls = {
            node.func.id
            for node in ast.walk(selector)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert {
            "_enemy_unit_ids_for_placement",
            "scenario_physically_engaged_enemy_rules_unit_ids",
        }.issubset(selector_calls)


def test_physical_engagement_has_one_symmetric_geometry_owner_for_consumers() -> None:
    physical_geometry = _function_node(
        path=PHYSICAL_ENGAGEMENT,
        function_name="physical_geometry_models_for_rules_unit",
    )
    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "model_is_present_at_placement"
        for node in ast.walk(physical_geometry)
    )

    physical_engagement = _function_node(
        path=PHYSICAL_ENGAGEMENT,
        function_name="scenario_physically_engaged_enemy_rules_unit_ids",
    )
    physical_engagement_calls = {
        node.func.id
        for node in ast.walk(physical_engagement)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {
        "physical_geometry_models_for_rules_unit",
        "scenario_physical_enemy_rules_unit_ids",
        "geometry_models_are_physically_engaged",
    }.issubset(physical_engagement_calls)

    proximity = _function_node(
        path=UNIT_PROXIMITY,
        function_name="unit_within_enemy_engagement_range",
    )
    proximity_calls = {
        node.func.id
        for node in ast.walk(proximity)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "current_rules_unit_is_physically_engaged" in proximity_calls

    for function_name in ("_locked_in_combat_context", "_target_engagement_context"):
        shooting_context = _function_node(
            path=SHOOTING_TARGETS,
            function_name=function_name,
        )
        shooting_calls = {
            node.func.id
            for node in ast.walk(shooting_context)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert "scenario_physically_engaged_enemy_rules_unit_ids" in shooting_calls


def test_direct_engagement_range_geometry_calls_match_reviewed_boundary_inventory() -> None:
    observed: Counter[tuple[str, str]] = Counter()
    for path in sorted(RUNTIME_PACKAGE.rglob("*.py")):
        visitor = _DirectEngagementRangeCallVisitor(path=path)
        visitor.visit(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)))
        observed.update(visitor.calls)

    assert observed == DIRECT_ENGAGEMENT_RANGE_CALL_ALLOWLIST, (
        "Direct Engagement Range geometry changed. Current-state whole-unit consumers must use "
        "physical_engagement; add only reviewed model-specific, historical, or proposed-endpoint "
        "geometry to the allowlist.\n"
        f"Unexpected: {observed - DIRECT_ENGAGEMENT_RANGE_CALL_ALLOWLIST}\n"
        f"Missing: {DIRECT_ENGAGEMENT_RANGE_CALL_ALLOWLIST - observed}"
    )


def test_phase_current_engagement_consumers_use_shared_physical_owner() -> None:
    for path, function_name in (
        (CHARGE_PHASE, "_unit_is_engaged"),
        (MOVEMENT_GEOMETRY, "_enemy_engaged_unit_ids_for_unit_placement"),
        (SHOOTING_TARGETING, "_rules_unit_within_enemy_engagement_range"),
    ):
        consumer = _function_node(path=path, function_name=function_name)
        calls = _direct_call_names(consumer)
        assert "scenario_physically_engaged_enemy_rules_unit_ids" in calls
        assert "is_within_engagement_range" not in ast.unparse(consumer)

    turn_start = _function_node(
        path=TURN_START_ENGAGEMENT,
        function_name="_engaged_unit_pairs",
    )
    turn_start_calls = _direct_call_names(turn_start)
    assert {
        "_canonical_physically_present_rules_unit_ids_for_placements",
        "scenario_rules_units_are_physically_engaged",
    }.issubset(turn_start_calls)
    assert "is_within_engagement_range" not in ast.unparse(turn_start)


def test_catalog_engagement_consumers_require_present_authority_and_shared_geometry() -> None:
    for path, function_name in (
        (CATALOG_CONDITIONAL_CHARGE_RUNTIME, "_models_are_engaged"),
        (CATALOG_DESPERATE_ESCAPE, "_target_within_source_engagement"),
        (CATALOG_RULE_CONSUMPTION, "_unit_move_completed_mortal_wounds_target_candidates"),
        (CATALOG_UNIT_MOVE_COMPLETED_BATTLE_SHOCK_RUNTIME, "_target_candidates"),
    ):
        consumer = _function_node(path=path, function_name=function_name)
        calls = _direct_call_names(consumer)
        assert {
            "rules_unit_has_present_model",
            "scenario_rules_units_are_physically_engaged",
        }.issubset(calls)
        assert "is_within_engagement_range" not in ast.unparse(consumer)


def test_content_and_stratagem_engagement_consumers_keep_living_authority_separate() -> None:
    opportunity = _function_node(
        path=AELDARI_ARMY_RULE,
        function_name="opportunity_seized_surge_grants",
    )
    opportunity_calls = _direct_call_names(opportunity)
    assert {
        "_scenario_at_triggering_unit_start",
        "rules_unit_has_placed_alive_model",
        "scenario_rules_units_are_physically_engaged",
    }.issubset(opportunity_calls)

    opportunity_scenario = _function_node(
        path=AELDARI_ARMY_RULE,
        function_name="_scenario_at_triggering_unit_start",
    )
    assert "battlefield_scenario_for_state" in _direct_call_names(opportunity_scenario)
    assert "present_destroyed_model_ids" in ast.unparse(opportunity_scenario)

    for path, function_name, living_call, physical_call in (
        (
            SELECTED_FIGHT_PROXIMITY,
            "capture_enemy_selected_fight_modifier",
            "active_ability_model_ids_for_unit",
            "scenario_rules_units_are_physically_engaged",
        ),
        (
            CHAOS_DAEMONS_DATASHEETS,
            "_enemy_rules_unit_ids_within_source_engagement_range",
            "rules_unit_has_present_model",
            "scenario_physically_engaged_enemy_rules_unit_ids",
        ),
        (
            SHADOW_LEGION_ENHANCEMENTS,
            "_unit_is_enemy_within_mantle_of_gloom",
            "rules_unit_has_present_model",
            "scenario_rules_units_are_physically_engaged",
        ),
        (
            SHADOW_LEGION_ENHANCEMENTS,
            "_enemy_rules_unit_ids_within_engagement_range",
            "rules_unit_has_present_model",
            "scenario_physically_engaged_enemy_rules_unit_ids",
        ),
    ):
        consumer = _function_node(path=path, function_name=function_name)
        calls = _direct_call_names(consumer)
        assert living_call in calls
        assert physical_call in calls

    corsair_engagement = _function_node(
        path=CORSAIR_STRATAGEMS,
        function_name="_unit_is_engaged",
    )
    corsair_calls = _direct_call_names(corsair_engagement)
    assert {
        "battlefield_scenario_for_state",
        "physical_geometry_models_for_rules_unit",
        "current_rules_unit_is_physically_engaged",
    }.issubset(corsair_calls)
    assert "is_within_engagement_range" not in ast.unparse(corsair_engagement)

    for function_name, expected_call in (
        ("_units_are_engaged", "current_physically_engaged_enemy_rules_unit_ids"),
        ("_unit_is_within_enemy_engagement_range", "current_rules_unit_is_physically_engaged"),
        (
            "_enemy_unit_is_within_friendly_engagement_range",
            "current_physically_engaged_enemy_rules_unit_ids",
        ),
    ):
        stratagem_consumer = _function_node(
            path=STRATAGEMS_GEOMETRY,
            function_name=function_name,
        )
        assert expected_call in _direct_call_names(stratagem_consumer)
        assert "is_within_engagement_range" not in ast.unparse(stratagem_consumer)


def test_triggered_movement_separates_living_sources_from_retained_physical_bases() -> None:
    resolver = _function_node(
        path=TRIGGERED_MOVEMENT_RESOLUTION,
        function_name="resolve_triggered_movement",
    )
    resolver_calls = {
        node.func.id
        for node in ast.walk(resolver)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {
        "require_triggered_movement_source_model_placements",
        "validate_triggered_movement_source_witness",
        "merge_triggered_movement_source_endpoints",
        "retained_triggered_movement_blocker_ids",
        "resolve_triggered_movement_source_coherency",
    }.issubset(resolver_calls)

    source_inventory = _function_node(
        path=TRIGGERED_MOVEMENT_PHYSICAL_AUTHORITY,
        function_name="triggered_movement_source_model_placements",
    )
    assert any(
        isinstance(node, ast.Attribute) and node.attr == "is_alive"
        for node in ast.walk(source_inventory)
    )
    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "model_is_present_at_placement"
        for node in ast.walk(source_inventory)
    )

    scenario_builder = _function_node(
        path=TRIGGERED_MOVEMENT,
        function_name="_battlefield_scenario",
    )
    scenario_calls = {
        node.func.id
        for node in ast.walk(scenario_builder)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "battlefield_scenario_for_state" in scenario_calls

    restriction_owner = _function_node(
        path=TRIGGERED_MOVEMENT_RESOLUTION,
        function_name="_triggered_movement_restriction_violations",
    )
    restriction_calls = _direct_call_names(restriction_owner)
    assert "scenario_physically_engaged_enemy_rules_unit_ids" in restriction_calls
    assert "_enemy_engagement_model_ids_for_unit" not in restriction_calls
    assert "is_within_engagement_range" not in ast.unparse(restriction_owner)


def test_combat_disembark_uses_canonical_physical_transport_engagement() -> None:
    current_engagement = _function_node(
        path=TRANSPORTS.with_name("transport_disembark_geometry.py"),
        function_name="_enemy_unit_ids_engaged_with_transport",
    )
    current_engagement_calls = {
        node.func.id
        for node in ast.walk(current_engagement)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {
        "rules_unit_view_from_armies",
        "scenario_physically_engaged_enemy_rules_unit_ids",
    }.issubset(current_engagement_calls)
    assert "_placed_geometry_models" not in current_engagement_calls

    endpoint_validation = _function_node(
        path=TRANSPORTS.with_name("transport_disembark_geometry.py"),
        function_name="append_disembark_endpoint_violations",
    )
    endpoint_calls = {
        node.func.id
        for node in ast.walk(endpoint_validation)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "rules_unit_view_from_armies" in endpoint_calls


def test_fight_movement_restore_authenticates_target_authority_at_the_right_boundary() -> None:
    pending = _function_node(
        path=FIGHT_ACTIVATION_HISTORY_INTEGRITY,
        function_name="_validate_pending_fight_movement_target_authority",
    )
    pending_calls = {
        node.func.id
        for node in ast.walk(pending)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {
        "legal_rules_unit_pile_in_target_unit_ids",
        "legal_rules_unit_consolidation_modes",
    }.issubset(pending_calls)

    recorded = _function_node(
        path=FIGHT_ACTIVATION_HISTORY_INTEGRITY,
        function_name="_validate_recorded_fight_movement_witnesses",
    )
    recorded_calls = {
        node.func.id
        for node in ast.walk(recorded)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "_validate_recorded_fight_movement_target_authority" in recorded_calls
    assert (
        sum(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_validate_recorded_fight_movement_target_authority"
            for node in ast.walk(recorded)
        )
        == 2
    )

    event_boundary = _function_node(
        path=FIGHT_ACTIVATION_HISTORY_INTEGRITY,
        function_name="_validate_recorded_fight_movement_target_authority",
    )
    event_boundary_calls = {
        node.func.id
        for node in ast.walk(event_boundary)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "historical_rules_unit_model_ids" in event_boundary_calls
    assert any(
        isinstance(node, ast.Attribute) and node.attr == "has_placed_living_model_before_event"
        for node in ast.walk(event_boundary)
    )

    history_tree = ast.parse(
        FIGHT_MODEL_AUTHORITY_HISTORY.read_text(encoding="utf-8"),
        filename=str(FIGHT_MODEL_AUTHORITY_HISTORY),
    )
    historical_boundary_matches = tuple(
        node
        for node in ast.walk(history_tree)
        if isinstance(node, ast.FunctionDef) and node.name == "has_living_model_before_event"
    )
    assert len(historical_boundary_matches) == 1
    historical_boundary = historical_boundary_matches[0]
    placed_boundary = next(
        node
        for node in ast.walk(history_tree)
        if isinstance(node, ast.FunctionDef) and node.name == "has_placed_living_model_before_event"
    )
    assert "require_placed=True" in ast.unparse(placed_boundary)
    assert "self.has_living_model_before_event" in ast.unparse(placed_boundary)
    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "bisect_left"
        and len(node.args) == 2
        and isinstance(node.args[1], ast.Name)
        and node.args[1].id == "event_index"
        for node in ast.walk(historical_boundary)
    )
    assert any(
        isinstance(node, ast.Attribute) and node.attr == "authority_before"
        for node in ast.walk(historical_boundary)
    )

    emitter = _function_node(
        path=FIGHT_MOVEMENT_TARGET_AUTHORITY,
        function_name="build_fight_movement_target_authority_witness",
    )
    emitter_calls = {
        node.func.id
        for node in ast.walk(emitter)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "current_rules_unit_views_for_canonical_identity" in emitter_calls
    assert "model_is_present_on_battlefield" in emitter_calls
    assert "present_model_instance_ids" in ast.unparse(emitter)


def test_battlefield_transition_history_has_one_shared_event_registry() -> None:
    registry = ast.parse((ENGINE / "battlefield_transition_history.py").read_text(encoding="utf-8"))
    scout = _function_node(path=ENGINE / "scout_movement.py", function_name="apply_scout_move")
    completed_events = {
        node.args[0].value
        for node in ast.walk(scout)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "append"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    }
    registered_events = {
        element.value
        for node in ast.walk(registry)
        if isinstance(node, ast.Set)
        for element in node.elts
        if isinstance(element, ast.Constant)
    }
    assert completed_events == {"prebattle_scout_move_completed"}
    assert completed_events <= registered_events
    consumer = _function_node(
        path=PRIMARY_MISSION_BOUNDARY_PHYSICAL_AUTHORITY,
        function_name="_physical_authority_by_model",
    )
    consumer_calls = {
        node.func.id
        for node in ast.walk(consumer)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "authoritative_battlefield_transition_batch_or_none" in consumer_calls

    tree = ast.parse(
        PRIMARY_MISSION_BOUNDARY_PHYSICAL_AUTHORITY.read_text(encoding="utf-8"),
        filename=str(PRIMARY_MISSION_BOUNDARY_PHYSICAL_AUTHORITY),
    )
    assert not any(
        isinstance(node, ast.Name) and node.id == "_TRANSITION_EVENT_TYPES"
        for node in ast.walk(tree)
    )
    assert not any(
        isinstance(node, ast.FunctionDef) and node.name == "_transition_from_event"
        for node in ast.walk(tree)
    )


def test_attack_and_stratagem_target_geometry_share_retained_presence() -> None:
    shooting_candidate = _function_node(path=SHOOTING_TARGETS, function_name="_target_candidate")
    shooting_calls = {
        node.func.id
        for node in ast.walk(shooting_candidate)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "_geometry_models_for_unit_placements" in shooting_calls
    assert "_geometry_models_for_target_placements" not in shooting_calls

    melee_targets = _function_node(path=FIGHT_RESOLUTION, function_name="melee_target_unit_ids")
    melee_calls = {
        node.func.id
        for node in ast.walk(melee_targets)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "_attack_targetable_engaged_enemy_unit_ids" in melee_calls

    fight_target_geometry = _function_node(
        path=FIGHT_GEOMETRY,
        function_name="geometry_models_for_fight_attack_target_unit",
    )
    assert "geometry_models_for_fight_unit" in _direct_call_names(fight_target_geometry)
    assert ".is_alive" not in ast.unparse(fight_target_geometry)

    stratagem_geometry = _function_node(
        path=STRATAGEMS_GEOMETRY,
        function_name="_geometry_models_for_unit",
    )
    stratagem_calls = {
        node.func.id
        for node in ast.walk(stratagem_geometry)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "physical_geometry_models_for_rules_unit" in stratagem_calls
    assert "model_is_present_on_battlefield" not in stratagem_calls
    assert "placed_alive_geometry_models_for_rules_unit" not in stratagem_calls


def test_range_and_los_consumers_declare_living_model_policy_explicitly() -> None:
    selection_visibility = _function_node(
        path=CATALOG_SELECTED_TARGET_EFFECTS_SUPPORT,
        function_name="selection_visibility_conditions_apply",
    )
    observer_attributes = {
        node.attr for node in ast.walk(selection_visibility) if isinstance(node, ast.Attribute)
    }
    assert "rules_present_components" in observer_attributes
    assert not observer_attributes & {"is_alive", "living_components"}

    living_range_consumers = {
        ENGINE / "primary_mission_action_lifecycle_policy.py",
        ENGINE / "primary_mission_action_options.py",
    }
    present_range_consumers = {
        ENGINE / "catalog_attack_context_rule_runtime.py",
        ENGINE / "generic_target_restriction_effects.py",
        ENGINE / "lone_operative.py",
        SHOOTING_TARGETING,
    }
    present_los_consumers = {
        ENGINE / "catalog_movement_target_pair_runtime.py",
        CATALOG_RULE_CONSUMPTION,
        CATALOG_SELECTED_TARGET_EFFECTS_SUPPORT,
        SHOOTING_TARGETING,
        STRATAGEMS_GEOMETRY,
        ENGINE / "faction_content" / "warhammer_40000_11th" / "tau_empire" / "army_rule.py",
    }
    observed_range_consumers: set[Path] = set()
    physical_los_calls: list[tuple[Path, int]] = []
    range_call_count = 0
    los_call_count = 0

    for path in sorted(ENGINE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            keywords = {keyword.arg: keyword.value for keyword in node.keywords}
            if node.func.id == "target_within_shooting_selection_range":
                range_call_count += 1
                observed_range_consumers.add(path)
                assert path in living_range_consumers | present_range_consumers
                living_only = path in living_range_consumers
                for keyword_name in (
                    "placed_alive_attacker_models_only",
                    "placed_alive_target_models_only",
                ):
                    value = keywords.get(keyword_name)
                    assert isinstance(value, ast.Constant), (
                        f"{path.relative_to(ROOT)}:{node.lineno} must explicitly pass "
                        f"{keyword_name}"
                    )
                    assert value.value is living_only, (
                        f"{path.relative_to(ROOT)}:{node.lineno} must pass "
                        f"{keyword_name}={living_only}"
                    )
            if node.func.id == "unit_has_line_of_sight_to_target":
                los_call_count += 1
                value = keywords.get("placed_alive_models_only")
                assert isinstance(value, ast.Constant), (
                    f"{path.relative_to(ROOT)}:{node.lineno} must explicitly pass "
                    "placed_alive_models_only"
                )
                assert type(value.value) is bool, (
                    f"{path.relative_to(ROOT)}:{node.lineno} must explicitly pass "
                    "placed_alive_models_only"
                )
                if value.value is False:
                    physical_los_calls.append((path, node.lineno))

    assert range_call_count > 0
    assert los_call_count > 0
    assert observed_range_consumers == living_range_consumers | present_range_consumers
    assert len(physical_los_calls) == len(present_los_consumers)
    assert {path for path, _ in physical_los_calls} == present_los_consumers

    stratagem_visibility = _function_node(
        path=STRATAGEMS_GEOMETRY,
        function_name="_visible_enemy_target_is_visible_and_in_range",
    )
    stratagem_los_calls = tuple(
        node
        for node in ast.walk(stratagem_visibility)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "unit_has_line_of_sight_to_target"
    )
    assert len(stratagem_los_calls) == 1
    stratagem_keywords = {keyword.arg: keyword.value for keyword in stratagem_los_calls[0].keywords}
    explicit_physical = stratagem_keywords.get("placed_alive_models_only")
    assert isinstance(explicit_physical, ast.Constant)
    assert explicit_physical.value is False


def test_p06a_all_line_of_sight_blockers_use_the_shared_one_millimeter_corridor() -> None:
    visibility_source = VISIBILITY.read_text(encoding="utf-8")
    query_source = VISIBILITY_QUERY.read_text(encoding="utf-8")
    terrain_area_source = TERRAIN_AREA_VISIBILITY.read_text(encoding="utf-8")

    assert "line_of_sight_corridor_intersects_terrain_volume" in query_source
    assert "line_of_sight_corridor_intersects_model" in query_source
    assert "corridor_bounds_overlap" in query_source
    assert "model_visibility_prism" in query_source
    assert "terrain_visibility_prism" in query_source
    assert "resolve_visibility_pair" in visibility_source
    assert "polygon_visibility_prism" in visibility_source
    assert "model_visibility_prism" in visibility_source
    assert "terrain_visibility_prism" in visibility_source
    assert "_sample_rays_for_target" not in visibility_source
    assert "line_of_sight_corridor_intersects_polygon_union" in terrain_area_source

    forbidden_zero_width_calls = (
        "blocks_line_segment(",
        "segment_intersects_model_footprint(",
        "segment_intersects_polygon(",
        "segment_intersects_polygon_union(",
        "segment_intersects_terrain_footprint(",
    )
    for path, source in (
        (VISIBILITY, visibility_source),
        (VISIBILITY_QUERY, query_source),
        (TERRAIN_AREA_VISIBILITY, terrain_area_source),
    ):
        assert not any(marker in source for marker in forbidden_zero_width_calls), (
            f"{path.relative_to(ROOT)} bypasses the shared visibility corridor."
        )

    forbidden_engine_geometry_imports = {
        "warhammer40k_core.geometry.shapely_backend",
        "warhammer40k_core.geometry.visibility_corridor",
        "warhammer40k_core.geometry.visibility_query",
        "warhammer40k_core.geometry.continuous_visibility",
        "warhammer40k_core.geometry.visibility_formulas",
        "warhammer40k_core.geometry.visibility_planar",
        "warhammer40k_core.geometry.visibility_exact",
        "warhammer40k_core.geometry.visibility_certificates",
        "warhammer40k_core.geometry.visibility_witnesses",
        "warhammer40k_core.geometry.visibility_occlusion",
    }
    engine_bypasses: list[str] = []
    for path in sorted(ENGINE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module in forbidden_engine_geometry_imports
            ):
                engine_bypasses.append(f"{path.relative_to(ROOT)}:{node.lineno}")
            if isinstance(node, ast.Import):
                for imported in node.names:
                    if imported.name in forbidden_engine_geometry_imports:
                        engine_bypasses.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert engine_bypasses == []


class _DirectEngagementRangeCallVisitor(ast.NodeVisitor):
    def __init__(self, *, path: Path) -> None:
        self._relative_path = path.relative_to(ROOT).as_posix()
        self._function_names: list[str] = []
        self.calls: Counter[tuple[str, str]] = Counter()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._function_names.append(node.name)
        self.generic_visit(node)
        self._function_names.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._function_names.append(node.name)
        self.generic_visit(node)
        self._function_names.pop()

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Attribute) and node.func.attr == (
            "is_within_engagement_range"
        ):
            function_name = self._function_names[-1] if self._function_names else "<module>"
            self.calls[(self._relative_path, function_name)] += 1
        self.generic_visit(node)


def _direct_call_names(function: ast.FunctionDef) -> set[str]:
    return {
        node.func.id
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }


def _function_node(*, path: Path, function_name: str) -> ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    matches = tuple(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == function_name
    )
    assert len(matches) == 1, f"Expected exactly one {function_name} in {path}."
    return matches[0]


def test_scout_validation_and_mutation_share_rules_unit_placement_authority() -> None:
    tree = ast.parse((ENGINE / "scout_movement.py").read_text(encoding="utf-8"))
    for name in ("resolve_scout_move", "apply_scout_move"):
        owner = next(
            node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name
        )
        calls = [node for node in ast.walk(owner) if isinstance(node, ast.Call)]
        assert any(
            isinstance(call.func, ast.Attribute)
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "RulesUnitPlacement"
            and call.func.attr == "from_battlefield"
            for call in calls
        ), name
        assert not any(
            isinstance(call.func, ast.Attribute)
            and call.func.attr in {"unit_placement_by_id", "unit_placement_or_none"}
            for call in calls
        ), f"{name} must not treat a rules-unit ID as a physical component ID"
