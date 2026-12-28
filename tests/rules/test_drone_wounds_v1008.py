"""December Batch 21 Commander projections. Restricted loadouts and provisional heights."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import cast

import pytest

from tests.support.collective_muster import replay_muster
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import CatalogJsonObject
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, muster_army
from warhammer40k_core.engine.list_validation import resolve_wargear_selections
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitFactory, UnitFactoryError
from warhammer40k_core.engine.wargear_wounds import initialize_wargear_wounds
from warhammer40k_core.rules.parsed_tokens import parse_normalized_tokens
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleTargetKind, parameter_payload
from warhammer40k_core.rules.rule_parser import parse_rule_ir
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    datasheet_keyword_lexicon_2026_06_14 as lexicon,
)


def test_equipped_wounds_in_strict_muster_and_replay() -> None:
    data = (Path(__file__).parents[1] / "data/drone-wounds-v1008.json").read_bytes()
    assert (
        sha256(data).hexdigest()
        == "9fad3f2e5a5794b05cc6f74becb64ae707c6ecdacc54da7bd399b2cfee8c5ca4"
    )
    raw = json.loads(data)
    catalog = ArmyCatalog.from_payload(raw["army_catalog"])
    geo = tuple(ModelGeometryCatalogRecord.from_payload(v) for v in raw["model_geometries"])
    requests = tuple(ArmyMusterRequest.from_payload(v) for v in raw["army_muster_requests"])
    factory = UnitFactory(catalog, geo)
    for req in requests:
        assert req.roster_legality_required
        (unit,) = req.unit_selections
        sheet = catalog.datasheet_by_id(unit.datasheet_id)
        (drone,) = [
            a
            for a in sheet.abilities
            if a.source_id
            in {
                "40k-app:v1008:33429bf84d79ed397b9396f5a9aeaca7192c72e75575512672a13b8f2a7b8e93",
                "40k-app:v1008:a3b8da29c34faea6e99a5828b2c4516f48d5380dd485779e94c7bd6a11c6fc7d",
            }
        ]
        (generator,) = [a for a in sheet.abilities if a != drone]
        gear = drone.source_wargear_id
        assert gear is not None
        assert gear != generator.source_wargear_id
        assert drone.effect_description
        rule = parse_rule_ir(
            source_id=drone.source_id,
            parsed_text=parse_normalized_tokens(drone.effect_description),
            source_keyword_sequence_parts=lexicon.canonical_datasheet_keyword_sequence_parts(),
        )
        assert rule.is_supported
        assert rule.to_payload() == drone.rule_ir_payload
        (clause,) = rule.clauses
        assert clause.target is not None
        assert clause.target.kind is RuleTargetKind.THIS_MODEL
        (effect,) = clause.effects
        assert effect.kind is RuleEffectKind.MODIFY_CHARACTERISTIC
        assert parameter_payload(effect.parameters) == {"characteristic": "wounds", "delta": 1}
        (option,) = [o for o in unit.wargear_selections if o.wargear_ids == (gear,)]
        other = [o for o in unit.wargear_selections if o != option]
        (assignment,) = option.bearer_assignments
        for count in range(4):
            opts = tuple(other)
            if count:
                opts += (
                    replace(
                        option,
                        selection_count=count,
                        bearer_assignments=(replace(assignment, selection_count=count),),
                    ),
                )
            selected = replace(req, unit_selections=(replace(unit, wargear_selections=opts),))
            if count == 3:
                with pytest.raises(ListValidationError, match=r"per-model (option|group) limit"):
                    resolve_wargear_selections(
                        catalog=catalog,
                        datasheet=sheet,
                        requested_selections=opts,
                        model_profile_selections=unit.model_profile_selections,
                    )
                continue
            army = muster_army(catalog=catalog, request=selected, model_geometries=geo)
            assert army.roster_legality_report.is_legal
            (model,) = army.units[0].own_models
            assert model.wargear_ids.count(gear) == count
            assert generator.source_wargear_id in model.wargear_ids
            _health(model, count)
        (profile,) = sheet.model_profiles
        materialized = factory.instantiate_materialized_model(
            datasheet_id=sheet.datasheet_id,
            model_profile_id=profile.model_profile_id,
            model_instance_id="constructed:drone",
            model_name=profile.name,
            wargear_ids=(gear, gear),
            source_id=drone.source_id,
            materialization_descriptor_id="control:drone",
        )
        _health(materialized, 2)
        trace = materialized.characteristic(Characteristic.WOUNDS)
        assert isinstance(trace, CharacteristicValue)
        assert trace.modifier_trace is not None
        assert [m.source_id for m in trace.modifier_trace.modifiers] == [drone.source_id] * 2
        field, delta = effect.parameters
        assert delta.key == "delta"
        invalid = replace(effect, parameters=(field, replace(delta, value=0)))
        malformed = replace(rule, clauses=(replace(clause, effects=(invalid,)),))
        broken = replace(drone, rule_ir_payload=cast(CatalogJsonObject, malformed.to_payload()))
        with pytest.raises(UnitFactoryError, match="Unsupported wargear Wounds addition"):
            initialize_wargear_wounds((materialized,), (broken,))
        with pytest.raises(UnitFactoryError, match="pristine"):
            initialize_wargear_wounds((materialized,), (drone,))
        with pytest.raises(UnitFactoryError, match="Overlapping"):
            initialize_wargear_wounds((materialized,), (drone, drone))

    restored = replay_muster(catalog, geo, requests, "drones")
    state = restored.lifecycle.state
    assert state is not None
    for n, army in enumerate(state.army_definitions, start=1):
        _health(army.units[0].own_models[0], n)


def _health(model: ModelInstance, count: int) -> None:
    value = model.characteristic(Characteristic.WOUNDS)
    assert isinstance(value, CharacteristicValue)
    assert value.raw == 6
    assert model.starting_wounds == model.wounds_remaining == value.final == 6 + count
    assert len(set(value.applied_modifier_ids)) == count
