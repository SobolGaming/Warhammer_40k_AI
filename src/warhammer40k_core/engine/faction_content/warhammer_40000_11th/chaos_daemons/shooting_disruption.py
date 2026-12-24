"""Visible opponent Shooting-start selections with a shared D6 outcome table."""

from dataclasses import dataclass

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
    continue_mortal_wound_application,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import resolve_mortal_wound_decision
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierBinding,
    HitRollModifierContext,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.shooting_eligibility_state import SHOOTING_PROHIBITION_EFFECT_KIND
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
    ShootingPhaseStartHookBinding,
    ShootingPhaseStartRequestContext,
    ShootingPhaseStartResultContext,
)
from warhammer40k_core.engine.shooting_selection_range import target_in_range_model_ids
from warhammer40k_core.engine.shooting_targets import unit_has_line_of_sight_to_target
from warhammer40k_core.engine.shooting_terrain_visibility import shooting_terrain_areas_for_state
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008,
)

_KIND = "shooting_disruption"
_PENALTY = "attacking_unit_hit_penalty"


@dataclass(frozen=True, slots=True)
class Disruption:
    sheet: str
    profile: str
    slug: str
    psyker_backlash: bool

    @property
    def source(self) -> str:
        return f"40k-app:v1008:chaos-daemons:{self.profile}:{self.sheet}:{self.slug}"

    @property
    def hook(self) -> str:
        return self.source + ":shooting-start"

    def descriptor(self) -> DatasheetAbilityDescriptor:
        catalog, _ = chaos_daemons_admission_v1008.expanded_catalog()
        (ability,) = (
            a
            for a in catalog.datasheet_by_id(self.sheet).abilities
            if a.ability_id == self.sheet + ":" + self.slug and a.source_id == self.source
        )
        return ability

    def binding(self) -> ShootingPhaseStartHookBinding:
        return ShootingPhaseStartHookBinding(
            hook_id=self.hook,
            source_id=self.source,
            candidate_handler=self.candidates,
            result_handler=self.apply,
        )

    def modifier(self) -> HitRollModifierBinding:
        return HitRollModifierBinding(
            modifier_id=self.hook + ":hit", source_id=self.source, handler=self.hit
        )

    def hit(self, context: HitRollModifierContext) -> int:
        penalties = {
            effect.effect_id
            for effect in context.state.persisting_effects
            if effect.source_rule_id == self.source
            and isinstance(effect.effect_payload, dict)
            and effect.effect_payload.get("effect_kind") == _PENALTY
        }
        if not penalties:
            return 0
        applicable = context.state.persisting_effects_for_unit(context.attacking_unit_instance_id)
        return -1 if any(effect.effect_id in penalties for effect in applicable) else 0

    def template(self, state: GameState, request_id: str) -> DecisionRequest | None:
        active = state.active_player_id
        if (
            active is None
            or state.current_battle_phase is not BattlePhase.SHOOTING
            or state.battlefield_state is None
        ):
            return None
        for army in state.army_definitions:
            if army.player_id == active:
                continue
            common: dict[str, JsonValue] = {
                "game_id": state.game_id,
                "battle_round": state.battle_round,
                "phase": BattlePhase.SHOOTING.value,
                "active_player_id": active,
                "player_id": army.player_id,
                "hook_id": self.hook,
                "source_rule_id": self.source,
                "selection_kind": _KIND,
            }
            options: list[DecisionOption] = []
            for unit in army.units:
                if (
                    unit.datasheet_id != self.sheet
                    or f"40k-app:v1008:chaos-daemons:{self.profile}"
                    not in unit.datasheet_source_ids
                ):
                    continue
                descriptor = self.descriptor()
                if tuple(
                    a for a in unit.datasheet_abilities if a.ability_id == descriptor.ability_id
                ) != (descriptor,):
                    raise GameLifecycleError("Shooting disruption descriptor drift.")
                present = active_ability_model_ids_for_unit(state=state, unit=unit)
                casters = {
                    m.model_instance_id
                    for m in unit.alive_own_models()
                    if m.model_instance_id in present
                    and m.model_profile_id == self.sheet + ":" + self.profile
                    and (not self.psyker_backlash or "PSYKER" in m.keywords)
                }
                if casters:
                    options.extend(
                        _pairs(state, unit, army.player_id, common, casters, descriptor.name)
                    )
            if options:
                if self.psyker_backlash:
                    options.insert(
                        0, DecisionOption("decline", "Decline " + self.descriptor().name, common)
                    )
                return DecisionRequest(
                    request_id=request_id,
                    decision_type=SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
                    actor_id=army.player_id,
                    payload=common,
                    options=tuple(options),
                )
        return None

    def candidates(
        self, context: ShootingPhaseStartRequestContext
    ) -> tuple[TimingRuleCandidate, ...]:
        template = self.template(context.state, "template:" + self.hook)
        if template is None or any(
            r.request.payload == template.payload for r in context.decisions.records
        ):
            return ()
        return (
            timing_candidate_for_request(
                template=template,
                participant_id=self.hook + ":" + str(template.actor_id),
                source_rule_id=self.source,
                requirement=SequencingRequirement.OPTIONAL
                if self.psyker_backlash
                else SequencingRequirement.MANDATORY,
                next_request_id=context.state.next_decision_request_id,
            ),
        )

    def apply(self, context: ShootingPhaseStartResultContext) -> bool | LifecycleStatus:
        req = context.request
        if not isinstance(req.payload, dict) or req.payload.get("hook_id") != self.hook:
            return False
        state = context.state
        if req != self.template(state, req.request_id):
            raise GameLifecycleError("Shooting disruption requires a current visible pair.")
        context.result.validate_for_request(req)
        if context.result.selected_option_id == "decline":
            return True
        choice = context.result.payload
        if not isinstance(choice, dict):
            raise GameLifecycleError("Shooting disruption requires a selected pair.")
        model = _text(choice, "source_model_instance_id")
        dice = DiceRollManager(state.private_rng_seed, event_log=context.decisions.event_log)
        roll = dice.roll(
            DiceRollSpec(
                expression=DiceExpression(quantity=1, sides=6),
                reason=self.descriptor().name,
                roll_type=_KIND,
                actor_id=model,
            )
        )
        face = roll.current_total
        data: dict[str, JsonValue] = {
            **choice,
            "request_id": req.request_id,
            "result_id": context.result.result_id,
            "d6": face,
            "roll_id": roll.original_result.roll_id,
        }
        if face == 1 and self.psyker_backlash:
            return _backlash(context, dice, data)
        if face >= 2:
            effect = PersistingEffect(
                effect_id=self.hook + ":" + req.request_id,
                source_rule_id=self.source,
                owner_player_id=_text(data, "player_id"),
                target_unit_instance_ids=(_text(data, "target_unit_instance_id"),),
                started_battle_round=state.battle_round,
                started_phase=BattlePhase.SHOOTING,
                expiration=EffectExpiration.end_phase(
                    battle_round=state.battle_round,
                    phase=BattlePhase.SHOOTING,
                    player_id=_text(data, "active_player_id"),
                ),
                effect_payload={
                    **data,
                    "effect_kind": SHOOTING_PROHIBITION_EFFECT_KIND if face == 6 else _PENALTY,
                },
            )
            state.record_persisting_effect(effect)
            data["persisting_effect"] = validate_json_value(effect.to_payload())
        context.decisions.event_log.append(_KIND + "_resolved", data)
        return True


MISCHIEF = Disruption("000001118", "the-changeling", "mischief-and-confusion", False)
FASCINATION = Disruption("000001647", "contorted-epitome", "horrible-fascination", True)
PROFILES = (MISCHIEF, FASCINATION)


def _pairs(
    state: GameState,
    unit: UnitInstance,
    player: str,
    common: dict[str, JsonValue],
    casters: set[str],
    label: str,
) -> tuple[DecisionOption, ...]:
    board = state.battlefield_state
    if board is None:
        return ()
    root = rules_unit_view_by_id(
        state=state, unit_instance_id=unit.unit_instance_id
    ).unit_instance_id
    scenario = battlefield_scenario_for_state(state=state)
    options: list[DecisionOption] = []
    for observer in placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=root):
        if observer.model_id not in casters:
            continue
        for enemy in placed_alive_rules_unit_views(state=state):
            target = enemy.unit_instance_id
            if enemy.owner_player_id == player:
                continue
            members = placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=target
            )
            if not target_in_range_model_ids(
                attacker_models=(observer,), target_models=members, range_inches=12
            ):
                continue
            if not unit_has_line_of_sight_to_target(
                state=state,
                scenario=scenario,
                ruleset_descriptor=state.runtime_ruleset_descriptor(),
                observing_unit=unit,
                observer_model_instance_id=observer.model_id,
                target_unit_id=target,
                terrain_features=board.terrain_features,
                terrain_areas=shooting_terrain_areas_for_state(state),
                placed_alive_models_only=True,
            ):
                continue
            options.append(
                DecisionOption(
                    f"disrupt:{observer.model_id}:{target}",
                    f"{label} from {observer.model_id} on {target}",
                    {
                        **common,
                        "source_unit_instance_id": unit.unit_instance_id,
                        "source_rules_unit_instance_id": root,
                        "source_model_instance_id": observer.model_id,
                        "target_unit_instance_id": target,
                    },
                )
            )
    return tuple(options)


def _text(data: dict[str, JsonValue], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise GameLifecycleError("Shooting disruption requires " + key)
    return value


def _backlash(
    context: ShootingPhaseStartResultContext, dice: DiceRollManager, data: dict[str, JsonValue]
) -> bool | LifecycleStatus:
    state = context.state
    root = _text(data, "source_rules_unit_instance_id")
    player = _text(data, "player_id")
    model = _text(data, "source_model_instance_id")
    amount = dice.roll_d3(
        reason="Shooting disruption mortal wounds", roll_type=_KIND + "_d3", actor_id=model
    ).value
    data["mortal_wounds"] = amount
    progress = MortalWoundApplicationProgress.start(
        application_id=_KIND + ":" + context.request.request_id,
        source_rule_id=FASCINATION.source,
        source_context={
            "source_kind": _KIND,
            "phase": BattlePhase.SHOOTING.value,
            "resolution": data,
        },
        target_unit_instance_id=root,
        defender_player_id=player,
        mortal_wounds=amount,
        spill_over=False,
        priority_model_ids=(model,),
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=player,
            source_rules_unit_instance_id=root,
            source_model_instance_id=model,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.SHOOTING,
            source_step=_KIND,
        ),
    )
    routed = continue_mortal_wound_application(
        state=state,
        decisions=context.decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=dice,
    )
    return _route(state, context.decisions, routed) or True


def continuation() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=FASCINATION.hook + ":damage",
        source_id=FASCINATION.source,
        source_kind=_KIND,
        handler=_resume,
        completion_handler=_complete,
    )


def _resume(context: MortalWoundFeelNoPainContinuationContext) -> LifecycleStatus | None:
    routed = resolve_mortal_wound_decision(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        next_request_id=context.state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    return _route(context.state, context.decisions, routed)


def _route(
    state: GameState, decisions: DecisionController, routed: MortalWoundRoutingResult
) -> LifecycleStatus | None:
    if routed.request is not None:
        decisions.request_decision(routed.request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage, decision_request=routed.request
        )
    if routed.application is None:
        raise GameLifecycleError("Shooting disruption damage is incomplete.")
    return _complete(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )


def _complete(context: MortalWoundApplicationCompletionContext) -> LifecycleStatus | None:
    source = context.progress.source_context
    if not isinstance(source, dict) or not isinstance(data := source.get("resolution"), dict):
        raise GameLifecycleError("Missing Shooting disruption resolution.")
    context.decisions.event_log.append(
        _KIND + "_resolved",
        {**data, "mortal_wound_application": validate_json_value(context.application.to_payload())},
    )
    return None
