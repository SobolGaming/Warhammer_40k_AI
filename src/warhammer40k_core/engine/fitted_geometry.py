"""Private post-allocation constructor. No live-model mutation or generic restore hook."""

import hashlib
import json
from dataclasses import dataclass, replace
from math import isclose, isfinite
from pathlib import Path
from typing import NamedTuple, NotRequired, TypedDict

import msgspec

from warhammer40k_core.core.datasheet import BaseSizeDefinition, BaseSizeDefinitionPayload
from warhammer40k_core.core.model_geometry_catalog import (
    ModelGeometryCatalogRecord,
    ModelGeometryCatalogRecordPayload,
)
from warhammer40k_core.engine.fit_partition import RolePartition
from warhammer40k_core.engine.unit_factory import (
    ModelInstance,
    UnitFactory,
    UnitFactoryError,
    UnitInstance,
)
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.registered_hulls import RAISED_HULLS


def encode(x: object) -> bytes:
    return json.dumps(
        x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(x: object) -> str:
    return hashlib.sha256(encode(x)).hexdigest()


class FitError(UnitFactoryError):
    pass


@dataclass(frozen=True, slots=True)
class Fit:
    sheet_id: str
    profile_id: str
    gear_ids: tuple[str, ...]
    ordinary: BaseSizeDefinition
    base: BaseSizeDefinition
    record: ModelGeometryCatalogRecord
    authority: str

    def payload(self) -> list[object]:
        return [
            self.sheet_id,
            self.profile_id,
            self.gear_ids,
            self.ordinary.to_payload(),
            self.base.to_payload(),
            self.record.to_payload(),
            self.authority,
        ]


@dataclass(frozen=True, slots=True)
class GeometryFactory:
    base: UnitFactory
    plan: tuple[Fit, ...]
    requirements: tuple[RolePartition, ...]

    def __post_init__(self) -> None:
        if type(self.base) is not UnitFactory or type(self.plan) is not tuple:
            raise FitError("Invalid factory or geometry plan.")
        if type(self.requirements) is not tuple or any(
            type(x) is not RolePartition for x in self.requirements
        ):
            raise FitError("Invalid independent admission.")
        keys: set[tuple[str, str]] = set()
        roles = {
            (s.datasheet_id, p.model_profile_id)
            for s in self.base.catalog.datasheets
            for p in s.model_profiles
        }
        for requirement in self.requirements:
            identity = (requirement.datasheet_id, requirement.profile_id)
            if identity in keys or identity not in roles:
                raise FitError("Unknown or duplicate mandatory role.")
            keys.add(identity)
        seen: set[tuple[str, str]] = set()
        records = {r.model_profile_id: r for r in self.base.model_geometries}
        for rule in self.plan:
            if type(rule) is not Fit or type(rule.gear_ids) is not tuple or not rule.gear_ids:
                raise FitError("Expected a nonempty fitted-equipment rule.")
            key = (rule.sheet_id, rule.profile_id)
            if key in seen:
                raise FitError("Conflicting physical profile rules.")
            seen.add(key)
            matches = [s for s in self.base.catalog.datasheets if s.datasheet_id == rule.sheet_id]
            if len(matches) != 1:
                raise FitError("Unknown source sheet.")
            sheet = matches[0]
            profiles = [p for p in sheet.model_profiles if p.model_profile_id == rule.profile_id]
            if len(profiles) != 1 or profiles[0].base_size != rule.ordinary:
                raise FitError("Ordinary base or role drift.")
            allowed = {
                w
                for o in sheet.wargear_options
                if o.model_profile_id == rule.profile_id
                for w in o.allowed_wargear_ids
            }
            if (
                tuple(sorted(set(rule.gear_ids))) != rule.gear_ids
                or not set(rule.gear_ids) <= allowed
            ):
                raise FitError("Invalid role-specific wargear reference.")
            if not rule.authority or rule.record.model_profile_id != rule.profile_id:
                raise FitError("Missing authority or geometry role drift.")
            ordinary = records.get(rule.profile_id)
            if ordinary is None:
                raise FitError("Missing ordinary geometry.")
            for size, record in [
                (rule.ordinary, ordinary),
                (rule.base, rule.record),
            ]:
                dims = size.to_payload()
                rx = dims["diameter_mm"] or dims["length_mm"]
                ry = dims["diameter_mm"] or dims["width_mm"]
                part = ModelGeometry.from_catalog_record(record).primary_part()
                if not (
                    rx
                    and ry
                    and isfinite(rx)
                    and isfinite(ry)
                    and isclose(rx, 50.8 * part.radius_x_inches)
                    and isclose(ry, 50.8 * part.radius_y_inches)
                ):
                    raise FitError("Footprint dimensions disagree with approved base.")

    def finalize(self, unit: UnitInstance) -> UnitInstance:
        for requirement in self.requirements:
            if requirement.datasheet_id == unit.datasheet_id:
                requirement.validate(unit)
        rules = {x.profile_id: x for x in self.plan if x.sheet_id == unit.datasheet_id}
        if not rules:
            return unit
        fitted: list[ModelInstance] = []
        for model in unit.own_models:
            rule = rules.get(model.model_profile_id)
            if rule is not None:
                matched = [w for w in model.wargear_ids if w in rule.gear_ids]
                if len(matched) > 1:
                    raise FitError("Ambiguous physical bearer allocation.")
                if matched:
                    model = replace(
                        model,
                        base_size=rule.base,
                        geometry=ModelGeometry.from_catalog_record(rule.record),
                    )
            fitted.append(model)
        return replace(unit, own_models=tuple(fitted))


type FitRow = tuple[
    str,
    str,
    list[str],
    BaseSizeDefinitionPayload,
    BaseSizeDefinitionPayload,
    ModelGeometryCatalogRecordPayload,
    str,
]


class PartitionPayload(TypedDict):
    datasheet_id: str
    profile_id: str
    blocks: list[tuple[int, list[list[str]]]]
    source: str


class AbilityVariant(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    sheet: str
    catalog: str
    geometries: str
    ability: str


class BindingPayload(TypedDict):
    plan: list[FitRow]
    requirements: list[PartitionPayload]
    catalog: str
    geometries: str
    ordinary_sheet: str | None
    source_link: NotRequired[str]
    ability_variants: NotRequired[tuple[AbilityVariant, ...]]


class GeometryBinding(NamedTuple):
    marker: str
    catalog: str
    footprints: str
    plan: tuple[Fit, ...]
    requirements: tuple[RolePartition, ...]
    ordinary_sheet: str | None
    ability_variants: tuple[AbilityVariant, ...] = ()


def read_registry() -> dict[str, GeometryBinding]:
    data = Path(__file__).with_name("fit_witness_v1.json").read_bytes()
    if (
        hashlib.sha256(data).hexdigest()
        != "86ddb61643372d837c55972bc2068c4f460e65f3d56d33e8c4aac31131bc02a1"
    ):
        raise FitError("Geometry bindings changed.")
    result: dict[str, GeometryBinding] = {}
    bindings = msgspec.json.decode(data, type=dict[str, BindingPayload])
    for sheet_id, bundle in bindings.items():
        payload = {"plan": bundle["plan"], "requirements": bundle["requirements"]}
        marker = "reviewed-fit:" + digest(payload)
        plan = tuple(
            Fit(
                sheet,
                role,
                tuple(gear),
                BaseSizeDefinition.from_payload(old),
                BaseSizeDefinition.from_payload(new),
                ModelGeometryCatalogRecord.from_payload(rec),
                authority,
            )
            for sheet, role, gear, old, new, rec, authority in bundle["plan"]
        )
        if not plan or any(rule.sheet_id != sheet_id for rule in plan):
            raise FitError("Unbound fit profile.")
        req = tuple(
            RolePartition(
                x["datasheet_id"],
                x["profile_id"],
                tuple((n, tuple(tuple(row) for row in rows)) for n, rows in x["blocks"]),
                x["source"],
            )
            for x in bundle["requirements"]
        )
        result[sheet_id] = GeometryBinding(
            marker,
            bundle["catalog"],
            bundle["geometries"],
            plan,
            req,
            bundle["ordinary_sheet"],
            bundle.get("ability_variants", ()),
        )
    return result


_REGISTRY = read_registry()


class _StockHull(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    owner: str
    card: str
    profile: str
    model_hash: str
    record_hash: str
    gear: tuple[str, ...]
    weapon_hashes: dict[str, str]
    unarmed_sheet_hash: str | None = None
    formation_sheet_hash: str | None = None
    ordinary_deployment_hash: str | None = None

    def validate(self, factory: UnitFactory, unit: UnitInstance) -> None:
        sheet = factory.catalog.datasheet_by_id(unit.datasheet_id)
        count = len(unit.own_models)
        if unit.datasheet_source_ids != (self.owner,) or not (
            count == 1
            or (
                self.formation_sheet_hash is not None
                and digest(sheet.to_payload()) == self.formation_sheet_hash
                and len(sheet.composition) == 1
                and sheet.composition[0].min_models <= count <= sheet.composition[0].max_models
            )
        ):
            raise FitError("Stock hull source or count drift.")
        if (
            len(sheet.model_profiles) != 1
            or digest(sheet.model_profiles[0].to_payload()) != self.model_hash
        ):
            raise FitError("Stock hull model source drift.")
        for model in unit.own_models:
            if model.model_profile_id != self.profile:
                raise FitError("Stock hull model source drift.")
            if model.base_size != sheet.model_profiles[0].base_size:
                raise FitError("Stock hull base size drift.")
            if tuple(sorted(model.wargear_ids)) != self.gear:
                raise FitError("No approved hull for selected equipment.")
        if not self.gear and (
            sheet.wargear_options
            or unit.datasheet_abilities != sheet.abilities
            or digest(sheet.to_payload()) != self.unarmed_sheet_hash
        ):
            raise FitError("Stock hull unarmed sheet drift.")
        actual = {
            w.wargear_id: digest(w.to_payload())
            for w in factory.catalog.wargear
            if w.wargear_id in self.weapon_hashes
        }
        if actual != self.weapon_hashes:
            raise FitError("Stock hull equipment source drift.")
        record = next(
            (r for r in factory.model_geometries if r.model_profile_id == self.profile), None
        )
        if record is None or digest(record.to_payload()) != self.record_hash:
            raise FitError("Stock hull geometry source drift.")
        projection = ModelGeometry.from_catalog_record(record)
        if any(model.geometry != projection for model in unit.own_models):
            raise FitError("Stock hull geometry projection drift.")


class _HullTable(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    version: int
    bindings: dict[str, _StockHull]


def _stock_hulls() -> dict[str, _StockHull]:
    data = Path(__file__).with_name("stock_hull_v1.json").read_bytes()
    if (
        hashlib.sha256(data).hexdigest()
        != "e05ea1e66b42729e9cb2535a6c165abee885848c22ed4d8bc79edcc635a30849"
    ):
        raise FitError("Stock hull evidence changed.")
    table = msgspec.json.decode(data, type=_HullTable)
    if (
        table.version != 1
        or not table.bindings
        or any(
            (bool(row.gear) == (row.unarmed_sheet_hash is not None))
            or set(row.gear) != set(row.weapon_hashes)
            for row in table.bindings.values()
        )
    ):
        raise FitError("Invalid stock hull table.")
    return table.bindings


_HULLS = _stock_hulls()


def ordinary_stock_deployment(unit: UnitInstance) -> bool:
    """Match a reviewed singleton independently of army and selection numbering."""
    row = _HULLS.get(unit.datasheet_id)
    if row is None or row.ordinary_deployment_hash is None or len(unit.own_models) != 1:
        return False
    payload = unit.to_payload()
    model = payload["own_models"][0]
    projection: dict[str, object] = {k: v for k, v in payload.items() if k != "unit_instance_id"}
    projection["own_models"] = [{k: v for k, v in model.items() if k != "model_instance_id"}]
    return digest(projection) == row.ordinary_deployment_hash


def apply_fit(factory: UnitFactory, unit: UnitInstance) -> UnitInstance:
    if (
        len(unit.own_models) == 1
        and (identity := unit.own_models[0].geometry.geometry_source_id) is not None
        and identity in RAISED_HULLS
    ):
        fit = RAISED_HULLS[identity]
        weapons = dict(fit.weapons)
        sheet = factory.catalog.datasheet_by_id(unit.datasheet_id)
        if (
            digest(sheet.to_payload()) != fit.sheet_digest
            or {
                w.wargear_id: digest(w.to_payload())
                for w in factory.catalog.wargear
                if w.wargear_id in weapons
            }
            != weapons
        ):
            raise FitError("Raised hull source drift.")
    if unit.datasheet_id in _HULLS:
        _HULLS[unit.datasheet_id].validate(factory, unit)
    if unit.datasheet_id not in _REGISTRY:
        return unit
    marker, catalog, footprints, plan, req, ordinary_sheet, variants = _REGISTRY[unit.datasheet_id]
    if ordinary_sheet is not None:
        sheet = factory.catalog.datasheet_by_id(unit.datasheet_id)
        actual = digest(sheet.to_payload())
        matching = tuple(v for v in variants if v.sheet == actual)
        if matching:
            if len(matching) != 1:
                raise FitError("Ambiguous ability variant.")
            variant = matching[0]
            if (
                digest(factory.catalog.to_payload()) != variant.catalog
                or digest([r.to_payload() for r in factory.model_geometries]) != variant.geometries
                or marker in factory.catalog.source_ids
            ):
                raise FitError("Ability variant catalog or geometry drift.")
            return unit
        if actual == ordinary_sheet:
            if marker in factory.catalog.source_ids:
                raise FitError("Fitted catalog lost the source exchange options.")
            return unit
    if marker not in factory.catalog.source_ids or digest(factory.catalog.to_payload()) != catalog:
        raise FitError("Geometry binding catalog drift.")
    if digest([r.to_payload() for r in factory.model_geometries]) != footprints:
        raise FitError("Geometry binding source drift.")
    return GeometryFactory(factory, plan, req).finalize(unit)
