"""Movement-end area grants for the December Shadow of Chaos."""

from __future__ import annotations

from functools import cache, partial
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    PersistingEffect,
    PersistingEffectPayload,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.ingress_placement_history import ARRIVAL_TERRAIN_GRANT_EVENT
from warhammer40k_core.engine.mission_terrain import (
    mission_logical_terrain_area_by_id,
    mission_logical_terrain_areas,
    model_intersects_logical_terrain_area,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_component_unit,
)
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndHookBinding, TurnEndRequestContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.geometry.volume import Model

_SHEET = "000001466"
_PROFILE = _SHEET + ":horticulous-slimux"
_ABILITY = _SHEET + ":seed-the-garden-of-nurgle"
_SOURCE = "40k-app:v1008:chaos-daemons:horticulous-slimux:" + _ABILITY
_EVENT = ARRIVAL_TERRAIN_GRANT_EVENT


@cache
def _descriptor() -> DatasheetAbilityDescriptor:
    catalog, _ = chaos_daemons_admission_v1008.expanded_catalog()
    (row,) = [
        a
        for a in catalog.datasheet_by_id(_SHEET).abilities
        if a.ability_id == _ABILITY and a.source_id == _SOURCE
    ]
    if row.effect_description != (
        "At the end of your Movement phase, if this model is within one AREA TERRAIN Feature, "
        "until the end of the battle, that AREA TERRAIN feature is considered to be within "
        "your army\u2019s Shadow of Chaos."
    ):
        raise GameLifecycleError("Shadow terrain source differs from the reviewed descriptor.")
    return row


def binding() -> TurnEndHookBinding:
    return TurnEndHookBinding(
        hook_id=_SOURCE + ":area",
        source_id=_SOURCE,
        trigger_kind=TimingTriggerKind.END_PHASE,
        candidate_handler=_discover,
        history_validator=_validate_history,
    )


def _grant(player: str, unit: str, model: str, area: str, battle_round: int) -> PersistingEffect:
    # Anchor provenance to the physical component. Spatial membership follows
    # the area, even after the model leaves.
    return PersistingEffect(
        effect_id=f"{_SOURCE}:{player}:{area}",
        source_rule_id=_SOURCE,
        owner_player_id=player,
        target_unit_instance_ids=(unit,),
        started_battle_round=battle_round,
        started_phase=BattlePhase.MOVEMENT,
        expiration=EffectExpiration.end_of_battle(),
        effect_payload={"model_id": model, "logical_area_id": area},
    )


def _discover(ctx: TurnEndRequestContext) -> tuple[TimingRuleCandidate, ...]:
    state = ctx.state
    if (
        ctx.completed_phase is not BattlePhase.MOVEMENT
        or state.active_player_id is None
        or state.mission_setup is None
        or state.battlefield_state is None
    ):
        return ()
    player = state.active_player_id
    army = state.army_definition_for_player(player)
    from .army_rule import CHAOS_DAEMONS_FACTION_ID

    if army is None or army.detachment_selection.faction_id != CHAOS_DAEMONS_FACTION_ID:
        return ()
    candidates: list[TimingRuleCandidate] = []
    for unit in army.units:
        if unit.datasheet_id != _SHEET:
            continue
        if tuple(a for a in unit.datasheet_abilities if a.ability_id == _ABILITY) != (
            _descriptor(),
        ):
            raise GameLifecycleError("Shadow terrain owner has an invalid descriptor.")
        physical = placed_alive_geometry_models_for_component_unit(
            state=state, component_unit_instance_id=unit.unit_instance_id
        )
        if not physical:
            continue
        (bearer,) = physical
        if not any(
            m.model_instance_id == bearer.model_id and m.model_profile_id == _PROFILE
            for m in unit.own_models
        ):
            raise GameLifecycleError("Shadow terrain owner profile drifted.")
        for area in mission_logical_terrain_areas(state.mission_setup):
            if not model_intersects_logical_terrain_area(bearer, area=area):
                continue
            grant = _grant(
                player,
                unit.unit_instance_id,
                bearer.model_id,
                area.logical_terrain_area_id,
                state.battle_round,
            )
            if any(e.effect_id == grant.effect_id for e in state.persisting_effects):
                continue
            candidates.append(
                TimingRuleCandidate(
                    participant=_participant(grant),
                    activate=partial(_activate, ctx, grant),
                )
            )
    return tuple(candidates)


def _activate(ctx: TurnEndRequestContext, grant: PersistingEffect) -> None:
    ctx.state.record_persisting_effect(grant)
    ctx.decisions.event_log.append(_EVENT, validate_json_value(grant.to_payload()))


def granted_area_ids(state: GameState, player: str) -> tuple[str, ...]:
    grants = tuple(
        g
        for g in state.persisting_effects
        if g.source_rule_id == _SOURCE and g.owner_player_id == player
    )
    if not grants:
        return ()
    army = state.army_definition_for_player(player)
    if army is None:
        raise GameLifecycleError("Shadow terrain has no player army.")
    return tuple(sorted(_area_id(g, army) for g in grants))


def _area_id(grant: PersistingEffect, army: ArmyDefinition) -> str:
    data = grant.effect_payload
    if (
        not isinstance(data, dict)
        or not isinstance(area := data.get("logical_area_id"), str)
        or not isinstance(owner := data.get("model_id"), str)
    ):
        raise GameLifecycleError("Shadow terrain lacks owner or area.")
    matches = [
        unit
        for unit in army.units
        if unit.datasheet_id == _SHEET
        and any(
            m.model_profile_id == _PROFILE and m.model_instance_id == owner for m in unit.own_models
        )
        and _descriptor() in unit.datasheet_abilities
    ]
    if len(matches) != 1 or grant != _grant(
        army.player_id, matches[0].unit_instance_id, owner, area, grant.started_battle_round
    ):
        raise GameLifecycleError("Shadow terrain grant identity drifted.")
    return area


def _intersects(
    grant: PersistingEffect, mission: MissionSetup, models: tuple[Model, ...], army: ArmyDefinition
) -> bool:
    terrain = mission_logical_terrain_area_by_id(
        mission, logical_terrain_area_id=_area_id(grant, army)
    )
    return any(model_intersects_logical_terrain_area(m, area=terrain) for m in models)


def reaches(state: GameState, player: str, target: str) -> bool:
    grants = [
        e
        for e in state.persisting_effects
        if e.source_rule_id == _SOURCE and e.owner_player_id == player
    ]
    if not grants:
        return False
    from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit

    army = state.army_definition_for_player(player)
    if army is None or state.mission_setup is None:
        raise GameLifecycleError("Shadow terrain lacks its army or mission.")
    models = present_geometry_models_for_rules_unit(state=state, unit_instance_id=target)
    return any(_intersects(g, state.mission_setup, models, army) for g in grants)


def historical(
    context: HistoricalBattleShockAuthorityContext, army: ArmyDefinition, models: tuple[Model, ...]
) -> bool:
    reached = False
    seen: set[str] = set()
    for event in context.event_records[: context.boundary_event_index]:
        if event.event_type != _EVENT:
            continue
        if not isinstance(event.payload, dict):
            raise GameLifecycleError("Shadow terrain event payload drifted.")
        grant = PersistingEffect.from_payload(cast(PersistingEffectPayload, event.payload))
        if grant.effect_id in seen:
            raise GameLifecycleError("Shadow terrain event duplicated.")
        seen.add(grant.effect_id)
        if grant.owner_player_id == army.player_id:
            reached = _intersects(grant, context.mission_setup, models, army) or reached
    return reached


def _participant(grant: PersistingEffect) -> SequencingParticipant:
    return SequencingParticipant(
        participant_id=grant.effect_id,
        player_id=grant.owner_player_id,
        source_rule_id=_SOURCE,
        requirement=SequencingRequirement.MANDATORY,
        payload=grant.effect_payload,
    )


def _verify_position(
    state: GameState, decisions: DecisionController, index: int, grant: PersistingEffect
) -> None:
    from warhammer40k_core.engine.battlefield_state import (
        ModelPlacement,
        geometry_model_for_placement,
    )
    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        physical_model_authority_before_event,
    )

    from .army_rule import CHAOS_DAEMONS_FACTION_ID

    army = state.army_definition_for_player(grant.owner_player_id)
    data = grant.effect_payload
    if (
        army is None
        or army.detachment_selection.faction_id != CHAOS_DAEMONS_FACTION_ID
        or state.mission_setup is None
        or not isinstance(data, dict)
    ):
        raise GameLifecycleError("Shadow terrain source missing.")
    rows = physical_model_authority_before_event(
        state=state,
        event_records=decisions.event_log.records,
        decision_records=decisions.records,
        event_index=index,
    )
    for unit in army.units:
        if unit.datasheet_id != _SHEET:
            continue
        for model in unit.own_models:
            if model.model_instance_id != data.get("model_id"):
                continue
            for row in rows:
                if (
                    row.model_instance_id != model.model_instance_id
                    or row.pose is None
                    or row.presence != "battlefield"
                    or row.wounds_remaining <= 0
                ):
                    continue
                bearer = geometry_model_for_placement(
                    model=model,
                    placement=ModelPlacement(
                        army_id=army.army_id,
                        player_id=army.player_id,
                        unit_instance_id=unit.unit_instance_id,
                        model_instance_id=model.model_instance_id,
                        pose=row.pose,
                        split_origin=unit.split_origin,
                    ),
                )
                if _intersects(grant, state.mission_setup, (bearer,), army):
                    return
    raise GameLifecycleError("Shadow terrain source position does not authorize this area.")


def _validate_history(state: GameState, decisions: DecisionController) -> None:
    from warhammer40k_core.engine.phase import GameLifecycleStage
    from warhammer40k_core.engine.timing_batch_runtime import (
        TIMING_BATCH_EVENT_TYPE,
        timing_batch_from_event,
        timing_batches_from_records,
    )
    from warhammer40k_core.engine.timing_window_events import timing_window_boundary_state

    events = decisions.event_log.records
    granted: dict[str, PersistingEffect] = {}
    completed: set[str] = set()
    from warhammer40k_core.engine.ingress_placement_restrictions import IngressPlacementRestrictions

    for i, event in enumerate(events):
        if event.event_type in ("reinforcement_unit_arrived", "rapid_ingress_resolved"):
            data = event.payload
            if not isinstance(data, dict) or not isinstance(player := data.get("player_id"), str):
                raise GameLifecycleError("Arrival lacks player authority.")
            policy = IngressPlacementRestrictions.from_payload(
                data.get("ingress_placement_restrictions")
            )
            owner_army = state.army_definition_for_player(player)
            if owner_army is None:
                raise GameLifecycleError("Arrival lacks army authority.")
            areas = tuple(
                sorted(
                    _area_id(g, owner_army) for g in granted.values() if g.owner_player_id == player
                )
            )
            for condition in policy.placement_conditions:
                if (
                    condition.logical_terrain_area_ids
                    and condition.logical_terrain_area_ids != areas
                ):
                    raise GameLifecycleError("Arrival terrain does not match prior grants.")
        if (
            event.event_type == TIMING_BATCH_EVENT_TYPE
            and isinstance(event.payload, dict)
            and event.payload.get("transition") == "completed"
        ):
            batch = timing_batch_from_event(event)
            completed.update(
                p.participant_id
                for p in batch.participants
                if p.source_rule_id == _SOURCE
                and batch.completed_participant_ids[-1:] == (p.participant_id,)
            )
        if event.event_type != _EVENT:
            continue
        if i == 0 or i + 1 >= len(events) or not isinstance(event.payload, dict):
            raise GameLifecycleError("Shadow terrain event lacks boundary.")
        grant = PersistingEffect.from_payload(cast(PersistingEffectPayload, event.payload))
        before, after = events[i - 1], events[i + 1]
        selected = timing_batch_from_event(before)
        done = timing_batch_from_event(after)
        ctx = selected.context
        window = ctx.timing_window
        owner = grant.owner_player_id
        number = grant.started_battle_round
        identifier = (
            f"timing-window:{state.game_id}:round-{number:02d}:turn:{owner}:phase:movement:end"
        )
        if (
            grant.source_rule_id != _SOURCE
            or grant.effect_id in granted
            or number > state.battle_round
            or not isinstance(before.payload, dict)
            or before.payload["transition"] != "selected"
            or not isinstance(after.payload, dict)
            or after.payload["transition"] != "completed"
            or selected.selected_participant_id != grant.effect_id
            or _participant(grant) not in selected.participants
            or done.context != ctx
            or done.generation != selected.generation
            or grant.effect_id not in done.completed_participant_ids
            or ctx.conflict_id != identifier
            or ctx.player_ids != state.player_ids
            or ctx.active_player_id != owner
            or window.window_id != identifier
            or window.active_player_id != owner
            or window.battle_round != number
            or window.phase is not BattlePhase.MOVEMENT
            or window.descriptor.trigger_kind is not TimingTriggerKind.END_PHASE
            or window.descriptor.source_rule_id != "core-rules-lifecycle-timing"
            or window.descriptor.source_step != BattlePhase.MOVEMENT.value
        ):
            raise GameLifecycleError("Shadow terrain event does not match Movement end.")
        opened, _ = timing_window_boundary_state(
            decisions=decisions,
            window=window,
            resolution_order=("non_mission_rules", "mission_rules"),
        )
        prior_boundaries = [
            ev.event_type
            for ev in events[: i - 1]
            if ev.event_type in ("timing_window_opened", "timing_window_resolved")
            and isinstance(ev.payload, dict)
            and ev.payload.get("timing_window") == window.to_payload()
        ]
        if not opened or prior_boundaries != ["timing_window_opened"]:
            raise GameLifecycleError("Shadow terrain window must be open during activation.")
        timing_batches_from_records(events=events, records=decisions.records, context=ctx)
        _verify_position(state, decisions, i, grant)
        granted[grant.effect_id] = grant
    active = [e for e in state.persisting_effects if e.source_rule_id == _SOURCE]
    expected = [] if state.stage is GameLifecycleStage.COMPLETE else list(granted.values())
    if completed != set(granted) or active != expected:
        raise GameLifecycleError("Shadow terrain grants differ from Movement-end history.")
