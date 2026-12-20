"""December Epidemius. A battle-long, resettable count spans multiple turns.

Only the counter is bespoke. Derive it from authenticated model deaths and the
owner's Command openings, including capped awards. Never retain a second mutable
copy of the count. Attachments, saves, sequencing and CP use their normal owners.
"""

from __future__ import annotations

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.attack_gathering_dependencies import AttackGatheringDependency
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_leading_source_unit_applies,
)
from warhammer40k_core.engine.command_phase_start_sequencing import command_start_timing_context
from warhammer40k_core.engine.command_points import CommandPointGainStatus, CommandPointSourceKind
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.event_log import EventRecord, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventContext,
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventResult,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.model_destruction_cause_authority import (
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_event_candidates import runtime_event_candidate
from warhammer40k_core.engine.runtime_modifiers import (
    SaveOptionModifierBinding,
    SaveOptionModifierContext,
)
from warhammer40k_core.engine.save_modifier_operations import (
    save_options_with_invulnerable_characteristic,
)
from warhammer40k_core.engine.saves import SaveOption
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008,
)

SHEET = "40k-app:v1008:chaos-daemons:epidemius"
DATASHEET = "000001129"
_THRESHOLD = 7
BLESSING = DATASHEET + ":blessed-by-the-plague-god"
ABILITY = DATASHEET + ":tally-of-pestilence"
SOURCE = f"{SHEET}:{ABILITY}"
SUBSCRIPTION = RuntimeContentEventSubscription(
    subscription_id=ABILITY,
    source_rule_id=SOURCE,
    trigger_kind=TimingTriggerKind.START_PHASE,
    handler_id=ABILITY,
    filters={"phase": BattlePhase.COMMAND.value},
)


def _active(state: GameState, unit: UnitInstance, rule: str) -> tuple[str, ...]:
    if unit.datasheet_id != DATASHEET or SHEET not in unit.datasheet_source_ids:
        return ()
    sheet = chaos_daemons_admission_v1008.expanded_catalog()[0].datasheet_by_id(DATASHEET)
    (expected,) = (
        a for a in sheet.abilities if a.ability_id == rule and a.source_id == f"{SHEET}:{rule}"
    )
    if tuple(a for a in unit.datasheet_abilities if a.ability_id == rule) != (expected,):
        raise GameLifecycleError("December bearer ability descriptor drift.")
    return active_ability_model_ids_for_unit(state=state, unit=unit)


def _blessed(context: SaveOptionModifierContext) -> tuple[SaveOption, ...]:
    target = context.allocated_model_instance_id
    if target is None or not context.save_options:
        return context.save_options
    state = context.state
    view = rules_unit_view_by_id(state=state, unit_instance_id=context.target_unit_instance_id)
    if not view.is_attached_rules_unit or not any(
        m.model_instance_id == target and (m.is_alive or target in view.retained_model_ids)
        for m in view.own_models
    ):
        return context.save_options
    for component in view.rules_present_components:
        unit = component.unit
        if (
            component.role == "leader"
            and _active(state, unit, BLESSING)
            and conditional_leading_source_unit_applies(
                state=state,
                rules_unit_instance_id=view.unit_instance_id,
                source_unit_instance_id=unit.unit_instance_id,
            )
        ):
            return save_options_with_invulnerable_characteristic(
                context.save_options, target_number=4, source_id=BLESSING, only_if_better=True
            )
    return context.save_options


SAVE = SaveOptionModifierBinding(
    BLESSING,
    f"{SHEET}:{BLESSING}",
    _blessed,
    gathering_dependency=AttackGatheringDependency.TARGET_ONLY,
    gathering_modified_characteristics=(Characteristic.INVULNERABLE_SAVE,),
)


def unspent_command_tally(*, state: GameState, owner: str, records: tuple[EventRecord, ...]) -> int:
    """Snapshot each Command opening. Later losses in the window belong to the next tally."""
    killers = {
        model.model_instance_id
        for army in state.army_definitions
        if army.player_id == owner
        for unit in army.units
        for model in unit.own_models
        if "NURGLE" in model.keywords and "LEGIONES DAEMONICA" in model.faction_keywords
    }
    enemies = {
        unit.unit_instance_id
        for army in state.army_definitions
        if army.player_id != owner
        for unit in army.units
    }
    openings = {
        n: validate_json_value(
            {
                "timing_window": command_start_timing_context(
                    state, battle_round=n, active_player_id=owner
                ).timing_window.to_payload(),
                "resolution_order": [],
            }
        )
        for n in range(1, state.battle_round + 1)
    }
    seen: set[str] = set()
    paid_rounds: set[int] = set()
    tally = 0
    snapshot = 0
    opened = 0
    for index, record in enumerate(records):
        payload = record.payload
        if record.event_type == "timing_window_opened":
            number = next((n for n, w in openings.items() if w == payload), None)
            if number is not None:
                if number <= opened:
                    raise GameLifecycleError("Tally Command openings are out of order.")
                opened = number
                snapshot = tally
        elif record.event_type == "model_destroyed":
            receipt = consumed_model_destruction_cause_authority_for_event(
                state=state, event=record
            )
            if receipt.cause_id in seen or not receipt.source_authority_finalized:
                raise GameLifecycleError("Tally requires distinct completed destruction causes.")
            seen.add(receipt.cause_id)
            attribution = ModelDestructionAttribution.from_model_destroyed_payload(payload)
            if (
                receipt.physical_unit_instance_id in enemies
                and attribution.destroying_player_id == owner
                and attribution.source_model_instance_id in killers
            ):
                tally += 1
        elif (
            record.event_type in {"command_points_gained", "command_points_gain_capped"}
            and isinstance(payload, dict)
            and payload.get("source_id") == SOURCE
            and payload.get("player_id") == owner
        ):
            if not opened or payload.get("battle_round") != opened or snapshot < _THRESHOLD:
                raise GameLifecycleError("Tally reset lacks its qualifying Command opening.")
            _verify_reset(
                state=state,
                owner=owner,
                records=records,
                index=index,
                opened=opened,
                snapshot=snapshot,
            )
            if record.event_type == "command_points_gained":
                paid_rounds.add(opened)
            tally -= snapshot
            snapshot = 0
    if opened != state.battle_round:
        raise GameLifecycleError("Tally requires the authenticated Command start window.")
    if paid_rounds != {
        tx.battle_round
        for tx in state.command_point_ledger_for_player(owner).transactions
        if tx.source_id == SOURCE
    }:
        raise GameLifecycleError("Tally ledger and gain history disagree.")
    return snapshot


def _verify_reset(
    *,
    state: GameState,
    owner: str,
    records: tuple[EventRecord, ...],
    index: int,
    opened: int,
    snapshot: int,
) -> None:
    record = records[index]
    payload = record.payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Tally reset requires a gain receipt.")
    ledger = state.command_point_ledger_for_player(owner)
    paid = [
        tx for tx in ledger.transactions if tx.source_id == SOURCE and tx.battle_round == opened
    ]
    following = records[index + 1] if index + 1 < len(records) else None
    result = (
        following.payload.get("result")
        if following is not None
        and following.event_type == "runtime_content_event_resolved"
        and isinstance(following.payload, dict)
        else None
    )
    replay = result.get("replay_payload") if isinstance(result, dict) else None
    if (
        not isinstance(result, dict)
        or result.get("status") != "applied"
        or result.get("subscription_id") != ABILITY
        or result.get("source_rule_id") != SOURCE
        or not isinstance(replay, dict)
        or replay.get("count") != snapshot
        or replay.get("gain") != payload
        or payload.get("requested_amount") != 1
        or payload.get("source_kind") != CommandPointSourceKind.OTHER.value
    ):
        raise GameLifecycleError("Tally reset requires its matching runtime result.")
    if record.event_type == "command_points_gained":
        if (
            len(paid) != 1
            or paid[0].amount != 1
            or paid[0].source_kind is not CommandPointSourceKind.OTHER
            or paid[0].cap_exempt
            or payload.get("status") != CommandPointGainStatus.APPLIED.value
            or payload.get("transaction") != paid[0].to_payload()
            or payload.get("applied_amount") != 1
        ):
            raise GameLifecycleError("Tally gain lacks its ledger transaction.")
    else:
        _, capped = ledger.gain(
            battle_round=opened,
            amount=1,
            source_id=SOURCE,
            source_kind=CommandPointSourceKind.OTHER,
        )
        if (
            paid
            or capped.status is not CommandPointGainStatus.CAPPED
            or payload != capped.to_payload()
        ):
            raise GameLifecycleError("Tally reset lacks its gain cap.")


def _eligible(context: RuntimeContentEventContext) -> tuple[str, int] | None:
    event, state = context.event, context.state
    if (
        event.player_id != event.active_player_id
        or event.player_id != state.active_player_id
        or event.phase is not BattlePhaseKind.COMMAND
        or event.trigger_kind is not TimingTriggerKind.START_PHASE
        or event.battle_round != state.battle_round
        or event.game_id != state.game_id
        or state.current_battle_phase is not BattlePhase.COMMAND
        or len(state.model_destruction_cause_authorities) < _THRESHOLD
    ):
        return None
    owner = event.player_id
    army = state.army_definition_for_player(owner)
    if army is None:
        return None
    for unit in army.units:
        for bearer in _active(state, unit, ABILITY):
            window = command_start_timing_context(
                state, battle_round=state.battle_round, active_player_id=owner
            ).timing_window
            if (
                event.event_id != f"{window.window_id}:runtime:{owner}"
                or event.event_payload
                != validate_json_value(
                    {"timing_window": window.to_payload(), "resolution_order": []}
                )
            ):
                raise GameLifecycleError("Tally Command window identity drift.")
            count = unspent_command_tally(
                state=state, owner=owner, records=context.decisions.event_log.records
            )
            return (bearer, count) if count >= _THRESHOLD else None
    return None


def candidates(context: RuntimeContentEventContext) -> tuple[TimingRuleCandidate, ...]:
    occurrence = _eligible(context)
    if occurrence is None:
        return ()
    bearer, count = occurrence
    candidate = runtime_event_candidate(
        context,
        SUBSCRIPTION,
        occurrence_id=bearer,
        requirement=SequencingRequirement.MANDATORY,
        handler=resolve,
        source_payload={"source_model_id": bearer, "count": count},
    )
    return () if candidate is None else (candidate,)


def resolve(context: RuntimeContentEventContext) -> RuntimeContentEventResult:
    occurrence = _eligible(context)
    if occurrence is None:
        raise GameLifecycleError("Tally is not eligible at this Command start.")
    bearer, count = occurrence
    gain = context.state.gain_command_points(
        player_id=context.event.player_id,
        amount=1,
        source_id=SOURCE,
        source_kind=CommandPointSourceKind.OTHER,
    )
    gain_payload = validate_json_value(gain.to_payload())
    context.decisions.event_log.append(
        "command_points_gained"
        if gain.status is CommandPointGainStatus.APPLIED
        else "command_points_gain_capped",
        gain_payload,
    )
    return RuntimeContentEventResult.applied(
        SUBSCRIPTION,
        replay_payload=validate_json_value(
            {"source_model_id": bearer, "count": count, "gain": gain_payload}
        ),
    )


HANDLER = RuntimeContentEventHandlerBinding(
    handler_id=ABILITY, handler=resolve, candidate_handler=candidates
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=SHEET,
        event_subscriptions=(SUBSCRIPTION,),
        event_handler_bindings=(HANDLER,),
        save_option_modifier_bindings=(SAVE,),
    )
