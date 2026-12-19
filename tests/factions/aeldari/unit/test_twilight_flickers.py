"""December pack Twilight Flickers: Stealth, enhancements, and stratagem effects."""

import importlib
from typing import cast

import pytest

from tests.unit_keyword_helpers import with_unit_keywords
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import BaseSizeDefinition
from warhammer40k_core.core.model_keywords import ModelKeywordAssignment
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import (
    AttackProfile,
    DamageProfile,
    RangeProfile,
    WeaponKeyword,
    WeaponProfile,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition, EnhancementAssignment
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldRuntimeState,
    ModelPlacement,
    PlacedArmy,
    UnitPlacement,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.effects import PersistingEffect
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectContext,
    apply_enhancement_effects,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.activation import (
    RuntimeContentActivation,
    RuntimeEnhancementAssignment,
)
from warhammer40k_core.engine.faction_content.bundle import (
    RuntimeContentBundle,
    RuntimeContentContribution,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.list_validation import DetachmentSelection
from warhammer40k_core.engine.model_ability_grants import ModelAbilityGrantContext
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, GameLifecycleStage
from warhammer40k_core.engine.rule_execution import RuleExecutionContext, execute_rule_ir
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_weapon_ability_granted_profile
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stealth import rules_unit_stealth_sources
from warhammer40k_core.engine.stratagems_model import GENERIC_RULE_IR_STRATAGEM_HANDLER_ID
from warhammer40k_core.engine.unit_abilities import (
    scouts_distance_inches_from_descriptor,
    unit_has_fights_first,
)
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance
from warhammer40k_core.engine.unit_state import StartingStrengthRecord
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_acrobatic_detachments as acrobatic,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_generic_ir_support_2026_27 as generic_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_execution_2026_27 import (
    Phase17FExecutionStatus,
    phase17f_execution_package,
)

_FLICKERS = (
    "warhammer40k_core.engine.faction_content.warhammer_40000_11th"
    ".aeldari.detachments.twilight_flickers"
)
enhancements = importlib.import_module(f"{_FLICKERS}.enhancements")
manifest = importlib.import_module(f"{_FLICKERS}.manifest")
rule = importlib.import_module(f"{_FLICKERS}.rule")
stratagems = importlib.import_module(f"{_FLICKERS}.stratagems")
construction_constraints_for = acrobatic.construction_constraints_for
ACROBATIC_DETACHMENT_IDS = acrobatic.ACROBATIC_DETACHMENT_IDS

PLAYER = "player-a"
TROUPE_ID = "army-a:troupe"
VEHICLE_ID = "army-a:starweaver"
GUARDIAN_ID = "army-a:guardians"


def test_twilight_execution_records_match_shipped_consumers() -> None:
    contribution: RuntimeContentContribution = manifest.runtime_contribution()
    (grant,) = contribution.model_ability_grant_bindings
    native: dict[str | None, str] = {
        None: grant.modifier_id,
        **{b.enhancement_id: b.effect_id for b in contribution.enhancement_effect_bindings},
    }
    definitions = {
        item.definition.stratagem_id: item.definition for item in contribution.stratagem_records
    }
    records = [
        row
        for row in phase17f_execution_package().execution_records
        if row.faction_id == "aeldari" and row.detachment_id == "twilight-flickers"
    ]
    assert len(records) == 6
    assert len(native) == len(definitions) == 3
    assert {row.rule_id for row in records} == native.keys() | definitions.keys()
    for row in records:
        assert row.handler_id is None
        if row.rule_id in native:
            assert row.execution_status is Phase17FExecutionStatus.EXECUTABLE_RUNTIME_BINDING
            assert row.runtime_consumer_ids == (native[row.rule_id],)
            assert row.rule_ir_hash is None
        else:
            assert row.rule_id is not None
            definition = definitions[row.rule_id]
            assert definition.handler_id == GENERIC_RULE_IR_STRATAGEM_HANDLER_ID
            assert row.execution_status is Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR
            assert row.runtime_consumer_ids == (definition.source_id,)
            ir = generic_ir.generic_rule_ir_by_coverage_descriptor_id(row.coverage_descriptor_id)
            assert ir.ir_hash() == row.rule_ir_hash
            assert ir.to_payload() == _json_object(definition.effect_payload, "effect")["rule_ir"]


def test_acrobatic_constraint_prohibits_the_other_december_cards() -> None:
    (constraint,) = construction_constraints_for(
        faction_id="aeldari", detachment_id="twilight-flickers"
    )
    assert constraint.detachment_selector is not None
    assert constraint.detachment_selector.detachment_ids == tuple(
        item for item in ACROBATIC_DETACHMENT_IDS if item != "twilight-flickers"
    )
    assert construction_constraints_for(faction_id="aeldari", detachment_id="warhost") == ()


def test_dance_of_distortion_grants_stealth_only_to_harlequins() -> None:
    state = _state()
    bundle = _bundle(state)
    troupe = rules_unit_view_by_id(state=state, unit_instance_id=TROUPE_ID)
    guardians = rules_unit_view_by_id(state=state, unit_instance_id=GUARDIAN_ID)

    assert (
        rules_unit_stealth_sources(
            state=state,
            target_unit_instance_id=TROUPE_ID,
            runtime_modifier_registry=bundle.runtime_modifier_registry,
        )
        is not None
    )
    assert (
        rules_unit_stealth_sources(
            state=state,
            target_unit_instance_id=GUARDIAN_ID,
            runtime_modifier_registry=bundle.runtime_modifier_registry,
        )
        is None
    )
    assert rule.dance_of_distortion_model_ids(ModelAbilityGrantContext(state, troupe)) == (
        troupe.own_models[0].model_instance_id,
    )
    assert rule.dance_of_distortion_model_ids(ModelAbilityGrantContext(state, guardians)) == ()


def test_second_acrobatic_detachment_is_rejected() -> None:
    state = _state(extra_detachments=("fateful-performance",))
    troupe = rules_unit_view_by_id(state=state, unit_instance_id=TROUPE_ID)
    with pytest.raises(GameLifecycleError, match="Acrobatic"):
        rule.dance_of_distortion_model_ids(ModelAbilityGrantContext(state, troupe))


def test_shadowfall_masks_and_prelude_performer_grant_core_abilities() -> None:
    masks_unit = _granted_unit(enhancements.MASKS_ID, "assignment:shadowfall-masks")
    assert unit_has_fights_first(masks_unit)
    prelude_unit = _granted_unit(enhancements.PRELUDE_ID, "assignment:prelude-performer")
    scouts = tuple(
        ability for ability in prelude_unit.datasheet_abilities if ability.ability_id == "000008344"
    )
    assert scouts_distance_inches_from_descriptor(scouts[0]) == 6.0


def _granted_unit(enhancement_id: str, source_id: str) -> UnitInstance:
    assignment = EnhancementAssignment(
        model_profile_id="troupe-profile",
        model_index=1,
        enhancement_id=enhancement_id,
        target_unit_selection_id="troupe",
        source_id=source_id,
    )
    state = _state(assignments=(assignment,))
    apply_enhancement_effects(
        state=state,
        registry=_bundle(state).enhancement_effect_registry,
        decisions=DecisionController(),
    )
    return rules_unit_view_by_id(state=state, unit_instance_id=TROUPE_ID).components[0].unit


def test_prelude_performer_rejects_a_non_harlequin_bearer() -> None:
    state = _state()
    army = state.army_definition_for_player(PLAYER)
    assert army is not None
    guardians = next(unit for unit in army.units if unit.unit_instance_id == GUARDIAN_ID)
    with pytest.raises(GameLifecycleError, match="Harlequins"):
        enhancements.prelude_performer(
            EnhancementEffectContext(
                state=state,
                army=army,
                assignment=EnhancementAssignment(
                    model_profile_id="guardian-profile",
                    model_index=1,
                    enhancement_id=enhancements.PRELUDE_ID,
                    target_unit_selection_id="guardians",
                    source_id="assignment:prelude-performer",
                ),
                target_unit=guardians,
            )
        )


def test_stratagems_cost_one_and_apply_lance_secure_and_move() -> None:
    records = {
        record.definition.stratagem_id: record
        for record in stratagems.runtime_contribution().stratagem_records
    }
    assert {record.definition.command_point_cost for record in records.values()} == {1}
    assert records["presaged-rehearsal"].definition.target_spec.required_keywords == ("TROUPE",)
    assert records["phantasmal-mirage"].definition.target_spec.required_faction_keywords == (
        "HARLEQUINS",
    )

    state = _state()
    decisions = DecisionController()
    _execute(state, decisions, records["presaged-rehearsal"].definition.effect_payload, TROUPE_ID)
    effect = state.persisting_effects_for_unit(TROUPE_ID)[0]
    restored = type(effect).from_payload(effect.to_payload())
    assert restored.to_payload() == effect.to_payload()
    parameter_map = _effect_parameters(effect)
    assert parameter_map["weapon_ability"] == "Lance"
    profile = rule_ir_weapon_ability_granted_profile(
        parameters=parameter_map,
        profile=_melee_profile(),
        source_id=effect.source_rule_id,
        source_instance_id=effect.effect_id,
    )
    assert WeaponKeyword.LANCE in profile.keywords

    state = _state()
    _execute(
        state,
        DecisionController(),
        records["captivating-performance"].definition.effect_payload,
        TROUPE_ID,
    )
    secured = state.persisting_effects_for_unit(TROUPE_ID)[0]
    secured_parameters = _effect_parameters(secured)
    assert secured_parameters["sticky_effect_kind"] == "secured"
    assert secured.expiration.expiration_kind.value == "end_of_battle"

    state = _state()
    _execute(
        state,
        DecisionController(),
        records["phantasmal-mirage"].definition.effect_payload,
        VEHICLE_ID,
    )
    kinds = {
        value
        for effect in state.persisting_effects_for_unit(VEHICLE_ID)
        for key, value in _effect_parameters(effect).items()
        if key in {"ability", "effect_kind"} and type(value) is str
    }
    assert "triggered_normal_move" in kinds
    assert "phantasmal_mirage_charge_forbidden" in kinds


def _effect_parameters(effect: PersistingEffect) -> dict[str, JsonValue]:
    payload = _json_object(effect.effect_payload, "persisting effect")
    rule_effect = _json_object(payload.get("effect"), "effect")
    raw_parameters = rule_effect.get("parameters")
    if not isinstance(raw_parameters, list):
        raise TypeError("generic RuleIR effect must include parameters")
    parameters: dict[str, JsonValue] = {}
    for raw_parameter in raw_parameters:
        if not isinstance(raw_parameter, dict):
            raise TypeError("generic RuleIR effect parameter must be an object")
        key = raw_parameter.get("key")
        if type(key) is not str:
            raise AssertionError("generic RuleIR effect parameter requires key")
        parameters[key] = raw_parameter.get("value")
    return parameters


def _json_object(value: JsonValue | None, label: str) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise TypeError(f"{label} must be an object")
    return value


def _execute(
    state: GameState, decisions: DecisionController, payload: JsonValue, unit_id: str
) -> None:
    rule_payload = _json_object(payload, "stratagem effect").get("rule_ir")
    if not isinstance(rule_payload, dict):
        raise TypeError("stratagem effect requires rule_ir")
    rule_ir = RuleIR.from_payload(cast(RuleIRPayload, rule_payload))
    execute_rule_ir(
        rule_ir=rule_ir,
        context=RuleExecutionContext(
            game_id=state.game_id,
            player_id=PLAYER,
            battle_round=1,
            phase=BattlePhase.FIGHT,
            active_player_id=PLAYER,
            source_unit_instance_id=unit_id,
            target_unit_instance_ids=(unit_id,),
            state=state,
            event_log=decisions.event_log,
        ),
    )


def _bundle(state: GameState) -> RuntimeContentBundle:
    armies = tuple(state.army_definitions)
    army = armies[0]
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    return RuntimeContentBundle.from_contributions(
        activation=RuntimeContentActivation(
            selected_faction_ids=("aeldari",),
            selected_detachment_ids=army.detachment_selection.detachment_ids,
            selected_enhancement_ids=tuple(
                sorted(item.enhancement_id for item in army.enhancement_assignments)
            ),
            selected_stratagem_ids=army.detachment_selection.stratagem_ids,
            selected_datasheet_ids=tuple(sorted(unit.datasheet_id for unit in army.units)),
            selected_wargear_ids=(),
            selected_weapon_profile_ids=(),
            selected_weapon_keywords=(),
            loaded_unit_instance_ids=tuple(sorted(unit.unit_instance_id for unit in army.units)),
            selected_enhancement_assignments=tuple(
                RuntimeEnhancementAssignment(
                    bearer_model_instance_id=(
                        f"{army.army_id}:{item.target_unit_selection_id}:"
                        f"{item.model_profile_id}:{item.model_index:03d}"
                    ),
                    assignment_id=(
                        f"{army.army_id}:{item.enhancement_id}:{item.target_unit_selection_id}"
                    ),
                    player_id=army.player_id,
                    army_id=army.army_id,
                    enhancement_id=item.enhancement_id,
                    target_unit_selection_id=item.target_unit_selection_id,
                    bearer_unit_instance_id=f"{army.army_id}:{item.target_unit_selection_id}",
                    source_id=item.source_id,
                )
                for item in army.enhancement_assignments
            ),
            selected_execution_record_ids=(),
        ),
        armies=armies,
        catalog=catalog,
        contributions=(manifest.runtime_contribution(),),
    )


def _state(
    *,
    assignments: tuple[EnhancementAssignment, ...] = (),
    extra_detachments: tuple[str, ...] = (),
) -> GameState:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    ruleset = RulesetDescriptor.warhammer_40000_eleventh()
    troupe = _unit(TROUPE_ID, "troupe", ("TROUPE", "INFANTRY"), ("AELDARI", "HARLEQUINS"))
    vehicle = _unit(VEHICLE_ID, "starweaver", ("VEHICLE", "FLY"), ("AELDARI", "HARLEQUINS"))
    guardians = _unit(GUARDIAN_ID, "guardians", ("INFANTRY",), ("AELDARI", "ASURYANI"))
    army = ArmyDefinition(
        army_id="army-a",
        player_id=PLAYER,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection(
            faction_id="aeldari",
            detachment_ids=("twilight-flickers", *extra_detachments),
            enhancement_ids=(enhancements.MASKS_ID, enhancements.PRELUDE_ID),
            stratagem_ids=("presaged-rehearsal", "captivating-performance", "phantasmal-mirage"),
        ),
        force_disposition_id="take-and-hold",
        units=(troupe, vehicle, guardians),
        enhancement_assignments=assignments,
    )
    phases = tuple(ruleset.battle_phase_sequence.phases)
    return GameState(
        game_id="twilight-flickers-game",
        ruleset_descriptor_hash=ruleset.descriptor_hash,
        stage=GameLifecycleStage.BATTLE,
        setup_sequence=tuple(ruleset.setup_sequence.steps),
        battle_phase_sequence=phases,
        player_ids=(PLAYER, "player-b"),
        turn_order=(PLAYER, "player-b"),
        tactical_secondary_draw_count=2,
        setup_step_index=None,
        battle_phase_index=phases.index(BattlePhase.FIGHT),
        battle_round=1,
        active_player_id=PLAYER,
        army_definitions=[army],
        starting_strength_records=[
            StartingStrengthRecord.from_unit(player_id=PLAYER, unit=unit)
            for unit in (troupe, vehicle, guardians)
        ],
        battlefield_state=BattlefieldRuntimeState(
            battlefield_id="battlefield-alpha",
            battlefield_width_inches=60.0,
            battlefield_depth_inches=44.0,
            placed_armies=(
                PlacedArmy(
                    army_id="army-a",
                    player_id=PLAYER,
                    unit_placements=tuple(
                        _placement(unit, x)
                        for unit, x in ((troupe, 0.0), (vehicle, 4.0), (guardians, 8.0))
                    ),
                ),
            ),
        ),
    )


def _unit(
    unit_id: str, datasheet_id: str, keywords: tuple[str, ...], faction_keywords: tuple[str, ...]
) -> UnitInstance:
    model = ModelInstance(
        keyword_assignment=ModelKeywordAssignment(
            datasheet_id=datasheet_id,
            model_profile_id=f"{datasheet_id}-profile",
            keywords=(),
            faction_keywords=(),
            source_ids=(f"source:{datasheet_id}",),
        ),
        model_instance_id=f"{unit_id}:model",
        datasheet_id=datasheet_id,
        model_profile_id=f"{datasheet_id}-profile",
        name=datasheet_id,
        characteristics=(
            CharacteristicValue.from_raw(Characteristic.WOUNDS, 1),
            CharacteristicValue.from_raw(Characteristic.LEADERSHIP, 6),
        ),
        base_size=BaseSizeDefinition.circular(32.0),
        geometry=ModelGeometry.from_base_size(
            BaseSizeDefinition.circular(32.0),
            keywords=keywords,
            geometry_source_id=f"{datasheet_id}-profile",
        ),
        starting_wounds=1,
        wounds_remaining=1,
        wargear_ids=(),
        source_ids=(f"source:{datasheet_id}",),
    )
    return with_unit_keywords(
        UnitInstance(
            unit_instance_id=unit_id,
            datasheet_id=datasheet_id,
            name=datasheet_id,
            datasheet_abilities=(),
            datasheet_source_ids=(f"source:{datasheet_id}",),
            own_models=(model,),
            wargear_selections=(),
        ),
        keywords=keywords,
        faction_keywords=faction_keywords,
    )


def _placement(unit: UnitInstance, x: float) -> UnitPlacement:
    return UnitPlacement(
        army_id="army-a",
        player_id=PLAYER,
        unit_instance_id=unit.unit_instance_id,
        model_placements=(
            ModelPlacement(
                army_id="army-a",
                player_id=PLAYER,
                unit_instance_id=unit.unit_instance_id,
                model_instance_id=unit.own_models[0].model_instance_id,
                pose=Pose.at(x=x, y=0.0, facing_degrees=0.0),
            ),
        ),
    )


def _melee_profile() -> WeaponProfile:
    return WeaponProfile(
        profile_id="troupe-blade",
        name="Troupe blade",
        range_profile=RangeProfile.melee(),
        attack_profile=AttackProfile.fixed(3),
        skill=CharacteristicValue.from_raw(Characteristic.WEAPON_SKILL, 3),
        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 4),
        armor_penetration=CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, -1),
        damage_profile=DamageProfile.fixed(1),
        keywords=(),
    )
