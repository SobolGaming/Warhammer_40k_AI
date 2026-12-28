from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import NotRequired, Self, TypedDict, cast

from warhammer40k_core.core.ability_sources import (
    AbilitySourceError,
    AbilitySourceInstance,
    AbilitySourceInstancePayload,
    datasheet_ability_sources,
    validate_datasheet_ability_sources,
)
from warhammer40k_core.core.army_catalog import ArmyCatalog, ArmyCatalogError
from warhammer40k_core.core.attributes import (
    Characteristic,
    CharacteristicValue,
)
from warhammer40k_core.core.datasheet import (
    BaseSizeDefinition,
    BaseSizeDefinitionPayload,
    DamagedEffectDefinition,
    DamagedEffectDefinitionPayload,
    DatasheetAbilityDescriptor,
    DatasheetAbilityDescriptorPayload,
    DatasheetCatalogError,
    DatasheetDefinition,
    DatasheetMusteringOption,
    DatasheetMusteringOptionEffect,
    DatasheetMusteringOptionEffectKind,
    DatasheetWargearOption,
    ModelProfileDefinition,
    WargearOptionConditionKind,
    WargearOptionEffectKind,
)
from warhammer40k_core.core.keyword_membership import exclusive_name_keywords
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.model_keywords import (
    ModelKeywordAssignment,
    ModelKeywordAssignmentPayload,
    keyword_assignment_with_mustering_effects,
    model_keyword_assignment,
)
from warhammer40k_core.core.random_profile_values import (
    ProfileCharacteristicValue,
    ProfileCharacteristicValuePayload,
    RandomProfileValue,
    profile_characteristic_from_payload,
)
from warhammer40k_core.core.validation import IdentifierValidator, canonical_keyword_token
from warhammer40k_core.engine.core_ability_state import (
    CoreAbilitySelection,
    CoreAbilitySelectionPayload,
    validate_core_keyword_sources,
    validate_unit_core_selections,
)
from warhammer40k_core.engine.dice_result_override_descriptors import (
    validate_dice_result_override_starting_resources,
)
from warhammer40k_core.engine.list_validation import (
    MusteringOptionSelection,
    MusteringOptionSelectionPayload,
    UnitMusterSelection,
    resolve_model_profile_selections,
    resolve_mustering_option_selections,
    resolve_wargear_selections,
)
from warhammer40k_core.engine.list_validation_errors import (
    ListValidationError,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.registered_assemblies import resolve_assembly
from warhammer40k_core.engine.structured_wargear_allocation import allocate_structured_wargear
from warhammer40k_core.engine.unit_ownership import (
    SplitUnitOrigin,
    SplitUnitOriginPayload,
    UnitOwnershipError,
    validate_physical_model_owner,
)
from warhammer40k_core.engine.unit_resource_entitlements import (
    UnitResourceEntitlementError,
    derive_starting_resource_allocations,
)
from warhammer40k_core.engine.unit_resources import (
    UnitStartingResourceAllocation,
    UnitStartingResourceAllocationPayload,
    validate_starting_resource_allocations,
)
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearSelection,
    WargearSelectionPayload,
)
from warhammer40k_core.geometry.model_geometry import (
    GeometrySourceKind,
    ModelGeometry,
    ModelGeometryPayload,
)
from warhammer40k_core.geometry.pose import GeometryError
from warhammer40k_core.geometry.registered_bodies import BODIES, BODY_PROFILES
from warhammer40k_core.geometry.registered_hulls import RAISED_HULLS, RAISED_PROFILES, hull_digest


class UnitFactoryError(ValueError):
    """Raised when runtime unit instantiation violates CORE V2 invariants."""


class ModelInstancePayload(TypedDict):
    keyword_assignment: ModelKeywordAssignmentPayload
    model_instance_id: str
    datasheet_id: str
    model_profile_id: str
    name: str
    characteristics: list[ProfileCharacteristicValuePayload]
    base_size: BaseSizeDefinitionPayload
    geometry: ModelGeometryPayload
    starting_wounds: int | None
    wounds_remaining: int | None
    wargear_ids: list[str]
    source_ids: list[str]


class UnitInstancePayload(TypedDict):
    core_keyword_sources: NotRequired[list[AbilitySourceInstancePayload]]
    core_ability_selections: NotRequired[list[CoreAbilitySelectionPayload]]
    split_origin: NotRequired[SplitUnitOriginPayload]
    unit_instance_id: str
    datasheet_id: str
    name: str
    keywords: list[str]
    faction_keywords: list[str]
    datasheet_abilities: list[DatasheetAbilityDescriptorPayload]
    damaged_effects: list[DamagedEffectDefinitionPayload]
    datasheet_source_ids: list[str]
    own_models: list[ModelInstancePayload]
    wargear_selections: list[WargearSelectionPayload]
    mustering_option_selections: list[MusteringOptionSelectionPayload]
    starting_resources: list[UnitStartingResourceAllocationPayload]


@dataclass(frozen=True, slots=True)
class ModelInstance:
    keyword_assignment: ModelKeywordAssignment
    model_instance_id: str
    datasheet_id: str
    model_profile_id: str
    name: str
    characteristics: tuple[ProfileCharacteristicValue, ...]
    base_size: BaseSizeDefinition
    geometry: ModelGeometry
    starting_wounds: int | None
    wounds_remaining: int | None
    wargear_ids: tuple[str, ...]
    source_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "model_instance_id",
            _validate_unprefixed_identifier(
                "ModelInstance model_instance_id",
                self.model_instance_id,
                "model:",
            ),
        )
        object.__setattr__(
            self,
            "datasheet_id",
            _validate_unprefixed_identifier(
                "ModelInstance datasheet_id",
                self.datasheet_id,
                "datasheet:",
            ),
        )
        object.__setattr__(
            self,
            "model_profile_id",
            _validate_unprefixed_identifier(
                "ModelInstance model_profile_id",
                self.model_profile_id,
                "model-profile:",
            ),
        )
        object.__setattr__(self, "name", _validate_identifier("ModelInstance name", self.name))
        if type(self.keyword_assignment) is not ModelKeywordAssignment or (
            self.keyword_assignment.datasheet_id,
            self.keyword_assignment.model_profile_id,
        ) != (self.datasheet_id, self.model_profile_id):
            raise UnitFactoryError(
                "ModelInstance keyword assignment datasheet_id/model_profile_id lineage drift."
            )
        characteristics = _validate_characteristics(self.characteristics)
        object.__setattr__(self, "characteristics", characteristics)
        if type(self.base_size) is not BaseSizeDefinition:
            raise UnitFactoryError("ModelInstance base_size must be a BaseSizeDefinition.")
        if type(self.geometry) is not ModelGeometry:
            raise UnitFactoryError("ModelInstance geometry must be a ModelGeometry.")
        _validate_geometry_matches_base_size(base_size=self.base_size, geometry=self.geometry)
        if self.starting_wounds is None or self.wounds_remaining is None:
            wounds = self.characteristic(Characteristic.WOUNDS)
            if (
                self.starting_wounds is not None
                or self.wounds_remaining is not None
                or not isinstance(wounds, RandomProfileValue)
                or wounds.evaluation is not None
            ):
                raise UnitFactoryError(
                    "Uninitialized health requires an unresolved random Wounds profile."
                )
        else:
            starting_wounds = _validate_positive_int(
                "ModelInstance starting_wounds",
                self.starting_wounds,
            )
            wounds_remaining = _validate_non_negative_int(
                "ModelInstance wounds_remaining",
                self.wounds_remaining,
            )
            if wounds_remaining > starting_wounds:
                raise UnitFactoryError(
                    "ModelInstance wounds_remaining must not exceed starting_wounds."
                )
        object.__setattr__(
            self,
            "wargear_ids",
            _validate_ordered_identifier_tuple(
                "ModelInstance wargear_ids",
                self.wargear_ids,
                min_length=0,
            ),
        )
        object.__setattr__(
            self,
            "source_ids",
            _validate_identifier_tuple(
                "ModelInstance source_ids",
                self.source_ids,
                min_length=1,
            ),
        )
        identity = self.geometry.geometry_source_id
        if identity is not None and (identity in RAISED_HULLS or identity in BODIES):
            binding = RAISED_HULLS[identity] if identity in RAISED_HULLS else BODIES[identity]
            if (
                hull_digest(
                    [
                        self.model_profile_id,
                        self.datasheet_id,
                        self.base_size.to_payload(),
                        self.keyword_assignment.to_payload(),
                        self.source_ids,
                    ]
                )
                != binding.owner
            ):
                raise UnitFactoryError("Registered hull model identity drift.")
        elif self.model_profile_id in BODY_PROFILES:
            raise UnitFactoryError("Registered body requires its catalog geometry.")
        elif self.model_profile_id in RAISED_PROFILES:
            raise UnitFactoryError("Registered hull requires an explicit physical fit.")
        descriptor_id = self.keyword_assignment.materialization_descriptor_id
        if descriptor_id is not None and descriptor_id not in self.source_ids:
            raise UnitFactoryError("Model keyword materialization source identity drift.")

    @property
    def keywords(self) -> tuple[str, ...]:
        return self.keyword_assignment.effective_keywords

    @property
    def faction_keywords(self) -> tuple[str, ...]:
        return self.keyword_assignment.effective_faction_keywords

    @property
    def datasheet_name_keywords(self) -> tuple[str, ...]:
        return exclusive_name_keywords((self.keyword_assignment,))

    def stable_identity(self) -> str:
        return f"model:{self.model_instance_id}"

    @property
    def is_alive(self) -> bool:
        return self.current_wounds > 0

    @property
    def initial_wounds(self) -> int:
        """The engine-initialized health limit; roster blueprints have no health."""
        if self.starting_wounds is None:
            raise UnitFactoryError("Model health has not been initialized by the engine.")
        return self.starting_wounds

    @property
    def current_wounds(self) -> int:
        if self.wounds_remaining is None:
            raise UnitFactoryError("Model health has not been initialized by the engine.")
        return self.wounds_remaining

    def characteristic(self, characteristic: Characteristic) -> ProfileCharacteristicValue:
        requested_characteristic = _ensure_characteristic(characteristic)
        for value in self.characteristics:
            if value.characteristic is requested_characteristic:
                return value
        raise UnitFactoryError("ModelInstance characteristic was not found.")

    def to_payload(self) -> ModelInstancePayload:
        return {
            "keyword_assignment": self.keyword_assignment.to_payload(),
            "model_instance_id": self.model_instance_id,
            "datasheet_id": self.datasheet_id,
            "model_profile_id": self.model_profile_id,
            "name": self.name,
            "characteristics": [value.to_payload() for value in self.characteristics],
            "base_size": self.base_size.to_payload(),
            "geometry": self.geometry.to_payload(),
            "starting_wounds": self.starting_wounds,
            "wounds_remaining": self.wounds_remaining,
            "wargear_ids": list(self.wargear_ids),
            "source_ids": list(self.source_ids),
        }

    @classmethod
    def from_payload(cls, payload: ModelInstancePayload) -> Self:
        if "keyword_assignment" not in payload:
            raise UnitFactoryError("ModelInstance requires keyword_assignment authority.")
        return cls(
            keyword_assignment=ModelKeywordAssignment.from_payload(payload["keyword_assignment"]),
            model_instance_id=payload["model_instance_id"],
            datasheet_id=payload["datasheet_id"],
            model_profile_id=payload["model_profile_id"],
            name=payload["name"],
            characteristics=tuple(
                profile_characteristic_from_payload(value) for value in payload["characteristics"]
            ),
            base_size=BaseSizeDefinition.from_payload(payload["base_size"]),
            geometry=ModelGeometry.from_payload(payload["geometry"]),
            starting_wounds=payload["starting_wounds"],
            wounds_remaining=payload["wounds_remaining"],
            wargear_ids=tuple(payload["wargear_ids"]),
            source_ids=tuple(payload["source_ids"]),
        )


@dataclass(frozen=True, slots=True)
class UnitInstance:
    unit_instance_id: str
    datasheet_id: str
    name: str
    datasheet_abilities: tuple[DatasheetAbilityDescriptor, ...]
    datasheet_source_ids: tuple[str, ...]
    own_models: tuple[ModelInstance, ...]
    wargear_selections: tuple[WargearSelection, ...]
    mustering_option_selections: tuple[MusteringOptionSelection, ...] = ()
    damaged_effects: tuple[DamagedEffectDefinition, ...] = ()
    starting_resources: tuple[UnitStartingResourceAllocation, ...] = ()

    split_origin: SplitUnitOrigin | None = None

    core_ability_selections: tuple[CoreAbilitySelection, ...] = ()
    core_keyword_sources: tuple[AbilitySourceInstance, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "unit_instance_id",
            _validate_unprefixed_identifier(
                "UnitInstance unit_instance_id",
                self.unit_instance_id,
                "unit:",
            ),
        )
        object.__setattr__(
            self,
            "datasheet_id",
            _validate_unprefixed_identifier(
                "UnitInstance datasheet_id",
                self.datasheet_id,
                "datasheet:",
            ),
        )
        object.__setattr__(self, "name", _validate_identifier("UnitInstance name", self.name))
        object.__setattr__(
            self,
            "datasheet_abilities",
            _validate_datasheet_ability_tuple(
                "UnitInstance datasheet_abilities",
                self.datasheet_abilities,
            ),
        )
        object.__setattr__(
            self,
            "damaged_effects",
            _validate_damaged_effect_tuple(
                "UnitInstance damaged_effects",
                self.damaged_effects,
            ),
        )
        object.__setattr__(
            self,
            "datasheet_source_ids",
            _validate_identifier_tuple(
                "UnitInstance datasheet_source_ids",
                self.datasheet_source_ids,
                min_length=1,
            ),
        )
        own_models = _validate_model_instance_tuple("UnitInstance own_models", self.own_models)
        _validate_unique_model_instance_ids(own_models)
        _validate_model_instance_links(unit_instance=self, own_models=own_models)
        object.__setattr__(self, "own_models", own_models)
        wargear_selections = _validate_wargear_selection_tuple(
            "UnitInstance wargear_selections",
            self.wargear_selections,
        )
        object.__setattr__(self, "wargear_selections", wargear_selections)
        mustering_option_selections = _validate_mustering_option_selection_tuple(
            "UnitInstance mustering_option_selections",
            self.mustering_option_selections,
        )
        object.__setattr__(
            self,
            "mustering_option_selections",
            mustering_option_selections,
        )
        starting_resources = validate_starting_resource_allocations(
            "UnitInstance starting_resources",
            self.starting_resources,
        )
        validate_dice_result_override_starting_resources(
            abilities=self.datasheet_abilities,
            allocations=starting_resources,
        )
        object.__setattr__(self, "starting_resources", starting_resources)

        object.__setattr__(self, "core_keyword_sources", validate_core_keyword_sources(self))
        object.__setattr__(self, "core_ability_selections", validate_unit_core_selections(self))
        for model in own_models:
            identity = model.geometry.geometry_source_id
            if identity is not None and identity in RAISED_HULLS:
                fit = RAISED_HULLS[identity]
                if (
                    len(own_models) != 1
                    or fit.sheet != self.datasheet_id
                    or fit.profile != model.model_profile_id
                    or fit.sources != self.datasheet_source_ids
                    or hull_digest(
                        [sorted(model.wargear_ids), [s.to_payload() for s in wargear_selections]]
                    )
                    not in fit.loadouts
                ):
                    raise UnitFactoryError("Registered hull loadout differs from physical fit.")

    @property
    def keywords(self) -> tuple[str, ...]:
        return tuple(sorted({k for model in self.alive_own_models() for k in model.keywords}))

    @property
    def faction_keywords(self) -> tuple[str, ...]:
        return tuple(
            sorted({k for model in self.alive_own_models() for k in model.faction_keywords})
        )

    def stable_identity(self) -> str:
        return f"unit:{self.unit_instance_id}"

    @property
    def source_unit_instance_id(self) -> str:
        """Immutable physical source identity, distinct from the current owner."""
        if self.split_origin is not None:
            return self.split_origin.source_unit_instance_id
        return self.unit_instance_id

    def ability_source_instances(self) -> tuple[AbilitySourceInstance, ...]:
        return datasheet_ability_sources(self.datasheet_abilities, owner_id=self.unit_instance_id)

    def own_model_ids(self) -> tuple[str, ...]:
        return tuple(model.model_instance_id for model in self.own_models)

    def own_model_by_id(self, model_instance_id: str) -> ModelInstance:
        requested = _validate_identifier("model_instance_id", model_instance_id)
        for model in self.own_models:
            if model.model_instance_id == requested:
                return model
        raise UnitFactoryError("Model does not belong to this physical unit.")

    @property
    def datasheet_name_keywords(self) -> tuple[str, ...]:
        return exclusive_name_keywords(
            model.keyword_assignment for model in self.alive_own_models()
        )

    def alive_own_models(self) -> tuple[ModelInstance, ...]:
        return tuple(model for model in self.own_models if model.is_alive)

    def to_payload(self) -> UnitInstancePayload:
        payload: UnitInstancePayload = {
            "unit_instance_id": self.unit_instance_id,
            "datasheet_id": self.datasheet_id,
            "name": self.name,
            "keywords": list(self.keywords),
            "faction_keywords": list(self.faction_keywords),
            "datasheet_abilities": [ability.to_payload() for ability in self.datasheet_abilities],
            "damaged_effects": [effect.to_payload() for effect in self.damaged_effects],
            "datasheet_source_ids": list(self.datasheet_source_ids),
            "own_models": [model.to_payload() for model in self.own_models],
            "wargear_selections": [selection.to_payload() for selection in self.wargear_selections],
            "mustering_option_selections": [
                selection.to_payload() for selection in self.mustering_option_selections
            ],
            "starting_resources": [
                allocation.to_payload() for allocation in self.starting_resources
            ],
        }

        if self.split_origin is not None:
            payload["split_origin"] = self.split_origin.to_payload()
        if self.core_keyword_sources:
            payload["core_keyword_sources"] = [
                source.to_payload() for source in self.core_keyword_sources
            ]
        if self.core_ability_selections:
            payload["core_ability_selections"] = [
                choice.to_payload() for choice in self.core_ability_selections
            ]
        return payload

    @classmethod
    def from_payload(cls, payload: UnitInstancePayload) -> Self:
        unit = cls(
            core_keyword_sources=tuple(
                AbilitySourceInstance.from_payload(source)
                for source in payload.get("core_keyword_sources", [])
            ),
            core_ability_selections=tuple(
                CoreAbilitySelection.from_payload(choice)
                for choice in payload.get("core_ability_selections", [])
            ),
            split_origin=(
                SplitUnitOrigin.from_payload(payload["split_origin"])
                if "split_origin" in payload
                else None
            ),
            unit_instance_id=payload["unit_instance_id"],
            datasheet_id=payload["datasheet_id"],
            name=payload["name"],
            datasheet_abilities=tuple(
                DatasheetAbilityDescriptor.from_payload(ability)
                for ability in payload["datasheet_abilities"]
            ),
            damaged_effects=tuple(
                DamagedEffectDefinition.from_payload(effect)
                for effect in payload["damaged_effects"]
            ),
            datasheet_source_ids=tuple(payload["datasheet_source_ids"]),
            own_models=tuple(ModelInstance.from_payload(model) for model in payload["own_models"]),
            wargear_selections=tuple(
                WargearSelection.from_payload(selection)
                for selection in payload["wargear_selections"]
            ),
            mustering_option_selections=tuple(
                MusteringOptionSelection.from_payload(selection)
                for selection in payload["mustering_option_selections"]
            ),
            starting_resources=tuple(
                UnitStartingResourceAllocation.from_payload(allocation)
                for allocation in payload["starting_resources"]
            ),
        )
        if (
            tuple(payload["keywords"]) != unit.keywords
            or tuple(payload["faction_keywords"]) != unit.faction_keywords
        ):
            raise UnitFactoryError(
                "UnitInstance keyword projection does not match model authority."
            )
        return unit


@dataclass(frozen=True, slots=True)
class UnitFactory:
    catalog: ArmyCatalog
    model_geometries: tuple[ModelGeometryCatalogRecord, ...] = ()

    def __post_init__(self) -> None:
        if type(self.catalog) is not ArmyCatalog:
            raise UnitFactoryError("UnitFactory catalog must be an ArmyCatalog.")
        model_geometries = _validate_model_geometry_catalog_records(
            "UnitFactory model_geometries",
            self.model_geometries,
        )
        _validate_model_geometry_records_reference_catalog(
            catalog=self.catalog,
            model_geometries=model_geometries,
        )
        object.__setattr__(self, "model_geometries", model_geometries)

    def instantiate_unit(
        self,
        *,
        army_id: str,
        selection: UnitMusterSelection,
        datasheet: DatasheetDefinition,
    ) -> UnitInstance:
        army_id = _validate_unprefixed_identifier("army_id", army_id, "army:")
        if type(selection) is not UnitMusterSelection:
            raise UnitFactoryError("selection must be a UnitMusterSelection.")
        if type(datasheet) is not DatasheetDefinition:
            raise UnitFactoryError("datasheet must be a DatasheetDefinition.")
        if datasheet.datasheet_id != selection.datasheet_id:
            raise UnitFactoryError("UnitMusterSelection datasheet_id does not match datasheet.")
        datasheet = self._catalog_datasheet(datasheet)
        try:
            model_profile_selections = resolve_model_profile_selections(
                datasheet=datasheet,
                selections=selection.model_profile_selections,
            )
            selected_mustering_options = resolve_mustering_option_selections(
                datasheet=datasheet,
                requested_selections=selection.mustering_option_selections,
            )
            wargear_selections = resolve_wargear_selections(
                catalog=self.catalog,
                datasheet=datasheet,
                requested_selections=selection.wargear_selections,
                model_profile_selections=model_profile_selections,
            )
            starting_resources = derive_starting_resource_allocations(
                datasheet=datasheet,
                wargear_selections=wargear_selections,
            )
            validate_dice_result_override_starting_resources(
                abilities=datasheet.abilities,
                allocations=starting_resources,
            )
        except (GameLifecycleError, ListValidationError, UnitResourceEntitlementError) as exc:
            raise UnitFactoryError("UnitMusterSelection is invalid.") from exc
        own_models: list[ModelInstance] = []
        model_ids_by_profile: dict[str, tuple[str, ...]] = {}
        for profile_selection in model_profile_selections:
            profile = datasheet.model_profile_by_id(profile_selection.model_profile_id)
            profile_models = _instantiate_models_for_profile(
                army_id=army_id,
                unit_selection_id=selection.unit_selection_id,
                datasheet=datasheet,
                profile=profile,
                model_count=profile_selection.model_count,
                keyword_assignment=model_keyword_assignment(
                    datasheet=datasheet,
                    model_profile_id=profile.model_profile_id,
                    assignments=self.catalog.model_keyword_assignments,
                ),
                geometry_record=resolve_assembly(
                    profile_selection,
                    self._catalog_model_geometry(profile.model_profile_id),
                    error=UnitFactoryError,
                ),
            )
            own_models.extend(profile_models)
            model_ids_by_profile[profile.model_profile_id] = tuple(
                model.model_instance_id for model in profile_models
            )
        model_wargear_ids = model_wargear_ids_by_model_id(
            datasheet=datasheet,
            model_ids_by_profile=model_ids_by_profile,
            wargear_selections=wargear_selections,
            selected_mustering_options=selected_mustering_options,
        )
        own_models = [
            replace(
                model,
                wargear_ids=model_wargear_ids[model.model_instance_id],
                keyword_assignment=keyword_assignment_with_mustering_effects(
                    assignment=model.keyword_assignment,
                    selected_mustering_options=selected_mustering_options,
                    error_factory=UnitFactoryError,
                ),
            )
            for model in own_models
        ]
        from warhammer40k_core.engine.wargear_wounds import initialize_wargear_wounds

        unit = UnitInstance(
            unit_instance_id=f"{army_id}:{selection.unit_selection_id}",
            datasheet_id=datasheet.datasheet_id,
            name=datasheet.name,
            datasheet_abilities=datasheet.abilities,
            damaged_effects=datasheet.damaged_effects,
            datasheet_source_ids=datasheet.source_ids,
            own_models=initialize_wargear_wounds(tuple(own_models), datasheet.abilities),
            wargear_selections=wargear_selections,
            mustering_option_selections=tuple(
                MusteringOptionSelection(option_id=option.option_id)
                for option in selected_mustering_options
            ),
            starting_resources=starting_resources,
        )
        from warhammer40k_core.engine.fitted_geometry import apply_fit

        return apply_fit(self, unit)

    def instantiate_materialized_model(
        self,
        *,
        datasheet_id: str,
        model_profile_id: str,
        model_instance_id: str,
        model_name: str,
        wargear_ids: tuple[str, ...],
        source_id: str,
        materialization_descriptor_id: str,
    ) -> ModelInstance:
        try:
            datasheet = self.catalog.datasheet_by_id(datasheet_id)
            profile = datasheet.model_profile_by_id(model_profile_id)
        except (ArmyCatalogError, DatasheetCatalogError) as exc:
            raise UnitFactoryError("Materialized model profile is not in the catalog.") from exc
        validated_wargear_ids = _validate_ordered_identifier_tuple(
            "materialized model wargear_ids",
            wargear_ids,
            min_length=0,
        )
        catalog_wargear_ids = {wargear.wargear_id for wargear in self.catalog.wargear}
        if any(wargear_id not in catalog_wargear_ids for wargear_id in validated_wargear_ids):
            raise UnitFactoryError("Materialized model wargear is not in the catalog.")
        source_ids = tuple(
            sorted(
                {
                    *_merge_source_ids(datasheet.source_ids, profile.source_ids),
                    _validate_identifier("materialized model source_id", source_id),
                    _validate_identifier(
                        "materialization_descriptor_id",
                        materialization_descriptor_id,
                    ),
                }
            )
        )
        wounds = profile.characteristic(Characteristic.WOUNDS)
        starting_wounds = None if isinstance(wounds, RandomProfileValue) else wounds.final
        assignment = model_keyword_assignment(
            datasheet=datasheet,
            model_profile_id=profile.model_profile_id,
            assignments=self.catalog.model_keyword_assignments,
            materialization_descriptor_id=materialization_descriptor_id,
        )
        from warhammer40k_core.engine.wargear_wounds import initialize_wargear_wounds

        model = ModelInstance(
            keyword_assignment=assignment,
            model_instance_id=model_instance_id,
            datasheet_id=datasheet.datasheet_id,
            model_profile_id=profile.model_profile_id,
            name=model_name,
            characteristics=profile.characteristics,
            base_size=profile.base_size,
            geometry=_model_geometry_for_profile(
                keywords=assignment.effective_keywords,
                profile=profile,
                geometry_record=self._catalog_model_geometry(profile.model_profile_id),
            ),
            starting_wounds=starting_wounds,
            wounds_remaining=starting_wounds,
            wargear_ids=validated_wargear_ids,
            source_ids=source_ids,
        )
        return initialize_wargear_wounds((model,), datasheet.abilities)[0]

    def _catalog_datasheet(self, datasheet: DatasheetDefinition) -> DatasheetDefinition:
        try:
            catalog_datasheet = self.catalog.datasheet_by_id(datasheet.datasheet_id)
        except ArmyCatalogError as exc:
            raise UnitFactoryError("datasheet must exist in the factory catalog.") from exc
        if catalog_datasheet.to_payload() != datasheet.to_payload():
            raise UnitFactoryError("datasheet must match the factory catalog definition.")
        return catalog_datasheet

    def _catalog_model_geometry(self, model_profile_id: str) -> ModelGeometryCatalogRecord | None:
        requested_model_profile_id = _validate_unprefixed_identifier(
            "model_profile_id",
            model_profile_id,
            "model-profile:",
        )
        for record in self.model_geometries:
            if record.model_profile_id == requested_model_profile_id:
                return record
        return None


def _instantiate_models_for_profile(
    *,
    army_id: str,
    unit_selection_id: str,
    datasheet: DatasheetDefinition,
    profile: ModelProfileDefinition,
    model_count: int,
    keyword_assignment: ModelKeywordAssignment,
    geometry_record: ModelGeometryCatalogRecord | None,
) -> tuple[ModelInstance, ...]:
    wounds = profile.characteristic(Characteristic.WOUNDS)
    starting_wounds = None if isinstance(wounds, RandomProfileValue) else wounds.final
    source_ids = _merge_source_ids(datasheet.source_ids, profile.source_ids)
    geometry = _model_geometry_for_profile(
        keywords=keyword_assignment.effective_keywords,
        profile=profile,
        geometry_record=geometry_record,
    )
    # Bind the physical kit selected by this catalog independently of the
    # serialized body. A valid alternate assembly is not interchangeable.
    identity = geometry.geometry_source_id
    if identity is not None and identity in RAISED_HULLS:
        source_ids = _merge_source_ids(source_ids, (identity,))
    return tuple(
        ModelInstance(
            keyword_assignment=keyword_assignment,
            model_instance_id=(
                f"{army_id}:{unit_selection_id}:{profile.model_profile_id}:{index:03d}"
            ),
            datasheet_id=datasheet.datasheet_id,
            model_profile_id=profile.model_profile_id,
            name=profile.name,
            characteristics=profile.characteristics,
            base_size=profile.base_size,
            geometry=geometry,
            starting_wounds=starting_wounds,
            wounds_remaining=starting_wounds,
            wargear_ids=(),
            source_ids=source_ids,
        )
        for index in range(1, model_count + 1)
    )


def profile_wargear_loadouts(
    *,
    datasheet: DatasheetDefinition,
    model_selections: tuple[ModelProfileSelection, ...],
    wargear_selections: tuple[WargearSelection, ...],
    selected_mustering_options: tuple[DatasheetMusteringOption, ...],
) -> dict[str, tuple[str, ...]]:
    """Use the factory's bearer order before physical units or geometry exist."""
    model_ids_by_profile = {
        profile.model_profile_id: tuple(
            f"{profile.model_profile_id}:{ordinal:03d}"
            for ordinal in range(1, profile.model_count + 1)
        )
        for profile in model_selections
    }
    return model_wargear_ids_by_model_id(
        datasheet=datasheet,
        model_ids_by_profile=model_ids_by_profile,
        wargear_selections=wargear_selections,
        selected_mustering_options=selected_mustering_options,
    )


def model_wargear_ids_by_model_id(
    *,
    datasheet: DatasheetDefinition,
    model_ids_by_profile: dict[str, tuple[str, ...]],
    wargear_selections: tuple[WargearSelection, ...],
    selected_mustering_options: tuple[DatasheetMusteringOption, ...],
) -> dict[str, tuple[str, ...]]:
    """Allocate the final loadout for each model without requiring geometry."""
    options_by_id = {option.option_id: option for option in datasheet.wargear_options}
    model_ids_by_profile = {
        profile_id: tuple(sorted(model_ids))
        for profile_id, model_ids in model_ids_by_profile.items()
    }
    wargear_by_model_id: dict[str, list[str]] = {
        model_id: [] for model_ids in model_ids_by_profile.values() for model_id in model_ids
    }

    structured_selections: list[tuple[DatasheetWargearOption, WargearSelection]] = []
    for selection in wargear_selections:
        option = options_by_id.get(selection.option_id)
        if option is None:
            raise UnitFactoryError("WargearSelection references an unknown datasheet option.")
        if not selection.wargear_ids:
            continue
        if (
            option.selection_limit is not None
            and option.selection_limit.unit_resource_kind is not None
        ):
            continue
        if option.effects:
            structured_selections.append((option, selection))
            continue
        if selection.wargear_ids != option.default_wargear_ids:
            raise UnitFactoryError(
                "Non-default wargear selection requires structured model assignment effects."
            )
        for model_id in model_ids_by_profile.get(option.model_profile_id, ()):
            wargear_by_model_id[model_id].extend(selection.wargear_ids)

    allocate_structured_wargear(
        selections=_ordered_structured_wargear_selections(
            structured_selections, model_ids_by_profile, wargear_by_model_id
        ),
        model_ids_by_profile=model_ids_by_profile,
        stocks=wargear_by_model_id,
        error_type=UnitFactoryError,
    )

    for mustering_option in selected_mustering_options:
        _apply_mustering_option_wargear_effects_to_models(
            option=mustering_option,
            model_ids=(
                tuple(wargear_by_model_id)
                if mustering_option.model_profile_id is None
                else model_ids_by_profile.get(mustering_option.model_profile_id, ())
            ),
            wargear_by_model_id=wargear_by_model_id,
        )

    return {
        model_id: tuple(wargear_ids)
        for model_id, wargear_ids in sorted(wargear_by_model_id.items())
    }


def _ordered_structured_wargear_selections(
    selections: list[tuple[DatasheetWargearOption, WargearSelection]],
    model_ids_by_profile: dict[str, tuple[str, ...]],
    stocks: dict[str, list[str]],
) -> tuple[tuple[DatasheetWargearOption, WargearSelection], ...]:
    remaining = sorted(selections, key=lambda item: item[0].option_id)
    ordered: list[tuple[DatasheetWargearOption, WargearSelection]] = []
    while remaining:
        produced_by_remaining = {
            effect.wargear_id: option.option_id
            for option, selection in remaining
            for effect in option.effects
            if effect.wargear_id in selection.wargear_ids
        }
        ready = tuple(
            item
            for item in remaining
            if not _structured_selection_dependencies(
                option=item[0],
                produced_by_option_id=produced_by_remaining,
            )
        )
        if not ready:
            # Break only false dependencies between explicit, disjoint stock swaps.
            ready = tuple(
                item
                for item in remaining
                if _independent_stock_swap(item, remaining, model_ids_by_profile, stocks)
            )
        if not ready:
            raise UnitFactoryError("Structured wargear option dependencies contain a cycle.")
        explicit_ready = tuple(item for item in ready if item[1].bearer_assignments)
        applied = explicit_ready or ready
        ready_ids = {option.option_id for option, _selection in applied}
        ordered.extend(applied)
        remaining = [item for item in remaining if item[0].option_id not in ready_ids]
    return tuple(ordered)


def _independent_stock_swap(
    item: tuple[DatasheetWargearOption, WargearSelection],
    remaining: list[tuple[DatasheetWargearOption, WargearSelection]],
    ids: dict[str, tuple[str, ...]],
    stocks: dict[str, list[str]],
) -> bool:
    option, selection = item
    if not selection.bearer_assignments or option.conditions or len(option.effects) != 1:
        return False
    effect = option.effects[0]
    target = effect.replaced_wargear_id
    if (
        effect.kind is not WargearOptionEffectKind.REPLACE_WARGEAR
        or target is None
        or effect.model_count != 1
    ):
        return False
    models = ids.get(option.model_profile_id, ())
    for mark in selection.bearer_assignments:
        if (
            mark.model_ordinal > len(models)
            or stocks[models[mark.model_ordinal - 1]].count(target) < mark.selection_count
        ):
            return False
        for producer, other in remaining:
            if (
                producer == option
                or producer.model_profile_id != option.model_profile_id
                or target not in other.wargear_ids
            ):
                continue
            if not other.bearer_assignments or any(
                a.model_ordinal == mark.model_ordinal for a in other.bearer_assignments
            ):
                return False
    return True


def _structured_selection_dependencies(
    *,
    option: DatasheetWargearOption,
    produced_by_option_id: dict[str, str],
) -> tuple[str, ...]:
    required_wargear_ids = {
        effect.replaced_wargear_id
        for effect in option.effects
        if effect.replaced_wargear_id is not None
    }
    required_wargear_ids.update(
        wargear_id
        for condition in option.conditions
        if condition.kind is WargearOptionConditionKind.MODEL_EQUIPPED_WITH
        for wargear_id in condition.wargear_ids
    )
    return tuple(
        sorted(
            producer_id
            for wargear_id in required_wargear_ids
            if (producer_id := produced_by_option_id.get(wargear_id)) is not None
            and producer_id != option.option_id
        )
    )


def _apply_mustering_option_wargear_effects_to_models(
    *,
    option: DatasheetMusteringOption,
    model_ids: tuple[str, ...],
    wargear_by_model_id: dict[str, list[str]],
) -> None:
    for effect in option.effects:
        if effect.kind is DatasheetMusteringOptionEffectKind.ADD_KEYWORD:
            continue
        if effect.kind is DatasheetMusteringOptionEffectKind.ADD_WARGEAR:
            _apply_mustering_add_wargear_effect_to_models(
                effect=effect,
                model_ids=model_ids,
                wargear_by_model_id=wargear_by_model_id,
            )
            continue
        raise UnitFactoryError("Unsupported mustering option effect.")


def _apply_mustering_add_wargear_effect_to_models(
    *,
    effect: DatasheetMusteringOptionEffect,
    model_ids: tuple[str, ...],
    wargear_by_model_id: dict[str, list[str]],
) -> None:
    if effect.model_count != 1 or effect.wargear_count != 1:
        raise UnitFactoryError("Mustering option wargear effects support one model bearer.")
    if effect.wargear_id is None:
        raise UnitFactoryError("Mustering option wargear effect is missing wargear_id.")
    if not model_ids:
        raise UnitFactoryError("Mustering option has no eligible model bearers.")
    wargear_by_model_id[min(model_ids)].append(effect.wargear_id)


def _model_geometry_for_profile(
    *,
    keywords: tuple[str, ...],
    profile: ModelProfileDefinition,
    geometry_record: ModelGeometryCatalogRecord | None,
) -> ModelGeometry:
    try:
        if geometry_record is not None:
            if geometry_record.model_profile_id != profile.model_profile_id:
                raise UnitFactoryError("Model geometry record model_profile_id drift.")
            return ModelGeometry.from_catalog_record(geometry_record)
        if profile.requires_geometry_record:
            raise UnitFactoryError("Model profile requires an explicit model geometry record.")
        return ModelGeometry.from_base_size(
            profile.base_size,
            keywords=keywords,
            geometry_source_id=profile.model_profile_id,
        )
    except GeometryError as exc:
        raise UnitFactoryError("Model profile geometry is invalid.") from exc


def _merge_source_ids(
    datasheet_source_ids: tuple[str, ...],
    model_profile_source_ids: tuple[str, ...],
) -> tuple[str, ...]:
    return tuple(sorted({*datasheet_source_ids, *model_profile_source_ids}))


def _validate_model_geometry_catalog_records(
    field_name: str,
    values: object,
) -> tuple[ModelGeometryCatalogRecord, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError(f"{field_name} must be a tuple.")
    validated: list[ModelGeometryCatalogRecord] = []
    seen: set[str] = set()
    raw_values = cast(tuple[object, ...], values)
    for value in raw_values:
        if type(value) is not ModelGeometryCatalogRecord:
            raise UnitFactoryError(f"{field_name} must contain ModelGeometryCatalogRecord values.")
        if value.model_profile_id in seen:
            raise UnitFactoryError(f"{field_name} must not duplicate model_profile_id values.")
        seen.add(value.model_profile_id)
        validated.append(value)
    return tuple(sorted(validated, key=lambda record: record.model_profile_id))


def _validate_model_geometry_records_reference_catalog(
    *,
    catalog: ArmyCatalog,
    model_geometries: tuple[ModelGeometryCatalogRecord, ...],
) -> None:
    catalog_model_profile_ids = {
        profile.model_profile_id
        for datasheet in catalog.datasheets
        for profile in datasheet.model_profiles
    }
    extra_profile_ids = sorted(
        record.model_profile_id
        for record in model_geometries
        if record.model_profile_id not in catalog_model_profile_ids
    )
    if extra_profile_ids:
        raise UnitFactoryError(
            "UnitFactory model_geometries reference unknown model profiles: "
            + ", ".join(extra_profile_ids)
        )


def _validate_geometry_matches_base_size(
    *,
    base_size: BaseSizeDefinition,
    geometry: ModelGeometry,
) -> None:
    if geometry.geometry_source_kind is not GeometrySourceKind.CATALOG_BASE_SIZE:
        return
    geometry_source_id = geometry.geometry_source_id
    if geometry_source_id is None:
        raise UnitFactoryError("ModelInstance catalog-derived geometry requires source ID.")
    expected = ModelGeometry.from_base_size(
        base_size,
        geometry_source_id=geometry_source_id,
        keywords=(),
    )
    if len(geometry.parts) != 1:
        raise UnitFactoryError("ModelInstance geometry footprint does not match base_size.")
    expected_part = expected.primary_part()
    actual_part = geometry.primary_part()
    if actual_part.footprint_kind is not expected_part.footprint_kind:
        raise UnitFactoryError("ModelInstance geometry footprint does not match base_size.")
    if not math.isclose(actual_part.radius_x_inches, expected_part.radius_x_inches):
        raise UnitFactoryError("ModelInstance geometry radius_x_inches does not match base_size.")
    if not math.isclose(actual_part.radius_y_inches, expected_part.radius_y_inches):
        raise UnitFactoryError("ModelInstance geometry radius_y_inches does not match base_size.")


def _validate_characteristics(values: object) -> tuple[ProfileCharacteristicValue, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError("ModelInstance characteristics must be a tuple.")
    if not values:
        raise UnitFactoryError("ModelInstance characteristics must not be empty.")
    validated: list[ProfileCharacteristicValue] = []
    seen: set[Characteristic] = set()
    raw_values = cast(tuple[object, ...], values)
    for value in raw_values:
        if not isinstance(value, (CharacteristicValue, RandomProfileValue)):
            raise UnitFactoryError(
                "ModelInstance characteristics must contain CharacteristicValue values."
            )
        if value.characteristic in seen:
            raise UnitFactoryError("ModelInstance characteristics must not contain duplicates.")
        seen.add(value.characteristic)
        validated.append(value)
    return tuple(sorted(validated, key=lambda value: value.characteristic.value))


def _validate_model_instance_tuple(
    field_name: str,
    values: object,
) -> tuple[ModelInstance, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError(f"{field_name} must be a tuple.")
    if not values:
        raise UnitFactoryError(f"{field_name} must not be empty.")
    validated: list[ModelInstance] = []
    raw_values = cast(tuple[object, ...], values)
    for value in raw_values:
        if type(value) is not ModelInstance:
            raise UnitFactoryError(f"{field_name} must contain ModelInstance values.")
        validated.append(value)
    return tuple(sorted(validated, key=lambda model: model.model_instance_id))


def _validate_datasheet_ability_tuple(
    field_name: str,
    values: object,
) -> tuple[DatasheetAbilityDescriptor, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError(f"{field_name} must be a tuple.")
    try:
        validated = validate_datasheet_ability_sources(
            cast(tuple[DatasheetAbilityDescriptor, ...], values)
        )
    except AbilitySourceError as exc:
        raise UnitFactoryError(f"{field_name}: {exc}") from exc
    return tuple(sorted(validated, key=lambda ability: (ability.ability_id, ability.source_id)))


def _validate_damaged_effect_tuple(
    field_name: str,
    values: object,
) -> tuple[DamagedEffectDefinition, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError(f"{field_name} must be a tuple.")
    validated: list[DamagedEffectDefinition] = []
    seen: set[str] = set()
    raw_values = cast(tuple[object, ...], values)
    for value in raw_values:
        if type(value) is not DamagedEffectDefinition:
            raise UnitFactoryError(f"{field_name} must contain DamagedEffectDefinition values.")
        if value.damaged_effect_id in seen:
            raise UnitFactoryError(f"{field_name} must not contain duplicate IDs.")
        seen.add(value.damaged_effect_id)
        validated.append(value)
    return tuple(sorted(validated, key=lambda effect: effect.damaged_effect_id))


def _validate_unique_model_instance_ids(models: tuple[ModelInstance, ...]) -> None:
    seen: set[str] = set()
    for model in models:
        if model.model_instance_id in seen:
            raise UnitFactoryError("UnitInstance own_models must not contain duplicate IDs.")
        seen.add(model.model_instance_id)


def _validate_model_instance_links(
    *,
    unit_instance: UnitInstance,
    own_models: tuple[ModelInstance, ...],
) -> None:
    for model in own_models:
        if model.datasheet_id != unit_instance.datasheet_id:
            raise UnitFactoryError("UnitInstance own_models must match unit datasheet_id.")
        try:
            validate_physical_model_owner(
                unit_instance_id=unit_instance.unit_instance_id,
                model_instance_id=model.model_instance_id,
                split_origin=unit_instance.split_origin,
            )
        except UnitOwnershipError as exc:
            raise UnitFactoryError(str(exc)) from exc


def _validate_wargear_selection_tuple(
    field_name: str,
    values: object,
) -> tuple[WargearSelection, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError(f"{field_name} must be a tuple.")
    validated: list[WargearSelection] = []
    seen: set[str] = set()
    raw_values = cast(tuple[object, ...], values)
    for value in raw_values:
        if type(value) is not WargearSelection:
            raise UnitFactoryError(f"{field_name} must contain WargearSelection values.")
        if value.option_id in seen:
            raise UnitFactoryError(f"{field_name} must not contain duplicate option IDs.")
        seen.add(value.option_id)
        validated.append(value)
    return tuple(sorted(validated, key=lambda selection: selection.option_id))


def _validate_mustering_option_selection_tuple(
    field_name: str,
    values: object,
) -> tuple[MusteringOptionSelection, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError(f"{field_name} must be a tuple.")
    validated: list[MusteringOptionSelection] = []
    seen: set[str] = set()
    raw_values = cast(tuple[object, ...], values)
    for value in raw_values:
        if type(value) is not MusteringOptionSelection:
            raise UnitFactoryError(f"{field_name} must contain MusteringOptionSelection values.")
        if value.option_id in seen:
            raise UnitFactoryError(f"{field_name} must not contain duplicate option IDs.")
        seen.add(value.option_id)
        validated.append(value)
    return tuple(sorted(validated, key=lambda selection: selection.option_id))


def _validate_identifier_tuple(
    field_name: str,
    values: object,
    *,
    min_length: int,
    canonicalize_keywords: bool = False,
) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError(f"{field_name} must be a tuple.")
    validated: list[str] = []
    seen: set[str] = set()
    raw_values = cast(tuple[object, ...], values)
    for value in raw_values:
        identifier = _validate_identifier(f"{field_name} value", value)
        if canonicalize_keywords:
            identifier = canonical_keyword_token(identifier)
        if identifier in seen:
            raise UnitFactoryError(f"{field_name} must not contain duplicates.")
        seen.add(identifier)
        validated.append(identifier)
    if len(validated) < min_length:
        raise UnitFactoryError(f"{field_name} must contain at least {min_length} values.")
    return tuple(sorted(validated))


def _validate_ordered_identifier_tuple(
    field_name: str,
    values: object,
    *,
    min_length: int,
) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise UnitFactoryError(f"{field_name} must be a tuple.")
    validated: list[str] = []
    raw_values = cast(tuple[object, ...], values)
    for value in raw_values:
        validated.append(_validate_identifier(f"{field_name} value", value))
    if len(validated) < min_length:
        raise UnitFactoryError(f"{field_name} must contain at least {min_length} values.")
    return tuple(validated)


def _ensure_characteristic(value: object) -> Characteristic:
    if type(value) is not Characteristic:
        raise UnitFactoryError("Expected a Characteristic.")
    return value


def _validate_unprefixed_identifier(field_name: str, value: object, prefix: str) -> str:
    identifier = _validate_identifier(field_name, value)
    if identifier.startswith(prefix):
        raise UnitFactoryError(f"{field_name} must not include the stable identity prefix.")
    return identifier


_validate_identifier = IdentifierValidator(UnitFactoryError)


def _validate_positive_int(field_name: str, value: object) -> int:
    if type(value) is not int:
        raise UnitFactoryError(f"{field_name} must be an integer.")
    if value < 1:
        raise UnitFactoryError(f"{field_name} must be at least 1.")
    return value


def _validate_non_negative_int(field_name: str, value: object) -> int:
    if type(value) is not int:
        raise UnitFactoryError(f"{field_name} must be an integer.")
    if value < 0:
        raise UnitFactoryError(f"{field_name} must not be negative.")
    return value
