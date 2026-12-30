from __future__ import annotations

from dataclasses import replace
from typing import cast

from warhammer40k_core.core.random_profile_values import RandomProfileValue
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    muster_army,
)
from warhammer40k_core.engine.catalog_materialization_integrity import (
    MaterializedModelPayloadsByUnitId,
    authenticated_catalog_history,
)
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.empty_dedicated_transport_destruction import (
    authenticated_empty_dedicated_transport_casualty_model_ids,
)
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.phase import GameLifecycleError, GameLifecycleStage, SetupStep
from warhammer40k_core.engine.starting_attached_units import (
    StartingAttachedUnitRecord,
    starting_attached_unit_records_for_army,
)
from warhammer40k_core.engine.unit_factory import ModelInstance, ModelInstancePayload, UnitInstance
from warhammer40k_core.engine.unit_resource_state import (
    unit_resource_initializations_for_army,
)
from warhammer40k_core.engine.unit_resources import UnitResourceTransactionKind
from warhammer40k_core.engine.unit_split_runtime import authenticated_split_armies


def validate_mustered_army_consistency(
    *,
    state: GameState,
    config: GameConfig,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
) -> tuple[ArmyDefinition, ...]:
    if not state.army_definitions and not _state_requires_mustered_armies(state):
        if state.catalog_unit_predecessors or state.catalog_materialized_model_ids:
            raise GameLifecycleError("Catalog history requires mustered armies.")
        return ()
    try:
        expected_armies = tuple(
            sorted(
                (
                    muster_army(
                        catalog=config.army_catalog,
                        request=request,
                        model_geometries=config.model_geometries,
                    )
                    for request in config.army_muster_requests
                ),
                key=lambda army: army.player_id,
            )
        )
    except ArmyMusteringError as exc:
        raise GameLifecycleError("Lifecycle config army muster requests are invalid.") from exc
    state_armies = tuple(state.army_definitions)
    if state_armies:
        from warhammer40k_core.engine.random_wounds_initialization import (
            restore_muster_random_wounds,
        )

        expected_armies = restore_muster_random_wounds(
            armies=expected_armies,
            event_records=event_records,
        )
    if _state_requires_mustered_armies(state):
        from warhammer40k_core.engine.enhancement_effects import (
            restore_mustered_enhancement_grants,
        )

        expected_armies = restore_mustered_enhancement_grants(
            state=state, config=config, armies=expected_armies, event_records=event_records
        )
    _validate_starting_attached_mappings_against_muster(
        state=state,
        expected_armies=expected_armies,
    )
    history = authenticated_catalog_history(
        game_id=state.game_id,
        catalog=config.army_catalog,
        model_geometries=config.model_geometries or (),
        expected_armies=expected_armies,
        event_records=event_records,
        decision_records=decision_records,
    )
    if (
        history.predecessors != state.catalog_unit_predecessors
        or state.catalog_materialized_model_ids
        != frozenset(mid for models in history.placements.values() for mid in models)
    ):
        raise GameLifecycleError(
            "Historical catalog roster contradicts authenticated materialization."
        )
    if _state_requires_mustered_armies(state) and not state_armies:
        raise GameLifecycleError("Lifecycle state is missing mustered army definitions.")
    split_armies = authenticated_split_armies(
        state=state,
        expected_armies=expected_armies,
        decision_records=decision_records,
        event_records=event_records,
    )
    from warhammer40k_core.engine.first_placement import replay_placements

    split_armies = replay_placements(state, config, split_armies, decision_records, event_records)
    formation_armies = split_armies
    if state_armies:
        from warhammer40k_core.engine.unit_strength_inventory import (
            starting_strength_records_for_army,
        )

        # Paid replacements have separate authority. Original formations must
        # still match the muster even if the saved boundary witnesses agree.
        registered = {r.unit_instance_id: r for r in state.starting_strength_records}
        if any(
            registered.get(record.unit_instance_id) != record
            for army in formation_armies
            for record in starting_strength_records_for_army(army)
        ):
            raise GameLifecycleError("Starting Strength muster identity drift.")
    if state.stratagem_use_records or sum(len(a.units) for a in state_armies) > sum(
        len(a.units) for a in split_armies
    ):
        from warhammer40k_core.engine.replacement_integrity import authenticated_replacement_armies

        split_armies = authenticated_replacement_armies(
            state=state,
            config=config,
            armies=split_armies,
            event_records=event_records,
            decision_records=decision_records,
        )
    if history.handoffs:
        from warhammer40k_core.engine.catalog_model_materialization_runtime import (
            CATALOG_UNIT_DATASHEET_REPLACED_EVENT,
            armies_with_materialized_unit,
        )
        from warhammer40k_core.engine.fight_model_authority_history import (
            build_model_authority_timeline,
        )

        if state.stage not in {GameLifecycleStage.BATTLE, GameLifecycleStage.COMPLETE}:
            raise GameLifecycleError("Unexpected catalog replacement before battle.")
        timeline = build_model_authority_timeline(
            state=state, event_records=event_records, decision_records=decision_records
        )
        from warhammer40k_core.engine.model_ownership_history import (
            historical_model_ids_by_physical_unit,
        )
        from warhammer40k_core.engine.primary_historical_events import (
            PRIMARY_TURN_START_EVIDENCE_RECORDED_EVENT,
        )
        from warhammer40k_core.engine.primary_turn_start_evidence import (
            PrimaryRulesUnitTurnStartSnapshot,
        )

        affected = {unit.unit_instance_id for unit in history.handoffs}
        owners = historical_model_ids_by_physical_unit(state)
        for order, record in enumerate(event_records):
            if record.event_type != PRIMARY_TURN_START_EVIDENCE_RECORDED_EVENT:
                continue
            if not isinstance(record.payload, dict):
                raise GameLifecycleError("Malformed turn-start replacement evidence.")
            snapshot = PrimaryRulesUnitTurnStartSnapshot.from_payload(
                record.payload.get("primary_rules_unit_turn_start_snapshot")
            )
            for membership in snapshot.rules_unit_memberships:
                for component in membership.component_memberships:
                    if component.unit_instance_id not in affected:
                        continue
                    expected = tuple(
                        mid
                        for mid in owners[component.unit_instance_id]
                        if timeline.has_placed_living_model_before_event(
                            model_instance_id=mid, event_index=order
                        )
                    )
                    if tuple(sorted(component.evaluated_model_instance_ids)) != expected:
                        raise GameLifecycleError("Catalog replacement turn-start membership drift.")
        indices = (
            i
            for i, event in enumerate(event_records)
            if event.event_type == CATALOG_UNIT_DATASHEET_REPLACED_EVENT
        )
        for handoff, index in zip(history.handoffs, indices, strict=True):
            if any(
                model.is_alive
                != timeline.has_living_model_before_event(
                    model_instance_id=model.model_instance_id, event_index=index
                )
                for model in handoff.own_models
            ):
                raise GameLifecycleError("Catalog replacement survivor history drift.")
            split_armies = armies_with_materialized_unit(armies=split_armies, updated_unit=handoff)
    setup_casualty_model_ids: frozenset[str] = frozenset()
    if state.stage is GameLifecycleStage.SETUP:
        setup_casualty_model_ids = authenticated_empty_dedicated_transport_casualty_model_ids(
            state=state,
            event_records=event_records,
        )
    if state_armies and not _armies_match_muster_runtime_state(
        state=state,
        state_armies=state_armies,
        expected_armies=split_armies,
        materialized_model_payloads_by_unit_id=history.placements,
        setup_casualty_model_ids=setup_casualty_model_ids,
    ):
        raise GameLifecycleError("Lifecycle state army definitions do not match config.")
    if state_armies:
        _validate_unit_resource_initialization_consistency(
            state=state,
            expected_armies=expected_armies,
        )
    return formation_armies


def _validate_starting_attached_mappings_against_muster(
    *,
    state: GameState,
    expected_armies: tuple[ArmyDefinition, ...],
) -> None:
    expected_by_id = {
        record.attached_unit_instance_id: record
        for army in expected_armies
        for record in starting_attached_unit_records_for_army(army)
    }
    actual_by_id = {
        record.attached_unit_instance_id: record for record in state.starting_attached_unit_records
    }
    if set(actual_by_id) != set(expected_by_id):
        raise GameLifecycleError("Starting Attached Unit muster mapping identity drift.")
    for attached_unit_id, expected in expected_by_id.items():
        actual = actual_by_id[attached_unit_id]
        if _starting_attached_frozen_mapping(actual) != _starting_attached_frozen_mapping(expected):
            raise GameLifecycleError("Starting Attached Unit muster mapping drift.")


def _starting_attached_frozen_mapping(
    record: StartingAttachedUnitRecord,
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    return record.starting_model_instance_ids_by_component


def _armies_match_muster_runtime_state(
    *,
    state: GameState,
    state_armies: tuple[ArmyDefinition, ...],
    expected_armies: tuple[ArmyDefinition, ...],
    materialized_model_payloads_by_unit_id: MaterializedModelPayloadsByUnitId,
    setup_casualty_model_ids: frozenset[str],
) -> bool:
    if len(state_armies) != len(expected_armies):
        return False
    for state_army, expected_army in zip(state_armies, expected_armies, strict=True):
        # Active choices are runtime state, authenticated separately against the
        # shared decision/event history rather than the immutable muster input.
        state_army = replace(
            state_army,
            units=tuple(
                replace(
                    unit,
                    core_ability_selections=(),
                    own_models=tuple(
                        replace(
                            model,
                            characteristics=tuple(
                                value.without_evaluation()
                                if isinstance(value, RandomProfileValue)
                                else value
                                for value in model.characteristics
                            ),
                        )
                        if any(
                            isinstance(value, RandomProfileValue) for value in model.characteristics
                        )
                        else model
                        for model in unit.own_models
                    ),
                )
                for unit in state_army.units
            ),
        )
        if state.stage not in {
            GameLifecycleStage.BATTLE,
            GameLifecycleStage.COMPLETE,
        }:
            normalized_state_army = replace(
                state_army,
                units=_units_with_authenticated_setup_casualty_muster_wounds(
                    state_army=state_army,
                    expected_army=expected_army,
                    casualty_model_ids=setup_casualty_model_ids,
                ),
            )
            if not _same_model_name_roles(normalized_state_army, expected_army):
                return False
            if normalized_state_army != expected_army:
                return False
            continue
        if state_army.attached_units != expected_army.attached_units:
            return False
        normalized_state_army = replace(
            state_army,
            units=_units_with_expected_muster_wounds(
                state_army=state_army,
                expected_army=expected_army,
                materialized_model_payloads_by_unit_id=(materialized_model_payloads_by_unit_id),
            ),
        )
        if not _same_model_name_roles(normalized_state_army, expected_army):
            return False
        if normalized_state_army != expected_army:
            return False
    return True


def _same_model_name_roles(actual: ArmyDefinition, expected: ArmyDefinition) -> bool:
    def roles(army: ArmyDefinition) -> dict[str, tuple[str | None, bool]]:
        return {
            model.model_instance_id: (
                model.keyword_assignment.name_keyword,
                model.keyword_assignment.name_is_ordinary_keyword,
            )
            for unit in army.units
            for model in unit.own_models
        }

    return roles(actual) == roles(expected)


def _units_with_authenticated_setup_casualty_muster_wounds(
    *,
    state_army: ArmyDefinition,
    expected_army: ArmyDefinition,
    casualty_model_ids: frozenset[str],
) -> tuple[UnitInstance, ...]:
    expected_units_by_id = {unit.unit_instance_id: unit for unit in expected_army.units}
    if {unit.unit_instance_id for unit in state_army.units} != set(expected_units_by_id):
        return state_army.units
    normalized_units: list[UnitInstance] = []
    for state_unit in state_army.units:
        expected_unit = expected_units_by_id[state_unit.unit_instance_id]
        expected_models_by_id = {
            model.model_instance_id: model for model in expected_unit.own_models
        }
        if {model.model_instance_id for model in state_unit.own_models} != set(
            expected_models_by_id
        ):
            return state_army.units
        normalized_models: list[ModelInstance] = []
        for state_model in state_unit.own_models:
            if state_model.model_instance_id not in casualty_model_ids:
                normalized_models.append(state_model)
                continue
            if state_model.current_wounds != 0:
                return state_army.units
            normalized_models.append(
                replace(
                    state_model,
                    wounds_remaining=expected_models_by_id[
                        state_model.model_instance_id
                    ].current_wounds,
                )
            )
        normalized_units.append(replace(state_unit, own_models=tuple(normalized_models)))
    return tuple(normalized_units)


def _units_with_expected_muster_wounds(
    *,
    state_army: ArmyDefinition,
    expected_army: ArmyDefinition,
    materialized_model_payloads_by_unit_id: MaterializedModelPayloadsByUnitId,
) -> tuple[UnitInstance, ...]:
    expected_units_by_id = {unit.unit_instance_id: unit for unit in expected_army.units}
    if {unit.unit_instance_id for unit in state_army.units} != set(expected_units_by_id):
        return state_army.units
    normalized_units: list[UnitInstance] = []
    for state_unit in state_army.units:
        expected_unit = expected_units_by_id[state_unit.unit_instance_id]
        expected_models_by_id = {
            model.model_instance_id: model for model in expected_unit.own_models
        }
        state_models_by_id = {model.model_instance_id: model for model in state_unit.own_models}
        state_model_ids = set(state_models_by_id)
        expected_model_ids = set(expected_models_by_id)
        if not expected_model_ids <= state_model_ids:
            return state_army.units
        extra_model_ids = state_model_ids.difference(expected_model_ids)
        materialized_payloads = materialized_model_payloads_by_unit_id.get(
            state_unit.unit_instance_id,
            {},
        )
        if not extra_model_ids <= set(materialized_payloads) or any(
            not _runtime_model_matches_materialization_event(
                model=state_models_by_id[model_id],
                event_payload=materialized_payloads[model_id],
            )
            for model_id in extra_model_ids
        ):
            return state_army.units
        normalized_units.append(
            replace(
                state_unit,
                own_models=tuple(
                    replace(
                        state_models_by_id[model_id],
                        wounds_remaining=expected_models_by_id[model_id].current_wounds,
                    )
                    for model_id in expected_unit.own_model_ids()
                ),
            )
        )
    return tuple(normalized_units)


def _runtime_model_matches_materialization_event(
    *,
    model: ModelInstance,
    event_payload: dict[str, JsonValue],
) -> bool:
    event_model = ModelInstance.from_payload(cast(ModelInstancePayload, event_payload))
    event_payload = cast(
        dict[str, JsonValue],
        replace(
            event_model,
            characteristics=tuple(
                value.without_evaluation() if isinstance(value, RandomProfileValue) else value
                for value in event_model.characteristics
            ),
        ).to_payload(),
    )
    runtime_payload = model.to_payload()
    if set(runtime_payload) != set(event_payload):
        return False
    event_wounds_remaining = event_payload.get("wounds_remaining")
    if type(event_wounds_remaining) is not int:
        return False
    runtime_payload["wounds_remaining"] = event_wounds_remaining
    return bool(runtime_payload == event_payload)


def _validate_unit_resource_initialization_consistency(
    *,
    state: GameState,
    expected_armies: tuple[ArmyDefinition, ...],
) -> None:
    expected: dict[tuple[str, str, str], tuple[int, str]] = {}
    for army in expected_armies:
        for initialization in unit_resource_initializations_for_army(army):
            key = (
                army.player_id,
                initialization.unit_instance_id,
                initialization.resource_kind,
            )
            if key in expected:
                raise GameLifecycleError("Mustered unit resource initialization is duplicated.")
            expected[key] = (initialization.amount, initialization.source_rule_id)
    actual: dict[tuple[str, str, str], tuple[int, str]] = {}
    for ledger in state.unit_resource_ledgers:
        for transaction in ledger.transactions:
            if transaction.transaction_kind is not UnitResourceTransactionKind.INITIALIZE:
                continue
            key = (ledger.player_id, ledger.unit_instance_id, transaction.resource_kind)
            if key in actual:
                raise GameLifecycleError("Unit resource ledger initialization is duplicated.")
            actual[key] = (transaction.amount, transaction.source_rule_id)
    if actual != expected:
        raise GameLifecycleError(
            "Lifecycle unit resource initializations do not match source-backed roster choices."
        )


def _state_requires_mustered_armies(state: GameState) -> bool:
    if state.stage is not GameLifecycleStage.SETUP:
        return True
    if state.setup_step_index is None:
        return True
    muster_step_index = _setup_step_index_or_none(state, SetupStep.MUSTER_ARMIES)
    if muster_step_index is None:
        raise GameLifecycleError("Lifecycle state setup sequence must include MUSTER_ARMIES.")
    return state.setup_step_index > muster_step_index


def _setup_step_index_or_none(state: GameState, step: SetupStep) -> int | None:
    for index, candidate in enumerate(state.setup_sequence):
        if candidate is step:
            return index
    return None
