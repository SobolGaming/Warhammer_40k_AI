from __future__ import annotations

import copy
import hashlib
from typing import NotRequired, TypedDict, cast

from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.battlefield_projection import (
    BattlefieldViewPayload,
    authoritative_geometry_hash,
    project_battlefield_view,
)
from warhammer40k_core.adapters.characteristic_projection import (
    CharacteristicDisplayPayload as CharacteristicDisplayPayload,
)
from warhammer40k_core.adapters.characteristic_projection import (
    RedactionDisplayPayload as RedactionDisplayPayload,
)
from warhammer40k_core.adapters.characteristic_projection import (
    characteristic_display_payload as _characteristic_display_payload,
)
from warhammer40k_core.adapters.characteristic_projection import (
    visible_redaction as _visible_redaction,
)
from warhammer40k_core.adapters.external_contract import (
    DECISION_REQUEST_VIEW_SCHEMA_VERSION,
)
from warhammer40k_core.adapters.redaction import (
    HIDDEN_REQUEST_ID,
    battle_formation_declarations_are_unresolved,
    decision_request_hidden_from_context,
    public_army_roster_payload,
    public_decision_request_payload,
    public_primary_rules_unit_turn_start_snapshots,
    public_victory_point_ledger_payload,
    redacted_decision_type_for_hidden_viewer,
    secondary_visibility_viewer_player_id,
    viewer_identity_map,
    visible_army_units,
)
from warhammer40k_core.adapters.viewer_identity import ViewerIdentityMap
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.datasheet import BaseSizeDefinition, DatasheetAbilityDescriptor
from warhammer40k_core.core.random_profile_values import (
    ProfileCharacteristicValue,
    RandomProfileValue,
)
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.decision_request import (
    DecisionOptionPayload,
    DecisionRequest,
    DecisionRequestPayload,
)
from warhammer40k_core.engine.dice_result_override_descriptors import (
    dice_result_override_descriptors_for_abilities,
)
from warhammer40k_core.engine.event_log import JsonValue, canonical_json, validate_json_value
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.interaction_metadata import (
    InteractionAnnotatedDecisionRequestPayload,
    InteractionDescriptorPayload,
    InteractionKind,
    interaction_descriptor_for_request,
    nested_interaction_request_payloads,
    parameterized_proposal_request_payload,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.objective_control import model_objective_control_characteristic
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_mission_state import (
    PrimaryMissionProgressStatePayload,
)
from warhammer40k_core.engine.primary_turn_start_evidence import (
    PrimaryRulesUnitTurnStartSnapshotPayload,
)
from warhammer40k_core.engine.rules_units import rules_unit_is_battle_shocked, rules_unit_view_by_id
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance
from warhammer40k_core.engine.unit_resource_state import (
    unit_resource_starting_total,
    unit_resource_total,
)

PROJECTION_SCHEMA_VERSION = "game-view-v14-viewer-identities"
RULES_CATALOG_VIEW_SCHEMA_VERSION = "rules-catalog-view-v2"

_DATACARD_CHARACTERISTICS: tuple[tuple[Characteristic, str], ...] = (
    (Characteristic.MOVEMENT, "M"),
    (Characteristic.TOUGHNESS, "T"),
    (Characteristic.SAVE, "SV"),
    (Characteristic.INVULNERABLE_SAVE, "InSv"),
    (Characteristic.WOUNDS, "W"),
    (Characteristic.LEADERSHIP, "LD"),
    (Characteristic.OBJECTIVE_CONTROL, "OC"),
)


class DecisionRequestViewPayload(TypedDict):
    schema_version: str
    request_id: str
    decision_type: str
    actor_id: str | None
    payload: JsonValue
    options: list[DecisionOptionPayload]
    is_parameterized: bool
    interaction: InteractionDescriptorPayload | None


class RulesCatalogReferencePayload(TypedDict):
    projection_schema: str
    catalog_id: str
    ruleset_id: JsonValue
    source_package_id: str
    source_hash: str


class BaseSizeDisplayPayload(TypedDict):
    base_size_id: str
    kind: str
    diameter_mm: float | None
    length_mm: float | None
    width_mm: float | None


class DatasheetAbilityDisplayPayload(TypedDict):
    ability_id: str
    datasheet_id: str
    display_name: str
    source_id: str
    support: str
    timing_tags: list[str]
    parameter_tokens: list[str]
    profile: JsonValue


class DatasheetDisplayPayload(TypedDict):
    datasheet_id: str
    display_name: str
    content_scope: str
    keywords: list[str]
    faction_keywords: list[str]
    model_profile_ids: list[str]
    wargear_option_ids: list[str]
    abilities: list[DatasheetAbilityDisplayPayload]
    source_ids: list[str]


class ModelProfileDisplayPayload(TypedDict):
    model_profile_id: str
    datasheet_id: str
    display_name: str
    base_size_id: str
    base_characteristics: dict[str, JsonValue]
    source_ids: list[str]


class WeaponProfileDisplayPayload(TypedDict):
    weapon_profile_id: str
    wargear_id: str
    display_name: str
    profile: JsonValue


class WargearDisplayPayload(TypedDict):
    wargear_id: str
    display_name: str
    weapon_profile_ids: list[str]
    profile: JsonValue


class FactionDisplayPayload(TypedDict):
    faction_id: str
    display_name: str
    content_scope: str
    faction_keywords: list[str]
    army_rule_ids: list[str]
    source_ids: list[str]


class DetachmentDisplayPayload(TypedDict):
    detachment_id: str
    display_name: str
    faction_id: str
    content_scope: str
    enhancement_ids: list[str]
    stratagem_ids: list[str]
    source_ids: list[str]


class ArmyRuleDisplayPayload(TypedDict):
    army_rule_id: str
    display_name: str
    source_id: str
    content_scope: str
    ability_descriptor_ids: list[str]


class StratagemDisplayPayload(TypedDict):
    stratagem_id: str
    display_name: str
    source_id: str
    content_scope: str
    command_point_cost: int
    timing_tags: list[str]
    ability_descriptor_ids: list[str]


class EnhancementDisplayPayload(TypedDict):
    enhancement_id: str
    display_name: str
    source_id: str
    content_scope: str
    points: int | None
    subtypes: list[str]


class WargearOptionDisplayPayload(TypedDict):
    option_id: str
    datasheet_id: str
    model_profile_id: str
    default_wargear_ids: list[str]
    allowed_wargear_ids: list[str]
    min_selections: int
    max_selections: int


class RulesCatalogViewPayload(TypedDict):
    projection_schema: str
    catalog_id: str
    ruleset_id: JsonValue
    source_package_id: str
    source_hash: str
    datasheet_display_by_id: dict[str, DatasheetDisplayPayload]
    model_profile_display_by_id: dict[str, ModelProfileDisplayPayload]
    wargear_display_by_id: dict[str, WargearDisplayPayload]
    weapon_profile_display_by_id: dict[str, WeaponProfileDisplayPayload]
    faction_display_by_id: dict[str, FactionDisplayPayload]
    detachment_display_by_id: dict[str, DetachmentDisplayPayload]
    army_rule_display_by_id: dict[str, ArmyRuleDisplayPayload]
    stratagem_display_by_id: dict[str, StratagemDisplayPayload]
    enhancement_display_by_id: dict[str, EnhancementDisplayPayload]
    wargear_option_display_by_id: dict[str, WargearOptionDisplayPayload]
    base_size_display_by_id: dict[str, BaseSizeDisplayPayload]


class SourceMetadataDisplayPayload(TypedDict):
    catalog_id: str
    source_package_id: str
    source_ids: list[str]


class ModifierTargetDisplayPayload(TypedDict):
    target_kind: str
    model_instance_id: str
    characteristic: str
    characteristic_label: str


class VisibleModifierDisplayPayload(TypedDict):
    modifier_id: str
    source_kind: str
    source_id: str
    target: ModifierTargetDisplayPayload
    applies_status: str
    public_label: str
    operation_text: str


class UnitResourceDisplayPayload(TypedDict):
    resource_kind: str
    starting_amount: int
    remaining_amount: int


class UnitDisplayPayload(TypedDict):
    unit_instance_id: str
    owner_player_id: str | None
    visible_status: str
    unit_display_name: str | None
    datasheet_id: str | None
    source_metadata: SourceMetadataDisplayPayload | None
    keywords: list[str]
    faction_keywords: list[str]
    model_instance_ids: list[str]
    selected_wargear_ids: list[str]
    resources: list[UnitResourceDisplayPayload]
    redaction: RedactionDisplayPayload


class ModelDisplayPayload(TypedDict):
    keywords: list[str]
    faction_keywords: list[str]
    keyword_source_ids: list[str]
    model_instance_id: str
    unit_instance_id: str
    datasheet_id: str | None
    model_profile_id: str | None
    model_profile_name: str | None
    visible_status: str
    model_display_name: str | None
    wargear_ids: list[str]
    base_size: BaseSizeDisplayPayload | None
    geometry: JsonValue
    wounds_remaining: int | None
    starting_wounds: int | None
    base_characteristics: dict[str, CharacteristicDisplayPayload]
    current_characteristics: dict[str, CharacteristicDisplayPayload]
    visible_modifiers: list[VisibleModifierDisplayPayload]
    source_metadata: SourceMetadataDisplayPayload | None
    redaction: RedactionDisplayPayload


class GameViewPayload(TypedDict):
    public_army_rosters: NotRequired[list[dict[str, JsonValue]]]
    projection_schema: str
    projection_state_hash: str
    rules_catalog: RulesCatalogReferencePayload
    viewer_role: str
    viewer_player_id: str | None
    game_id: str
    stage: str
    battle_round: int
    active_player_id: str | None
    current_setup_step: str | None
    current_battle_phase: str | None
    player_ids: list[str]
    battlefield_state: JsonValue
    battlefield_view: BattlefieldViewPayload | None
    mission_setup: JsonValue
    public_secondary_mission_choices: list[JsonValue]
    public_secondary_mission_card_states: list[JsonValue]
    primary_rules_unit_turn_start_snapshots: list[PrimaryRulesUnitTurnStartSnapshotPayload]
    primary_mission_progress_state: PrimaryMissionProgressStatePayload
    public_command_point_ledgers: list[JsonValue]
    public_victory_point_ledgers: list[JsonValue]
    public_stratagem_use_records: list[JsonValue]
    unit_display_by_id: dict[str, UnitDisplayPayload]
    model_display_by_id: dict[str, ModelDisplayPayload]
    pending_decision: DecisionRequestViewPayload | None
    pending_proposal: JsonValue
    nested_interaction_requests: list[InteractionAnnotatedDecisionRequestPayload]


def project_rules_catalog_view(*, catalog: ArmyCatalog) -> RulesCatalogViewPayload:
    if type(catalog) is not ArmyCatalog:
        raise GameLifecycleError("Rules catalog projection requires an ArmyCatalog.")
    base_size_display_by_id: dict[str, BaseSizeDisplayPayload] = {}
    model_profile_display_by_id: dict[str, ModelProfileDisplayPayload] = {}
    datasheet_display_by_id: dict[str, DatasheetDisplayPayload] = {}
    wargear_option_display_by_id: dict[str, WargearOptionDisplayPayload] = {}
    wargear_display_by_id: dict[str, WargearDisplayPayload] = {}
    weapon_profile_display_by_id: dict[str, WeaponProfileDisplayPayload] = {}

    for datasheet in catalog.datasheets:
        model_profile_ids: list[str] = []
        wargear_option_ids: list[str] = []
        for profile in datasheet.model_profiles:
            base_size_id = _base_size_id(profile.model_profile_id)
            model_profile_display: ModelProfileDisplayPayload = {
                "model_profile_id": profile.model_profile_id,
                "datasheet_id": datasheet.datasheet_id,
                "display_name": profile.name,
                "base_size_id": base_size_id,
                "base_characteristics": _datacard_characteristics(profile.characteristics),
                "source_ids": list(profile.source_ids),
            }
            _insert_unique(
                base_size_display_by_id,
                base_size_id,
                _base_size_display(base_size_id=base_size_id, base_size=profile.base_size),
                field_name="base_size_display_by_id",
            )
            _insert_unique(
                model_profile_display_by_id,
                profile.model_profile_id,
                model_profile_display,
                field_name="model_profile_display_by_id",
            )
            model_profile_ids.append(profile.model_profile_id)
        for option in datasheet.wargear_options:
            wargear_option_display: WargearOptionDisplayPayload = {
                "option_id": option.option_id,
                "datasheet_id": datasheet.datasheet_id,
                "model_profile_id": option.model_profile_id,
                "default_wargear_ids": list(option.default_wargear_ids),
                "allowed_wargear_ids": list(option.allowed_wargear_ids),
                "min_selections": option.min_selections,
                "max_selections": option.max_selections,
            }
            _insert_unique(
                wargear_option_display_by_id,
                option.option_id,
                wargear_option_display,
                field_name="wargear_option_display_by_id",
            )
            wargear_option_ids.append(option.option_id)
        datasheet_display_by_id[datasheet.datasheet_id] = {
            "datasheet_id": datasheet.datasheet_id,
            "display_name": datasheet.name,
            "content_scope": datasheet.content_scope.value,
            "keywords": list(datasheet.effective_keywords),
            "faction_keywords": list(datasheet.keywords.faction_keywords),
            "model_profile_ids": sorted(model_profile_ids),
            "wargear_option_ids": sorted(wargear_option_ids),
            "abilities": [
                {
                    "ability_id": ability.ability_id,
                    "datasheet_id": datasheet.datasheet_id,
                    "display_name": ability.name,
                    "source_id": ability.source_id,
                    "support": ability.support.value,
                    "timing_tags": list(ability.timing_tags),
                    "parameter_tokens": list(ability.parameter_tokens),
                    "profile": validate_json_value(_datasheet_ability_display_profile(ability)),
                }
                for ability in datasheet.abilities
            ],
            "source_ids": list(datasheet.source_ids),
        }

    for item in catalog.wargear:
        wargear_display: WargearDisplayPayload = {
            "wargear_id": item.wargear_id,
            "display_name": item.name,
            "weapon_profile_ids": [profile.profile_id for profile in item.weapon_profiles],
            "profile": validate_json_value(item.to_payload()),
        }
        _insert_unique(
            wargear_display_by_id,
            item.wargear_id,
            wargear_display,
            field_name="wargear_display_by_id",
        )
        for weapon_profile in item.weapon_profiles:
            weapon_profile_display: WeaponProfileDisplayPayload = {
                "weapon_profile_id": weapon_profile.profile_id,
                "wargear_id": item.wargear_id,
                "display_name": weapon_profile.name,
                "profile": validate_json_value(weapon_profile.to_payload()),
            }
            _insert_unique(
                weapon_profile_display_by_id,
                weapon_profile.profile_id,
                weapon_profile_display,
                field_name="weapon_profile_display_by_id",
            )

    payload: RulesCatalogViewPayload = {
        "projection_schema": RULES_CATALOG_VIEW_SCHEMA_VERSION,
        "catalog_id": catalog.catalog_id,
        "ruleset_id": validate_json_value(catalog.ruleset_id.to_payload()),
        "source_package_id": catalog.source_package_id,
        "source_hash": _rules_catalog_source_hash(catalog),
        "datasheet_display_by_id": datasheet_display_by_id,
        "model_profile_display_by_id": model_profile_display_by_id,
        "wargear_display_by_id": wargear_display_by_id,
        "weapon_profile_display_by_id": weapon_profile_display_by_id,
        "faction_display_by_id": {
            faction.faction_id: {
                "faction_id": faction.faction_id,
                "display_name": faction.name,
                "content_scope": faction.content_scope.value,
                "faction_keywords": list(faction.faction_keywords),
                "army_rule_ids": list(faction.army_rule_ids),
                "source_ids": list(faction.source_ids),
            }
            for faction in catalog.factions
        },
        "detachment_display_by_id": {
            detachment.detachment_id: {
                "detachment_id": detachment.detachment_id,
                "display_name": detachment.name,
                "faction_id": detachment.faction_id,
                "content_scope": detachment.content_scope.value,
                "enhancement_ids": list(detachment.enhancement_ids),
                "stratagem_ids": list(detachment.stratagem_ids),
                "source_ids": list(detachment.source_ids),
            }
            for detachment in catalog.detachments
        },
        "army_rule_display_by_id": {
            rule.rule_id: {
                "army_rule_id": rule.rule_id,
                "display_name": rule.name,
                "source_id": rule.source_id,
                "content_scope": rule.content_scope.value,
                "ability_descriptor_ids": list(rule.ability_descriptor_ids),
            }
            for rule in catalog.army_rules
        },
        "stratagem_display_by_id": {
            stratagem.stratagem_id: {
                "stratagem_id": stratagem.stratagem_id,
                "display_name": stratagem.name,
                "source_id": stratagem.source_id,
                "content_scope": stratagem.content_scope.value,
                "command_point_cost": stratagem.command_point_cost,
                "timing_tags": list(stratagem.timing_tags),
                "ability_descriptor_ids": list(stratagem.ability_descriptor_ids),
            }
            for stratagem in catalog.stratagems
        },
        "enhancement_display_by_id": {
            enhancement.enhancement_id: {
                "enhancement_id": enhancement.enhancement_id,
                "display_name": enhancement.name,
                "source_id": enhancement.source_id,
                "content_scope": enhancement.content_scope.value,
                "points": enhancement.points,
                "subtypes": [subtype.value for subtype in enhancement.subtypes],
            }
            for enhancement in catalog.enhancements
        },
        "wargear_option_display_by_id": wargear_option_display_by_id,
        "base_size_display_by_id": base_size_display_by_id,
    }
    return payload


def project_game_view(
    *,
    lifecycle: GameLifecycle,
    viewer_player_id: str | None = None,
    viewer: ViewerContext | None = None,
) -> GameViewPayload:
    return project_game_view_with_history_identities(
        lifecycle=lifecycle, viewer_player_id=viewer_player_id, viewer=viewer
    )


def project_game_view_with_history_identities(
    *,
    lifecycle: GameLifecycle,
    viewer_player_id: str | None = None,
    viewer: ViewerContext | None = None,
    history_identities: ViewerIdentityMap | None = None,
) -> GameViewPayload:
    """Project fresh authority with an optional trusted session-owned history map."""
    if type(lifecycle) is not GameLifecycle:
        raise GameLifecycleError("Game projection requires a GameLifecycle.")
    state = lifecycle.state
    if state is None:
        raise GameLifecycleError("Game projection requires a started lifecycle.")
    catalog = lifecycle.config.army_catalog
    context = _validated_viewer_context(
        state=state,
        viewer_player_id=viewer_player_id,
        viewer=viewer,
    )
    domain_viewer = (
        state.player_ids[0] if context.viewer_player_id is None else context.viewer_player_id
    )
    pending_request = _pending_request(lifecycle)
    secondary_mission_choices_revealed = state.secondary_mission_choices_are_revealed()
    battlefield_payload = _public_battlefield_state_payload(state=state, viewer=context)
    mission_payload = None if state.mission_setup is None else state.mission_setup.to_payload()
    setup_step = state.current_setup_step
    battle_phase = state.current_battle_phase
    rules_catalog = _rules_catalog_reference(catalog)
    unit_display_by_id, model_display_by_id = _live_display_maps(
        state=state,
        catalog=catalog,
        viewer=context,
    )
    pending_decision_view = (
        None
        if pending_request is None
        else public_decision_request_view(pending_request, viewer=context)
    )
    pending_interaction = (
        None if pending_decision_view is None else pending_decision_view["interaction"]
    )
    battlefield_view = project_battlefield_view(
        state=state,
        visible_model_ids=frozenset(model_display_by_id),
        pending_request_id=(
            None if pending_decision_view is None else pending_decision_view["request_id"]
        ),
        selected_entity_ids=(
            () if pending_interaction is None else tuple(pending_interaction["selected_entity_ids"])
        ),
        legal_option_ids=(
            ()
            if pending_decision_view is None
            or pending_interaction is None
            or pending_interaction["interaction_kind"] != InteractionKind.ENTITY_SELECTION.value
            else tuple(option["option_id"] for option in pending_decision_view["options"])
        ),
        viewer_player_id=context.viewer_player_id,
        omniscient=context.policy.omniscient,
    )
    payload: GameViewPayload = {
        "public_army_rosters": [
            public_army_roster_payload(request=request, state=state, viewer=context)
            for request in lifecycle.config.army_muster_requests
            if any(
                army.army_id == request.army_id and army.player_id == request.player_id
                for army in state.army_definitions
            )
        ],
        "projection_schema": PROJECTION_SCHEMA_VERSION,
        "projection_state_hash": "",
        "rules_catalog": rules_catalog,
        "viewer_role": context.role.value,
        "viewer_player_id": context.viewer_player_id,
        "game_id": state.game_id,
        "stage": state.stage.value,
        "battle_round": state.battle_round,
        "active_player_id": state.active_player_id,
        "current_setup_step": None if setup_step is None else setup_step.value,
        "current_battle_phase": None if battle_phase is None else battle_phase.value,
        "player_ids": list(state.player_ids),
        "battlefield_state": validate_json_value(battlefield_payload),
        "battlefield_view": battlefield_view,
        "mission_setup": validate_json_value(mission_payload),
        "public_secondary_mission_choices": [
            validate_json_value(
                choice.to_public_payload(
                    viewer_player_id=secondary_visibility_viewer_player_id(
                        viewer=context,
                        owner_player_id=choice.player_id,
                        player_ids=state.player_ids,
                        domain_viewer_player_id=domain_viewer,
                    ),
                    secondary_mission_choices_revealed=secondary_mission_choices_revealed,
                )
            )
            for choice in state.secondary_mission_choices
        ],
        "public_secondary_mission_card_states": [
            validate_json_value(card_state_payload)
            for card_state_payload in _public_secondary_mission_card_states(
                state=state,
                viewer=context,
                domain_viewer=domain_viewer,
            )
        ],
        "primary_rules_unit_turn_start_snapshots": (
            public_primary_rules_unit_turn_start_snapshots(
                state.primary_rules_unit_turn_start_snapshots,
            )
        ),
        "primary_mission_progress_state": state.primary_mission_progress_state.to_payload(),
        "public_command_point_ledgers": [
            validate_json_value(ledger.to_payload()) for ledger in state.command_point_ledgers
        ],
        "public_victory_point_ledgers": [
            validate_json_value(
                public_victory_point_ledger_payload(
                    ledger,
                    viewer=context,
                    domain_viewer_player_id=domain_viewer,
                    secondary_mission_choices_revealed=secondary_mission_choices_revealed,
                )
            )
            for ledger in state.victory_point_ledgers
        ],
        "public_stratagem_use_records": [
            validate_json_value(record.to_payload()) for record in state.stratagem_use_records
        ],
        "unit_display_by_id": unit_display_by_id,
        "model_display_by_id": model_display_by_id,
        "pending_decision": pending_decision_view,
        "pending_proposal": None
        if pending_request is None
        else _proposal_view(pending_request, viewer=context),
        "nested_interaction_requests": (
            []
            if pending_request is None
            else _nested_interaction_request_views(pending_request, viewer=context)
        ),
    }
    identities = (
        viewer_identity_map(event_log=lifecycle.decision_controller.event_log, viewer=context)
        if history_identities is None
        else copy.deepcopy(history_identities)
    )
    if pending_request is not None and not decision_request_hidden_from_context(
        request=pending_request, viewer=context
    ):
        identities.project(public_decision_request_payload(pending_request, viewer=context))
    original_battlefield = payload["battlefield_view"]
    payload = cast(GameViewPayload, identities.project(cast(JsonValue, payload)))
    public_battlefield = payload["battlefield_view"]
    if public_battlefield is not None:
        assert original_battlefield is not None
        if (
            public_battlefield["bounds"] != original_battlefield["bounds"]
            or public_battlefield["authoritative"] != original_battlefield["authoritative"]
        ):
            public_battlefield["authoritative_geometry_hash"] = authoritative_geometry_hash(
                bounds=public_battlefield["bounds"],
                authoritative=public_battlefield["authoritative"],
            )
    payload["projection_state_hash"] = _projection_state_hash(payload)
    return payload


def _live_display_maps(
    *,
    state: GameState,
    catalog: ArmyCatalog,
    viewer: ViewerContext,
) -> tuple[dict[str, UnitDisplayPayload], dict[str, ModelDisplayPayload]]:
    unit_display_by_id: dict[str, UnitDisplayPayload] = {}
    model_display_by_id: dict[str, ModelDisplayPayload] = {}
    formation_declarations_unresolved = battle_formation_declarations_are_unresolved(state)
    for army in state.army_definitions:
        formation_state_visible = (
            viewer.policy.omniscient
            or viewer.owns_player(army.player_id)
            or not formation_declarations_unresolved
        )
        for unit in visible_army_units(
            state=state,
            army=army,
            viewer_player_id=viewer.viewer_player_id,
            omniscient=viewer.policy.omniscient,
        ):
            # Army lists and datacards are public tabletop information. Declare
            # Battle Formations secrecy belongs to the declaration choices and
            # their state/events, not to the roster identities those choices
            # reference. In particular, entering Strategic Reserves must not
            # make an opponent's unit disappear from the public roster view.
            unit_display_by_id[unit.unit_instance_id] = _unit_display_payload(
                state=state,
                catalog=catalog,
                army=army,
                unit=unit,
                visible=True,
                formation_state_visible=formation_state_visible,
            )
            for model in unit.own_models:
                model_display_by_id[model.model_instance_id] = _model_display_payload(
                    state=state,
                    catalog=catalog,
                    unit=unit,
                    model=model,
                    visible=True,
                    formation_state_visible=formation_state_visible,
                )
    return unit_display_by_id, model_display_by_id


def _public_battlefield_state_payload(
    *,
    state: GameState,
    viewer: ViewerContext,
) -> JsonValue:
    battlefield = state.battlefield_state
    if battlefield is None:
        return None
    payload = battlefield.to_payload()
    if viewer.policy.omniscient or not battle_formation_declarations_are_unresolved(state):
        return cast(JsonValue, payload)

    # Army lists remain public, but a malformed or prematurely populated
    # battlefield must not turn an unresolved battle-formation declaration
    # into a placement/state side channel. Keep only the requesting player's
    # authoritative physical state until the simultaneous declarations reveal.
    visible_player_id = viewer.viewer_player_id
    visible_model_ids = {
        model.model_instance_id
        for army in state.army_definitions
        if army.player_id == visible_player_id
        for unit in army.units
        for model in unit.own_models
    }
    payload["placed_armies"] = [
        placed_army
        for placed_army in payload["placed_armies"]
        if placed_army["player_id"] == visible_player_id
    ]
    payload["removed_model_ids"] = [
        model_id for model_id in payload["removed_model_ids"] if model_id in visible_model_ids
    ]
    return cast(JsonValue, payload)


def _unit_display_payload(
    *,
    state: GameState,
    catalog: ArmyCatalog,
    army: ArmyDefinition,
    unit: UnitInstance,
    visible: bool,
    formation_state_visible: bool,
) -> UnitDisplayPayload:
    if not visible:
        return {
            "unit_instance_id": unit.unit_instance_id,
            "owner_player_id": None,
            "visible_status": "hidden",
            "unit_display_name": None,
            "datasheet_id": None,
            "source_metadata": None,
            "keywords": [],
            "faction_keywords": [],
            "model_instance_ids": [],
            "selected_wargear_ids": [],
            "resources": [],
            "redaction": _redaction(reason="not_visible_to_viewer"),
        }
    return {
        "unit_instance_id": unit.unit_instance_id,
        "owner_player_id": army.player_id,
        "visible_status": "visible",
        "unit_display_name": unit.name,
        "datasheet_id": unit.datasheet_id,
        "source_metadata": _source_metadata(
            state=state,
            catalog=catalog,
            source_ids=unit.datasheet_source_ids,
        ),
        "keywords": list(
            rules_unit_view_by_id(state=state, unit_instance_id=unit.unit_instance_id).keywords
            if formation_state_visible
            else unit.keywords
        ),
        "faction_keywords": list(
            rules_unit_view_by_id(
                state=state, unit_instance_id=unit.unit_instance_id
            ).faction_keywords
            if formation_state_visible
            else unit.faction_keywords
        ),
        "model_instance_ids": [model.model_instance_id for model in unit.own_models],
        "selected_wargear_ids": [
            wargear_id
            for selection in unit.wargear_selections
            for wargear_id in selection.wargear_ids
        ],
        "resources": _unit_resource_display_payloads(
            state=state,
            unit=unit,
            formation_state_visible=formation_state_visible,
        ),
        "redaction": _visible_redaction(),
    }


def _unit_resource_display_payloads(
    *,
    state: GameState,
    unit: UnitInstance,
    formation_state_visible: bool,
) -> list[UnitResourceDisplayPayload]:
    resource_kinds = {
        descriptor.resource_kind
        for descriptor in dice_result_override_descriptors_for_abilities(unit.datasheet_abilities)
    }
    resource_kinds.update(allocation.resource_kind for allocation in unit.starting_resources)
    rows: list[UnitResourceDisplayPayload] = []
    for resource_kind in sorted(resource_kinds):
        starting_amount = unit_resource_starting_total(
            state=state,
            unit_instance_id=unit.unit_instance_id,
            resource_kind=resource_kind,
        )
        rows.append(
            {
                "resource_kind": resource_kind,
                "starting_amount": starting_amount,
                "remaining_amount": (
                    unit_resource_total(
                        state=state,
                        unit_instance_id=unit.unit_instance_id,
                        resource_kind=resource_kind,
                    )
                    if formation_state_visible
                    else starting_amount
                ),
            }
        )
    return rows


def _model_display_payload(
    *,
    state: GameState,
    catalog: ArmyCatalog,
    unit: UnitInstance,
    model: ModelInstance,
    visible: bool,
    formation_state_visible: bool,
) -> ModelDisplayPayload:
    if not visible:
        unknown_characteristics = _unknown_datacard_characteristics(
            model_instance_id=model.model_instance_id
        )
        return {
            "model_instance_id": model.model_instance_id,
            "unit_instance_id": unit.unit_instance_id,
            "datasheet_id": None,
            "model_profile_id": None,
            "model_profile_name": None,
            "visible_status": "hidden",
            "model_display_name": None,
            "keywords": [],
            "faction_keywords": [],
            "keyword_source_ids": [],
            "wargear_ids": [],
            "base_size": None,
            "geometry": None,
            "wounds_remaining": None,
            "starting_wounds": None,
            "base_characteristics": unknown_characteristics,
            "current_characteristics": unknown_characteristics,
            "visible_modifiers": [],
            "source_metadata": None,
            "redaction": _redaction(reason="not_visible_to_viewer"),
        }
    base_characteristics = _model_characteristic_display_map(
        state=state,
        unit=unit,
        model=model,
        use_base_values=True,
    )
    current_characteristics = (
        _model_characteristic_display_map(
            state=state,
            unit=unit,
            model=model,
            use_base_values=False,
        )
        if formation_state_visible
        else base_characteristics
    )
    return {
        "model_instance_id": model.model_instance_id,
        "unit_instance_id": unit.unit_instance_id,
        "datasheet_id": model.datasheet_id,
        "model_profile_id": model.model_profile_id,
        "model_profile_name": model.name,
        "visible_status": "visible",
        "model_display_name": model.name,
        "keywords": list(model.keywords),
        "faction_keywords": list(model.faction_keywords),
        "keyword_source_ids": list(model.keyword_assignment.source_ids),
        "wargear_ids": list(model.wargear_ids),
        "base_size": _base_size_display(
            base_size_id=_base_size_id(model.model_profile_id),
            base_size=model.base_size,
        ),
        "geometry": validate_json_value(model.geometry.to_payload()),
        "wounds_remaining": (
            model.current_wounds if formation_state_visible else model.initial_wounds
        ),
        "starting_wounds": model.initial_wounds,
        "base_characteristics": base_characteristics,
        "current_characteristics": current_characteristics,
        "visible_modifiers": (
            _visible_modifier_traces(
                model=model,
                current_characteristics=current_characteristics,
            )
            if formation_state_visible
            else []
        ),
        "source_metadata": _source_metadata(
            state=state, catalog=catalog, source_ids=model.source_ids
        ),
        "redaction": _visible_redaction(),
    }


def _model_characteristic_display_map(
    *,
    state: GameState,
    unit: UnitInstance,
    model: ModelInstance,
    use_base_values: bool,
) -> dict[str, CharacteristicDisplayPayload]:
    by_characteristic = {value.characteristic: value for value in model.characteristics}
    payload: dict[str, CharacteristicDisplayPayload] = {}
    for characteristic, label in _DATACARD_CHARACTERISTICS:
        value = _model_display_characteristic(
            by_characteristic=by_characteristic,
            state=state,
            unit=unit,
            model=model,
            characteristic=characteristic,
            use_base_values=use_base_values,
        )
        payload[label] = _characteristic_display_payload(
            value=value,
            label=label,
            use_base_values=use_base_values,
        )
    return payload


def _model_display_characteristic(
    *,
    by_characteristic: dict[Characteristic, ProfileCharacteristicValue],
    state: GameState,
    unit: UnitInstance,
    model: ModelInstance,
    characteristic: Characteristic,
    use_base_values: bool,
) -> ProfileCharacteristicValue:
    if characteristic is Characteristic.OBJECTIVE_CONTROL and (
        not isinstance(by_characteristic.get(characteristic), RandomProfileValue)
        or (
            not use_base_values
            and rules_unit_is_battle_shocked(state=state, unit_instance_id=unit.unit_instance_id)
        )
    ):
        return model_objective_control_characteristic(
            model,
            battle_shocked=(
                not use_base_values
                and rules_unit_is_battle_shocked(
                    state=state, unit_instance_id=unit.unit_instance_id
                )
            ),
        )
    value = by_characteristic.get(characteristic)
    if value is None:
        raise GameLifecycleError("Model display projection missing datacard characteristic.")
    return value


def _unknown_datacard_characteristics(
    *,
    model_instance_id: str,
) -> dict[str, CharacteristicDisplayPayload]:
    _validate_identifier("model_instance_id", model_instance_id)
    return {
        label: {
            "characteristic": characteristic.value,
            "label": label,
            "value_kind": "unknown",
            "raw": None,
            "base": None,
            "final": None,
            "display_value": None,
            "applied_modifier_ids": [],
            "redaction": _redaction(reason="not_visible_to_viewer"),
        }
        for characteristic, label in _DATACARD_CHARACTERISTICS
    }


def _visible_modifier_traces(
    *,
    model: ModelInstance,
    current_characteristics: dict[str, CharacteristicDisplayPayload],
) -> list[VisibleModifierDisplayPayload]:
    traces: list[VisibleModifierDisplayPayload] = []
    for label in sorted(current_characteristics):
        characteristic = current_characteristics[label]
        for modifier_id in characteristic["applied_modifier_ids"]:
            traces.append(
                {
                    "modifier_id": modifier_id,
                    "source_kind": "engine_resolved_characteristic",
                    "source_id": modifier_id,
                    "target": {
                        "target_kind": "model_characteristic",
                        "model_instance_id": model.model_instance_id,
                        "characteristic": characteristic["characteristic"],
                        "characteristic_label": label,
                    },
                    "applies_status": "applied",
                    "public_label": modifier_id,
                    "operation_text": (
                        f"Engine-resolved modifier {modifier_id} applies to {label}."
                    ),
                }
            )
    return traces


def _datacard_characteristics(
    characteristics: tuple[ProfileCharacteristicValue, ...],
) -> dict[str, JsonValue]:
    by_characteristic = {value.characteristic: value for value in characteristics}
    payload: dict[str, JsonValue] = {}
    for characteristic, label in _DATACARD_CHARACTERISTICS:
        value = by_characteristic.get(characteristic)
        if value is None:
            raise GameLifecycleError("Catalog projection missing datacard characteristic.")
        payload[label] = validate_json_value(
            _characteristic_display_payload(
                value=value,
                label=label,
                use_base_values=True,
            )
        )
    return payload


def _datasheet_ability_display_profile(
    ability: DatasheetAbilityDescriptor,
) -> dict[str, JsonValue]:
    if type(ability) is not DatasheetAbilityDescriptor:
        raise GameLifecycleError("Ability display profile requires a datasheet ability descriptor.")
    return {
        "ability_id": ability.ability_id,
        "name": ability.name,
        "source_id": ability.source_id,
        "support": ability.support.value,
        "timing_tags": list(ability.timing_tags),
        "parameter_tokens": list(ability.parameter_tokens),
    }


def _base_size_display(
    *,
    base_size_id: str,
    base_size: BaseSizeDefinition,
) -> BaseSizeDisplayPayload:
    if type(base_size) is not BaseSizeDefinition:
        raise GameLifecycleError("Base-size display requires BaseSizeDefinition.")
    return {
        "base_size_id": _validate_identifier("base_size_id", base_size_id),
        "kind": base_size.kind.value,
        "diameter_mm": base_size.diameter_mm,
        "length_mm": base_size.length_mm,
        "width_mm": base_size.width_mm,
    }


def _source_metadata(
    *,
    state: GameState,
    catalog: ArmyCatalog,
    source_ids: tuple[str, ...],
) -> SourceMetadataDisplayPayload:
    if type(state) is not GameState:
        raise GameLifecycleError("Source metadata display requires GameState.")
    if type(catalog) is not ArmyCatalog:
        raise GameLifecycleError("Source metadata display requires ArmyCatalog.")
    return {
        "catalog_id": catalog.catalog_id,
        "source_package_id": catalog.source_package_id,
        "source_ids": list(source_ids),
    }


def _rules_catalog_reference(catalog: ArmyCatalog) -> RulesCatalogReferencePayload:
    if type(catalog) is not ArmyCatalog:
        raise GameLifecycleError("Rules catalog reference requires ArmyCatalog.")
    return {
        "projection_schema": RULES_CATALOG_VIEW_SCHEMA_VERSION,
        "catalog_id": catalog.catalog_id,
        "ruleset_id": validate_json_value(catalog.ruleset_id.to_payload()),
        "source_package_id": catalog.source_package_id,
        "source_hash": _rules_catalog_source_hash(catalog),
    }


def _rules_catalog_source_hash(catalog: ArmyCatalog) -> str:
    encoded = canonical_json(catalog.to_payload()).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _projection_state_hash(payload: GameViewPayload) -> str:
    hash_payload = {key: value for key, value in payload.items() if key != "projection_state_hash"}
    encoded = canonical_json(hash_payload).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _base_size_id(model_profile_id: str) -> str:
    return f"base-size:{_validate_identifier('model_profile_id', model_profile_id)}"


def _redaction(*, reason: str) -> RedactionDisplayPayload:
    return {"hidden": True, "reason": _validate_identifier("redaction reason", reason)}


def _insert_unique[T](
    target: dict[str, T],
    key: str,
    value: T,
    *,
    field_name: str,
) -> None:
    if key in target:
        raise GameLifecycleError(f"{field_name} contains duplicate key: {key}.")
    target[key] = value


def public_decision_request_view(
    request: DecisionRequest,
    *,
    viewer: ViewerContext,
) -> DecisionRequestViewPayload:
    if decision_request_hidden_from_context(request=request, viewer=viewer):
        return {
            "schema_version": DECISION_REQUEST_VIEW_SCHEMA_VERSION,
            "request_id": HIDDEN_REQUEST_ID,
            "decision_type": redacted_decision_type_for_hidden_viewer(),
            "actor_id": None,
            "payload": {
                "secret": True,
                "hidden": True,
            },
            "options": [],
            "is_parameterized": False,
            "interaction": None,
        }
    public_request = public_decision_request_payload(request, viewer=viewer)
    raw_options = public_request.get("options")
    if not isinstance(raw_options, list):
        raise GameLifecycleError("Public DecisionRequest options must be a list.")
    raw_actor_id = public_request["actor_id"]
    actor_id = (
        None
        if raw_actor_id is None
        else _validate_identifier("public DecisionRequest actor_id", raw_actor_id)
    )
    return {
        "schema_version": DECISION_REQUEST_VIEW_SCHEMA_VERSION,
        "request_id": _validate_identifier(
            "public DecisionRequest request_id",
            public_request["request_id"],
        ),
        "decision_type": _validate_identifier(
            "public DecisionRequest decision_type",
            public_request["decision_type"],
        ),
        "actor_id": actor_id,
        "payload": public_request["payload"],
        "options": cast(list[DecisionOptionPayload], raw_options),
        "is_parameterized": request.is_parameterized_submission_request(),
        "interaction": interaction_descriptor_for_request(
            DecisionRequest.from_payload(cast(DecisionRequestPayload, public_request))
        ),
    }


def _proposal_view(
    request: DecisionRequest,
    *,
    viewer: ViewerContext,
) -> JsonValue:
    if decision_request_hidden_from_context(request=request, viewer=viewer):
        return None
    if not request.is_parameterized_submission_request():
        return None
    request = DecisionRequest.from_payload(
        cast(DecisionRequestPayload, public_decision_request_payload(request, viewer=viewer))
    )
    return validate_json_value(parameterized_proposal_request_payload(request))


def _nested_interaction_request_views(
    request: DecisionRequest,
    *,
    viewer: ViewerContext,
) -> list[InteractionAnnotatedDecisionRequestPayload]:
    if decision_request_hidden_from_context(request=request, viewer=viewer):
        return []
    request = DecisionRequest.from_payload(
        cast(DecisionRequestPayload, public_decision_request_payload(request, viewer=viewer))
    )
    return nested_interaction_request_payloads(request)


def _pending_request(lifecycle: GameLifecycle) -> DecisionRequest | None:
    return lifecycle.pending_decision_request()


def _validated_viewer_context(
    *,
    state: GameState,
    viewer_player_id: object,
    viewer: ViewerContext | None,
) -> ViewerContext:
    if viewer is not None:
        if type(viewer) is not ViewerContext:
            raise GameLifecycleError("Game projection viewer context is invalid.")
        if viewer.viewer_player_id is not None and viewer.viewer_player_id not in state.player_ids:
            raise GameLifecycleError("Viewer context player is not part of this game.")
        if viewer_player_id is not None:
            raise GameLifecycleError("Game projection accepts one viewer authority.")
        return viewer
    if type(viewer_player_id) is not str:
        raise GameLifecycleError("viewer_player_id must be a string.")
    legacy_viewer = viewer_player_id.strip()
    if not legacy_viewer:
        raise GameLifecycleError("viewer_player_id must not be empty.")
    if legacy_viewer not in state.player_ids:
        raise GameLifecycleError("viewer_player_id must be a player in this game.")
    return ViewerContext.for_player(legacy_viewer)


def _public_secondary_mission_card_states(
    *,
    state: GameState,
    viewer: ViewerContext,
    domain_viewer: str,
) -> list[dict[str, JsonValue]]:
    revealed = state.secondary_mission_choices_are_revealed()
    if viewer.policy.omniscient:
        return [
            cast(dict[str, JsonValue], card_state.to_payload())
            for card_state in state.secondary_mission_card_states
        ]
    if viewer.viewer_player_id is not None:
        return state.public_secondary_mission_card_states(
            viewer_player_id=domain_viewer,
        )
    if not revealed:
        return []
    return [
        card_state.to_public_payload(
            viewer_player_id=secondary_visibility_viewer_player_id(
                viewer=viewer,
                owner_player_id=card_state.player_id,
                player_ids=state.player_ids,
                domain_viewer_player_id=domain_viewer,
            ),
            secondary_mission_choices_revealed=True,
        )
        for card_state in state.secondary_mission_card_states
    ]


_validate_identifier = IdentifierValidator(GameLifecycleError)
