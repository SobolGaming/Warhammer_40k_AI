"""A source-backed commitment window before a selected unit chooses a grant."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec, DiceRollState
from warhammer40k_core.core.modified_dice import ModifiedRollResult, UnmodifiedRollResult
from warhammer40k_core.engine.catalog_selected_target_test_modifiers import (
    LEADERSHIP_TEST_ROLL_TYPE,
    selected_target_test_roll_modifiers,
)
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
    continue_mortal_wound_application,
)
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import resolve_mortal_wound_decision
from warhammer40k_core.engine.nonattack_modifier_evaluation import evaluate_leadership_modifiers
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

if TYPE_CHECKING:
    from collections.abc import Callable

    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
        MortalWoundFeelNoPainContinuationContext,
    )
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
    from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext

    type LeadershipPermissionProvider = Callable[
        [GameState, str, str, UnitGrantPreparation],
        tuple[SourceBackedRerollPermissionContext, ...],
    ]


PREPARATION_KEY = "unit_grant_preparation"
COMMITMENT_RESULT_KEY = "unit_grant_commitment_result_id"


@dataclass(frozen=True, slots=True)
class UnitGrantPreparation:
    source_rule_id: str
    label: str
    leadership_roll_type: str
    mortal_wounds_roll_type: str
    mortal_wound_source_kind: str
    resolved_event_type: str
    pending_event_type: str
    auto_pass: bool = False

    @property
    def option_id(self) -> str:
        return f"{self.source_rule_id}:commit"

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "source_rule_id": self.source_rule_id,
            "label": self.label,
            "leadership_roll_type": self.leadership_roll_type,
            "mortal_wounds_roll_type": self.mortal_wounds_roll_type,
            "mortal_wound_source_kind": self.mortal_wound_source_kind,
            "resolved_event_type": self.resolved_event_type,
            "pending_event_type": self.pending_event_type,
            "auto_pass": self.auto_pass,
        }

    @classmethod
    def from_payload(cls, payload: JsonValue) -> UnitGrantPreparation:
        if not isinstance(payload, dict) or type(payload.get("auto_pass")) is not bool:
            raise GameLifecycleError("Invalid unit grant preparation.")
        auto_pass = payload["auto_pass"]
        assert isinstance(auto_pass, bool)
        return cls(
            source_rule_id=_string(payload, "source_rule_id"),
            label=_string(payload, "label"),
            leadership_roll_type=_string(payload, "leadership_roll_type"),
            mortal_wounds_roll_type=_string(payload, "mortal_wounds_roll_type"),
            mortal_wound_source_kind=_string(payload, "mortal_wound_source_kind"),
            resolved_event_type=_string(payload, "resolved_event_type"),
            pending_event_type=_string(payload, "pending_event_type"),
            auto_pass=auto_pass,
        )


@dataclass(frozen=True, slots=True)
class LeadershipRerollSource:
    """Printed bearer and any additional eligibility needed at commitment."""

    preparation: UnitGrantPreparation
    source_id: str
    datasheet_id: str
    model_profile_id: str
    wargear_id: str | None
    requires_leading: bool


class _PreparedGrant(Protocol):
    @property
    def preparation(self) -> UnitGrantPreparation | None: ...


def preparation_for(grants: tuple[_PreparedGrant, ...]) -> UnitGrantPreparation | None:
    preparations = {grant.preparation for grant in grants if grant.preparation is not None}
    if len(preparations) > 1:
        raise GameLifecycleError("Selected unit grants have conflicting preparations.")
    return next(iter(preparations), None)


@dataclass(frozen=True, slots=True)
class CommitmentBonus:
    """An optional once-per-battle activation made with the original commitment."""

    ability_id: str
    source_id: str
    source_unit_id: str
    label: str

    def option(
        self, preparation: UnitGrantPreparation, payload: dict[str, JsonValue]
    ) -> DecisionOption:
        return DecisionOption(
            option_id=f"{preparation.option_id}:{self.ability_id}",
            label=f"Make a {preparation.label} with {self.label}",
            payload={
                **payload,
                "commit": True,
                "commitment_bonus": self.ability_id,
                "source_id": self.source_id,
                "source_unit_instance_id": self.source_unit_id,
            },
        )


def accepted_commitment(preparation: UnitGrantPreparation, result: DecisionResult) -> bool:
    if result.selected_option_id == preparation.option_id:
        return True
    data = result.payload
    return (
        isinstance(data, dict)
        and data.get("commit") is True
        and isinstance(ability := data.get("commitment_bonus"), str)
        and result.selected_option_id == f"{preparation.option_id}:{ability}"
    )


def _record_bonus(
    state: GameState,
    preparation: UnitGrantPreparation,
    request: DecisionRequest,
    result: DecisionResult,
    phase: BattlePhase,
) -> None:
    from warhammer40k_core.engine.generic_rule_ability_registry_defaults import (
        registered_commitment_bonus,
    )

    payload = request.payload
    player = result.actor_id
    if not isinstance(payload, dict) or player is None or state.active_player_id is None:
        raise GameLifecycleError("Commitment bonus lacks its phase or player.")
    unit = _string(payload, "unit_instance_id")
    bonus = registered_commitment_bonus(
        state,
        preparation,
        player,
        unit,
        request.request_id,
    )
    if bonus is None or result.payload != bonus.option(preparation, payload).payload:
        raise GameLifecycleError("Commitment bonus is unavailable.")
    use_id = f"{bonus.ability_id}:{bonus.source_unit_id}"
    if any(effect.effect_id == use_id for effect in state.persisting_effects):
        return  # The same accepted choice may resume after a modifier or reroll.
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit)
    targets = tuple(dict.fromkeys((unit, *view.component_unit_instance_ids)))
    for key, recipients, expiration in (
        (use_id, (bonus.source_unit_id,), EffectExpiration.end_of_battle()),
        (
            use_id + ":phase",
            targets,
            EffectExpiration.end_phase(
                battle_round=state.battle_round,
                phase=phase,
                player_id=state.active_player_id,
            ),
        ),
    ):
        state.record_persisting_effect(
            PersistingEffect(
                effect_id=key,
                source_rule_id=bonus.ability_id,
                owner_player_id=player,
                target_unit_instance_ids=recipients,
                started_battle_round=state.battle_round,
                started_phase=phase,
                expiration=expiration,
                effect_payload={
                    "effect_kind": (
                        "commitment_bonus_used" if key == use_id else "commitment_bonus_active"
                    ),
                    "source_id": bonus.source_id,
                    "source_unit_instance_id": bonus.source_unit_id,
                    "commitment_request_id": request.request_id,
                    "commitment_result_id": result.result_id,
                },
            )
        )


def commitment_decision(
    *,
    state: GameState,
    request_id: str,
    decision_type: str,
    actor_id: str,
    phase: BattlePhase,
    unit_id: str,
    selection_request_id: str,
    selection_result_id: str,
    preparation: UnitGrantPreparation,
    decline_option_id: str,
) -> DecisionRequest:
    payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": phase.value,
        "unit_instance_id": unit_id,
        "selection_request_id": selection_request_id,
        "selection_result_id": selection_result_id,
        PREPARATION_KEY: preparation.to_payload(),
    }
    from warhammer40k_core.engine.generic_rule_ability_registry_defaults import (
        registered_commitment_bonus,
    )

    bonus = registered_commitment_bonus(state, preparation, actor_id, unit_id, request_id)
    extra = () if bonus is None else (bonus.option(preparation, payload),)
    return DecisionRequest(
        request_id=request_id,
        decision_type=decision_type,
        actor_id=actor_id,
        payload=payload,
        options=(
            DecisionOption(
                option_id=decline_option_id,
                label=f"Decline {preparation.label}",
                payload={**payload, "commit": False},
            ),
            DecisionOption(
                option_id=preparation.option_id,
                label=f"Make a {preparation.label}",
                payload={**payload, "commit": True},
            ),
            *extra,
        ),
    )


def commitment_request(
    *,
    state: GameState,
    decisions: DecisionController,
    decision_type: str,
    actor_id: str,
    phase: BattlePhase,
    unit_id: str,
    selection_request_id: str,
    selection_result_id: str,
    preparation: UnitGrantPreparation,
    decline_option_id: str,
) -> LifecycleStatus:
    request = commitment_decision(
        state=state,
        request_id=state.next_decision_request_id(),
        decision_type=decision_type,
        actor_id=actor_id,
        phase=phase,
        unit_id=unit_id,
        selection_request_id=selection_request_id,
        selection_result_id=selection_result_id,
        preparation=preparation,
        decline_option_id=decline_option_id,
    )
    if not isinstance(request.payload, dict):
        raise GameLifecycleError("Invalid typed commitment request.")
    payload = request.payload
    decisions.request_decision(request)
    return LifecycleStatus.waiting_for_decision(
        stage=state.stage,
        decision_request=request,
        payload={"phase": phase.value, "decision_type": decision_type, **payload},
    )


def is_commitment_request(request: DecisionRequest) -> bool:
    return isinstance(request.payload, dict) and PREPARATION_KEY in request.payload


def validate_commitment(
    *,
    request: DecisionRequest,
    result: DecisionResult,
    preparation: UnitGrantPreparation | None,
    unit_id: str,
    selection_request_id: str,
    selection_result_id: str,
) -> None:
    payload = request.payload
    if (
        not isinstance(payload, dict)
        or preparation is None
        or payload.get(PREPARATION_KEY) != preparation.to_payload()
        or payload.get("unit_instance_id") != unit_id
        or payload.get("selection_request_id") != selection_request_id
        or payload.get("selection_result_id") != selection_result_id
        or not isinstance(result.payload, dict)
    ):
        raise GameLifecycleError("Selected unit grant commitment context drifted.")
    expected = {**payload, "commit": result.selected_option_id == preparation.option_id}
    if "commitment_bonus" in result.payload:
        result.validate_for_request(request)
        if not accepted_commitment(preparation, result):
            raise GameLifecycleError("Invalid optional commitment.")
        expected["commit"] = True
        for key in ("commitment_bonus", "source_id", "source_unit_instance_id"):
            expected[key] = _string(result.payload, key)
    if expected != result.payload:
        raise GameLifecycleError("Selected unit grant result differs from its commitment.")


def commitment_record_result(decisions: DecisionController, result_id: str) -> DecisionResult:
    for record in reversed(decisions.records):
        if record.result.result_id == result_id and is_commitment_request(record.request):
            return record.result
    raise GameLifecycleError("Selected unit grant commitment record is missing.")


def resolve_commitment(
    *,
    state: GameState,
    decisions: DecisionController,
    runtime_modifier_registry: RuntimeModifierRegistry,
    result: DecisionResult,
    phase: BattlePhase,
    leadership_permissions: tuple[SourceBackedRerollPermissionContext, ...] = (),
    continuation: tuple[DiceRollState, DecisionResult] | None = None,
) -> LifecycleStatus | None:
    request = decisions.record_for_result(result).request
    if not isinstance(request.payload, dict):
        raise GameLifecycleError("Selected unit grant commitment requires a payload.")
    preparation = UnitGrantPreparation.from_payload(request.payload[PREPARATION_KEY])
    if not accepted_commitment(preparation, result):
        raise GameLifecycleError("Selected unit grant preparation requires commitment.")
    unit = rules_unit_view_by_id(
        state=state, unit_instance_id=_string(request.payload, "unit_instance_id")
    )
    if unit.owner_player_id != result.actor_id:
        raise GameLifecycleError("Selected unit grant commitment owner drifted.")
    if result.selected_option_id != preparation.option_id and continuation is None:
        _record_bonus(state, preparation, request, result, phase)
    payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": phase.value,
        "source_rule_id": preparation.source_rule_id,
        "player_id": unit.owner_player_id,
        "unit_instance_id": unit.unit_instance_id,
        "selection_request_id": request.payload["selection_request_id"],
        "selection_result_id": request.payload["selection_result_id"],
        "commitment_request_id": request.request_id,
        COMMITMENT_RESULT_KEY: result.result_id,
        "leadership_target": None,
        "leadership_roll": None,
        "leadership_modified_roll": None,
        "leadership_auto_pass": preparation.auto_pass,
        "passed": True,
        "d3_result": None,
        "mortal_wound_application": None,
    }
    if preparation.auto_pass:
        decisions.event_log.append(preparation.resolved_event_type, payload)
        return None
    event_count = len(decisions.event_log.records) if continuation else 0
    evaluation = evaluate_leadership_modifiers(
        state=state,
        decisions=decisions,
        unit_instance_id=unit.unit_instance_id,
        occurrence_id=f"leadership-test:{result.result_id}",
        ability_index=runtime_modifier_registry.modifier_permission_index(unit.owner_player_id),
        runtime_modifier_registry=runtime_modifier_registry,
        roll_modifiers=selected_target_test_roll_modifiers(
            state=state,
            unit_instance_id=unit.unit_instance_id,
            roll_type=LEADERSHIP_TEST_ROLL_TYPE,
        ),
        source_context={
            "continuation": PREPARATION_KEY,
            "phase": phase.value,
            COMMITMENT_RESULT_KEY: result.result_id,
        },
    )
    if continuation and (
        evaluation.pending_status is not None or decisions.event_log.records_since(event_count)
    ):
        raise GameLifecycleError("Leadership modifiers changed during reroll.")
    if evaluation.pending_status is not None:
        return evaluation.pending_status
    dice = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    if continuation is not None:
        original, choice = continuation
        leadership_roll = dice.resolve_reroll(
            original,
            request=decisions.record_for_result(choice).request,
            result=choice,
            record_decision=False,
        )
    else:
        leadership_roll = dice.roll(
            DiceRollSpec(
                expression=DiceExpression(quantity=2, sides=6),
                reason=f"{preparation.label} Leadership test for {unit.unit_instance_id}",
                roll_type=preparation.leadership_roll_type,
                actor_id=unit.unit_instance_id,
            )
        )
    if continuation is None and leadership_permissions:
        if (
            len(leadership_permissions) != 1
            or decisions.event_log.records[-2].event_type != "decision_recorded"
        ):
            raise GameLifecycleError("Only the uninterrupted initial test is supported.")
        (grant,) = leadership_permissions
        roll_event = decisions.event_log.records[-1]
        if roll_event.event_type != "dice_rolled":
            raise GameLifecycleError("Missing Leadership roll evidence.")
        pending = dice.build_reroll_request(
            leadership_roll,
            request_id=state.next_decision_request_id(),
            actor_id=unit.owner_player_id,
            permission=grant.permission,
            extra_payload={
                "preparation_request_id": request.request_id,
                "preparation_result_id": result.result_id,
                "origin": request.payload,
                "original_event_id": roll_event.event_id,
                "source": grant.source_payload,
            },
        )
        decisions.request_decision(pending)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage,
            decision_request=pending,
            payload={"phase": phase.value, "decision_type": pending.decision_type},
        )
    modified_roll = ModifiedRollResult.from_unmodified(
        UnmodifiedRollResult.from_state(leadership_roll), modifiers=evaluation.roll_modifiers
    )
    payload.update(
        leadership_target=evaluation.leadership_target,
        leadership_roll=validate_json_value(leadership_roll.to_payload()),
        leadership_modified_roll=validate_json_value(modified_roll.to_payload()),
        passed=modified_roll.final_value >= evaluation.leadership_target,
    )
    if payload["passed"] is True:
        decisions.event_log.append(preparation.resolved_event_type, payload)
        return None
    d3_result = dice.roll_d3(
        reason=f"{preparation.label} mortal wounds for {unit.unit_instance_id}",
        roll_type=preparation.mortal_wounds_roll_type,
        actor_id=unit.unit_instance_id,
    )
    payload["d3_result"] = validate_json_value(d3_result.to_payload())
    progress = MortalWoundApplicationProgress.start(
        application_id=f"{result.result_id}:{preparation.source_rule_id}:mortal-wounds",
        source_rule_id=preparation.source_rule_id,
        source_context={
            "source_kind": preparation.mortal_wound_source_kind,
            PREPARATION_KEY: preparation.to_payload(),
            "resolution_payload": payload,
        },
        target_unit_instance_id=unit.unit_instance_id,
        defender_player_id=unit.owner_player_id,
        mortal_wounds=d3_result.value,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=unit.owner_player_id,
            source_rules_unit_instance_id=unit.unit_instance_id,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=phase,
            source_step=preparation.mortal_wound_source_kind,
        ),
    )
    routed = continue_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=dice,
    )
    return _finish_mortal_wounds(state=state, decisions=decisions, routed=routed)


def apply_preparation_mortal_wound_decision(
    context: MortalWoundFeelNoPainContinuationContext,
) -> LifecycleStatus | None:
    routed = resolve_mortal_wound_decision(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        next_request_id=context.state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    return _finish_mortal_wounds(state=context.state, decisions=context.decisions, routed=routed)


def _finish_mortal_wounds(
    *, state: GameState, decisions: DecisionController, routed: MortalWoundRoutingResult
) -> LifecycleStatus | None:
    source = routed.progress.source_context
    if not isinstance(source, dict) or not isinstance(source.get("resolution_payload"), dict):
        raise GameLifecycleError("Unit grant preparation lacks mortal wound resolution context.")
    payload = source["resolution_payload"]
    assert isinstance(payload, dict)
    preparation = UnitGrantPreparation.from_payload(source[PREPARATION_KEY])
    if routed.request is not None:
        decisions.request_decision(routed.request)
        decisions.event_log.append(
            preparation.pending_event_type,
            {
                **payload,
                "request_id": routed.request.request_id,
                "remaining_mortal_wounds": routed.progress.remaining_mortal_wounds,
            },
        )
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage,
            decision_request=routed.request,
            payload={
                **payload,
                "decision_type": routed.request.decision_type,
                "source_kind": preparation.mortal_wound_source_kind,
            },
        )
    if routed.application is None:
        raise GameLifecycleError("Unit grant preparation did not finish mortal wound allocation.")
    decisions.event_log.append(
        preparation.resolved_event_type,
        {
            **payload,
            "mortal_wound_application": validate_json_value(routed.application.to_payload()),
        },
    )
    return None


def is_preparation_mortal_wound_source(source_context: JsonValue) -> bool:
    return isinstance(source_context, dict) and PREPARATION_KEY in source_context


def mortal_wound_commitment_result_id(source_context: JsonValue) -> str:
    if not isinstance(source_context, dict):
        raise GameLifecycleError("Selected unit grant mortal wound context is malformed.")
    payload = source_context.get("resolution_payload")
    if not isinstance(payload, dict):
        raise GameLifecycleError("Selected unit grant mortal wound resolution context is missing.")
    return _string(payload, COMMITMENT_RESULT_KEY)


def _string(payload: dict[str, JsonValue], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise GameLifecycleError(f"Unit grant preparation lacks {key}.")
    return value
