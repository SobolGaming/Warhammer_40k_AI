"""Estimate casualty cleanup risk from issued choices and qualified repair paths."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import cast

from warhammer40k_core.adapters.battlefield_projection import BattlefieldModelEntityPayload
from warhammer40k_core.adapters.contracts import AdapterGameSession
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.projection import ModelDisplayPayload
from warhammer40k_core.ai.finite_candidates import FiniteCandidateSet
from warhammer40k_core.ai.player_policy import (
    PlayerDecisionContext,
    PlayerPolicy,
    PolicyAction,
    PolicyError,
)
from warhammer40k_core.core.ruleset_descriptor import (
    ConsolidationModeKind,
    FightPhaseStepKind,
    MovementMode,
    RulesetDescriptor,
)
from warhammer40k_core.engine.attack_sequence import current_legal_damage_allocation_model_ids
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.damage_allocation import (
    SELECT_DAMAGE_ALLOCATION_MODEL_DECISION_TYPE,
    destroy_model_by_rule,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.fight_resolution import (
    CONSOLIDATE_ACTION,
    FightMovementProposal,
    build_fight_movement_request,
)
from warhammer40k_core.engine.fight_rules_unit_movement import (
    fight_rules_unit_movement_resolution_violation,
    fight_rules_unit_movement_rule_validation,
    fight_rules_unit_movement_witness_matches_current_status,
    resolve_rules_unit_fight_movement,
    rules_unit_fight_movement_maximum_distance_inches,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE,
)
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.phases.fight import fight_movement_request_context
from warhammer40k_core.engine.phases.shooting_surge_candidates import (
    _attack_casualty_target_ids,  # pyright: ignore[reportPrivateUsage]
)
from warhammer40k_core.engine.physical_engagement import (
    scenario_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.reaction_windows import ReactionWindow, ReactionWindowKind
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.shooting_end_surge_hooks import (
    ShootingEndSurgeContext,
    ShootingEndSurgeHookRegistry,
)
from warhammer40k_core.engine.surge_movement import closest_surge_targets, surge_ineligibility
from warhammer40k_core.engine.triggered_movement import TriggeredMovementDescriptor
from warhammer40k_core.engine.triggered_movement_physical_authority import (
    require_triggered_movement_source_model_placements,
    triggered_movement_witness_matches_source,
)
from warhammer40k_core.engine.triggered_movement_resolution import resolve_triggered_movement
from warhammer40k_core.engine.turn_end_hooks import (
    SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.unit_coherency import UnitCoherencyContext
from warhammer40k_core.geometry.model_geometry import ModelGeometry, ModelGeometryPayload
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model, ModelVolume
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09,
)

CASUALTY_COHERENCY_RISK_POLICY_ID = "post-casualty-coherency-risk-v1"
_MAX_RISK_MODELS = 12
_MAX_REPAIR_CHOICES = 4
_SURGE_WITNESS_FACE = 4
_BLOOD_SURGE_SOURCE = world_eaters_faction_pack_2026_09.blood_surge_rule_ir().source_id


@dataclass(frozen=True, slots=True)
class CasualtyCoherencyRiskPolicy:
    """Rank issued casualties by fixed-pose cleanup risk and qualified repair credit."""

    ruleset: RulesetDescriptor
    assess_repair: bool = False

    def choose(self, context: PlayerDecisionContext) -> PolicyAction:
        return _choose_by_risk(context, self.score_options(context))

    def score_options(self, context: PlayerDecisionContext) -> dict[str, int | None]:
        """Return estimated removal costs, or None for an unassessed formation."""
        candidates = FiniteCandidateSet.from_context(context)
        request = context.request
        payload = request["payload"]
        if context.route.stage != "battle" or not isinstance(payload, dict):
            raise PolicyError("Casualty risk requires a battle casualty request.")
        source = _casualty_source(context.route.decision_type, payload)
        if source is None:
            return dict.fromkeys(candidates.candidate_ids)
        unit_id, model_field = source

        view = context.observation
        battlefield = view["battlefield_view"]
        if battlefield is None:
            return dict.fromkeys(candidates.candidate_ids)
        entities = battlefield["authoritative"]["models_by_id"]
        actor_id = context.route.actor_id
        formation = {
            model_id: entity
            for model_id, entity in entities.items()
            if entity["rules_unit_instance_id"] == unit_id
            and entity["owner_player_id"] == actor_id
            and entity["state"] == "placed"
        }
        choices: dict[str, str] = {}
        for candidate in candidates.candidates:
            option = candidate.option
            option_payload = option["payload"]
            selected = option_payload.get(model_field) if isinstance(option_payload, dict) else None
            choices[option["option_id"]] = _model_id(selected)
        if len(formation) > _MAX_RISK_MODELS or not set(choices.values()) <= formation.keys():
            return dict.fromkeys(choices)
        # Removing the last model of a multi-component group can change which
        # physical units cleanup treats as one formation.
        component_sizes = Counter(entity["unit_instance_id"] for entity in formation.values())
        if len(component_sizes) > 2 or (
            len(component_sizes) == 2
            and any(
                component_sizes[formation[model_id]["unit_instance_id"]] == 1
                for model_id in choices.values()
            )
        ):
            return dict.fromkeys(choices)
        models = _visible_formation(formation, view["model_display_by_id"])
        if models is None:
            return dict.fromkeys(choices)
        coherency = UnitCoherencyContext.from_ruleset_descriptor(
            self.ruleset, unit_instance_id=unit_id
        )
        return {
            option_id: _fixed_pose_cleanup_risk(coherency, _without_model(models, model_id))
            for option_id, model_id in choices.items()
        }


def _choose_by_risk(
    context: PlayerDecisionContext, risks: Mapping[str, int | Fraction | None]
) -> PolicyAction:
    if any(risk is None for risk in risks.values()):
        return context.select_option(next(iter(risks)))
    return context.select_option(
        min(risks, key=lambda option_id: cast(int | Fraction, risks[option_id]))
    )


def choose_registered_casualty(
    policy: PlayerPolicy,
    session: AdapterGameSession,
    context: PlayerDecisionContext,
    *,
    native_request_id: str,
) -> PolicyAction:
    """Find and consume repair evidence inside one exclusive runner dispatch."""
    if (
        not isinstance(policy, CasualtyCoherencyRiskPolicy)
        or not policy.assess_repair
        or not isinstance(session, LocalGameSession)
    ):
        return policy.choose(context)
    risks = policy.score_options(context)
    adjusted = _repair_scores(session, context, native_request_id, risks)
    return _choose_by_risk(context, adjusted)


def _repair_scores(
    session: LocalGameSession,
    context: PlayerDecisionContext,
    native_request_id: str,
    risks: Mapping[str, int | None],
) -> Mapping[str, int | Fraction | None]:
    state = session.lifecycle.state
    native = session.lifecycle.pending_decision_request()
    if (
        state is None
        or native is None
        or native.request_id != native_request_id
        or native.actor_id != context.route.actor_id
        or native.decision_type != SELECT_DAMAGE_ALLOCATION_MODEL_DECISION_TYPE
        or native.decision_type != context.route.decision_type
        or state.current_battle_phase not in {BattlePhase.FIGHT, BattlePhase.SHOOTING}
        or not any(risks.values())
        or any(risk is None for risk in risks.values())
    ):
        return risks
    # The current engine occurrence is part of the authority. A phase label
    # and observation hash can stay unchanged as its movement window closes.
    fight, shooting = state.fight_phase_state, state.shooting_phase_state
    phase = state.current_battle_phase
    sequence = (
        (None if fight is None else fight.attack_sequence)
        if phase is BattlePhase.FIGHT
        else (None if shooting is None else shooting.attack_sequence)
    )
    native_payload = native.payload
    attack = native_payload.get("attack_context") if isinstance(native_payload, dict) else None
    payload = context.request["payload"]
    battlefield = context.observation["battlefield_view"]
    if (
        sequence is None
        or sequence.source_phase is not phase
        or sequence.pending_grouped_damage is None
        or not isinstance(attack, dict)
        or attack.get("sequence_id") != sequence.sequence_id
        or attack.get("attacker_player_id") != sequence.attacker_player_id
        or attack.get("defender_player_id") != native.actor_id
        or sequence.attacker_player_id == native.actor_id
        or not isinstance(payload, dict)
        or battlefield is None
        or set(risks) != {option.option_id for option in native.options}
    ):
        return risks
    source = _casualty_source(native.decision_type, payload)
    assert source is not None
    unit_id, model_field = source
    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if (
        attack.get("target_unit_instance_id") != unit_id
        or rules_unit.owner_player_id != native.actor_id
        or rules_unit.is_attached_rules_unit
    ):
        return risks
    legal_models = current_legal_damage_allocation_model_ids(state=state, attack_sequence=sequence)
    if legal_models is None or set(legal_models) != set(risks):
        return risks
    surge_registry = None
    if phase is BattlePhase.SHOOTING:
        # The phase's current registry owns the trigger. Use only the Blood
        # Surge binding on the detached board, with no unrelated reactions.
        bundle = session.lifecycle._runtime_content_bundle  # pyright: ignore[reportPrivateUsage]
        if (
            state.out_of_phase_shooting_state is not None
            or sequence.attacker_player_id != state.active_player_id
            or bundle is None
        ):
            return risks
        bindings = tuple(
            binding
            for binding in bundle.shooting_end_surge_hook_registry.all_bindings()
            if binding.source_id == _BLOOD_SURGE_SOURCE
        )
        if not bindings or unit_id not in _attack_casualty_target_ids(
            state=state, decisions=session.lifecycle.decision_controller, sequence=sequence
        ):
            # Grouped allocation can precede the chosen model's save, damage
            # and destruction reactions. It cannot authenticate a first death.
            return risks
        surge_registry = ShootingEndSurgeHookRegistry.from_bindings(bindings)

    visible_placed = {
        model_id: entity
        for model_id, entity in battlefield["authoritative"]["models_by_id"].items()
        if entity["state"] == "placed"
    }
    scenario = battlefield_scenario_for_state(state=state)
    if (
        len(visible_placed) > 32
        or set(scenario.battlefield_state.placed_model_ids()) != visible_placed.keys()
    ):
        return risks
    models = _visible_formation(visible_placed, context.observation["model_display_by_id"])
    if models is None:
        return risks
    own = tuple(
        model
        for model in models
        if visible_placed[model.model_id]["rules_unit_instance_id"] == unit_id
    )
    enemies = {
        model.model_id: visible_placed[model.model_id]["rules_unit_instance_id"]
        for model in models
        if visible_placed[model.model_id]["owner_player_id"] == sequence.attacker_player_id
    }
    coherency = UnitCoherencyContext.from_ruleset_descriptor(
        state.runtime_ruleset_descriptor(), unit_instance_id=unit_id
    )
    adjusted: dict[str, int | Fraction | None] = dict(risks)
    split_options = [option for option in native.options if risks[option.option_id]]
    for option in split_options[:_MAX_REPAIR_CHOICES]:
        choice = option.payload
        assert isinstance(choice, dict)
        model_id = _model_id(choice.get(model_field))
        survivors = _without_model(own, model_id)
        if phase is BattlePhase.FIGHT:
            if _verify_fight_repair(
                state,
                context.route.actor_id,
                unit_id,
                model_id,
                survivors,
                models,
                enemies,
                coherency,
            ):
                adjusted[option.option_id] = 0
        elif surge_registry is not None and _verify_blood_surge_repair(
            surge_registry,
            state,
            context,
            unit_id,
            model_id,
            survivors,
            models,
            enemies,
            coherency,
            sequence.attacking_unit_instance_id,
            sequence.attacker_player_id,
        ):
            risk = risks[option.option_id]
            assert risk is not None
            adjusted[option.option_id] = Fraction(5 * risk, 6)
    if (
        session.lifecycle.pending_decision_request() != native
        or session.lifecycle.state is not state
        or state.current_battle_phase is not phase
        or state.fight_phase_state is not fight
        or state.shooting_phase_state is not shooting
    ):
        return risks
    return adjusted


def _verify_fight_repair(
    live: GameState,
    actor: str,
    unit_id: str,
    model_id: str,
    survivors: tuple[Model, ...],
    models: tuple[Model, ...],
    enemies: dict[str, str | None],
    coherency: UnitCoherencyContext,
) -> bool:
    fight = live.fight_phase_state
    if (
        fight is None
        or fight.phase_complete
        or fight.forced_activation_context is not None
        or fight.current_step is not FightPhaseStepKind.FIGHT
        or fight.consolidate_state is None
        or unit_id in fight.consolidate_state.completed_unit_ids
        or actor in fight.consolidate_state.completed_player_ids
    ):
        return False
    # Native ordinary Fight opens its phase-wide Consolidate before turn-end
    # cleanup. The surviving rules unit must be eligible in that step.
    state = deepcopy(live)
    destroy_model_by_rule(state=state, model_instance_id=model_id)
    scenario = battlefield_scenario_for_state(state=state)
    ruleset = state.runtime_ruleset_descriptor()
    authority = fight_movement_request_context(
        state=state,
        fight_state=fight,
        movement_state=replace(fight.consolidate_state, next_player_id=actor),
        unit_instance_id=unit_id,
    )
    eligible = authority["eligible_unit_ids"]
    modes = authority["legal_consolidation_modes"]
    if (
        not isinstance(eligible, list)
        or unit_id not in eligible
        or modes != [ConsolidationModeKind.ONGOING.value]
    ):
        return False
    target_ids = scenario_physically_engaged_enemy_rules_unit_ids(
        scenario=scenario, ruleset_descriptor=ruleset, unit_instance_id=unit_id
    )
    targets = tuple(model for model in models if enemies.get(model.model_id) in target_ids)
    if not target_ids or set(target_ids) != {enemies[model.model_id] for model in targets}:
        return False
    distance = rules_unit_fight_movement_maximum_distance_inches(
        state=state, unit_instance_id=unit_id, proposal_kind=ProposalKind.CONSOLIDATE
    )
    witness = _fight_repair_witness(survivors, targets, coherency, distance)
    if witness is None:
        return False
    proposal = FightMovementProposal(
        proposal_request_id="casualty-preview-consolidate",
        proposal_kind=ProposalKind.CONSOLIDATE,
        unit_instance_id=unit_id,
        movement_phase_action=CONSOLIDATE_ACTION,
        movement_mode=MovementMode.CONSOLIDATE,
        consolidation_mode=ConsolidationModeKind.ONGOING,
        consolidate_target_unit_instance_ids=target_ids,
        witness=witness,
    )
    request = MovementProposalRequest.from_decision_request_payload(
        build_fight_movement_request(
            state_game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=fight.active_player_id,
            request_id=proposal.proposal_request_id,
            actor_id=actor,
            unit_instance_id=unit_id,
            proposal_kind=ProposalKind.CONSOLIDATE,
            source_decision_request_id="casualty-preview",
            source_decision_result_id="casualty-preview-result",
            spatial_context_hash=state.physical_proposal_context_hash(),
            context=authority,
        ).payload
    )
    rule_check = fight_rules_unit_movement_rule_validation(
        scenario=scenario,
        ruleset_descriptor=ruleset,
        proposal_request=request,
        proposal=proposal,
        eligible_unit_ids=(unit_id,),
        state=state,
    )
    if (
        not rule_check.is_valid
        or fight_rules_unit_movement_witness_matches_current_status(
            state=state, scenario=scenario, proposal_request=request, proposal=proposal
        )
        is not None
    ):
        return False
    resolution = resolve_rules_unit_fight_movement(
        scenario=scenario,
        ruleset_descriptor=ruleset,
        proposal=proposal,
        maximum_distance_inches=distance,
        state=state,
    )
    return (
        resolution.coherency_result is not None
        and resolution.coherency_result.is_coherent
        and fight_rules_unit_movement_resolution_violation(
            proposal_request=request,
            proposal=proposal,
            resolution=resolution,
            scenario=scenario,
            ruleset_descriptor=ruleset,
            state=state,
        )
        is None
    )


def _verify_blood_surge_repair(
    registry: ShootingEndSurgeHookRegistry,
    live: GameState,
    context: PlayerDecisionContext,
    unit_id: str,
    model_id: str,
    survivors: tuple[Model, ...],
    models: tuple[Model, ...],
    enemies: dict[str, str | None],
    coherency: UnitCoherencyContext,
    attacker_unit_id: str,
    attacker_player_id: str,
) -> bool:
    state = deepcopy(live)
    destroy_model_by_rule(state=state, model_instance_id=model_id)
    scenario = battlefield_scenario_for_state(state=state)
    if surge_ineligibility(state, unit_id) is not None:
        return False
    target_ids = closest_surge_targets(scenario=scenario, unit_instance_id=unit_id)
    if len(target_ids) != 1:
        return False
    target_id = target_ids[0]
    targets = tuple(model for model in models if enemies.get(model.model_id) == target_id)
    if not targets:
        return False
    shooting = ShootingEndSurgeContext(
        state=state,
        shooting_unit_instance_id=attacker_unit_id,
        shooting_player_id=attacker_player_id,
        reacting_player_id=context.route.actor_id,
        trigger_event_id=context.request["request_id"],
        hit_target_unit_instance_ids=(),
        casualty_target_unit_instance_ids=(unit_id,),
    )
    grants = tuple(
        grant for grant in registry.grants_for(shooting) if grant.unit_instance_id == unit_id
    )
    if len(grants) != 1:
        return False
    grant = grants[0]
    distance = float(_SURGE_WITNESS_FACE + grant.max_distance_bonus_inches)
    engagement = state.runtime_ruleset_descriptor().engagement_policy.horizontal_inches
    witness = _surge_repair_witness(survivors, targets, coherency, distance, engagement)
    if witness is None:
        return False
    placement = scenario.battlefield_state.unit_placement_by_id(unit_id)
    source_placements = require_triggered_movement_source_model_placements(
        scenario=scenario, unit_placement=placement
    )
    if not triggered_movement_witness_matches_source(
        witness=witness, source_model_placements=source_placements
    ):
        return False
    return resolve_triggered_movement(
        scenario=scenario,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        unit_placement=placement,
        descriptor=TriggeredMovementDescriptor(
            movement_kind=grant.movement_kind,
            source_rule_id=_BLOOD_SURGE_SOURCE,
            trigger_timing=ReactionWindow(
                phase=BattlePhase.SHOOTING,
                window_kind=ReactionWindowKind.RULE_TRIGGER,
                source_step="just_after_enemy_unit_has_shot",
                source_event_id=shooting.trigger_event_id,
            ),
            max_distance_inches=distance,
            movement_mode=MovementMode.NORMAL,
            allow_battle_shocked=False,
            allow_within_engagement_range=False,
            one_per_phase=True,
            optional=True,
        ),
        path_witness=witness,
        battle_round=state.battle_round,
        turn_player_id=attacker_player_id,
        battle_shocked_unit_ids=tuple(state.battle_shocked_unit_ids),
        normal_move_states=tuple(state.normal_move_states),
        surge_target_unit_instance_id=target_id,
    ).is_valid


def _fight_repair_witness(
    survivors: tuple[Model, ...],
    targets: tuple[Model, ...],
    coherency: UnitCoherencyContext,
    distance: float,
) -> PathWitness | None:
    result = coherency.validate_models(survivors)
    outlying_groups = {
        violation.related_model_instance_ids
        for violation in result.violations
        if violation.violation_code == "unit_coherency_not_single_group"
    }
    horizontal = coherency.coherency_policy.max_horizontal_inches
    if len(outlying_groups) != 1 or horizontal is None:
        return None
    outliers = outlying_groups.pop()
    groups = (
        tuple(model for model in survivors if model.model_id in outliers),
        tuple(model for model in survivors if model.model_id not in outliers),
    )
    anchor, moving = sorted(
        groups,
        key=lambda group: min(model.range_to(target) for model in group for target in targets),
    )
    start, end = min(
        ((model, ally) for model in moving for ally in anchor),
        key=lambda pair: pair[0].base_distance_to(pair[1]),
    )
    amount = start.base_distance_to(end) - horizontal + 0.01
    if not 0 < amount <= distance:
        return None
    aim = _advance_towards(start.pose, end.pose, amount)
    dx, dy = aim.position.x - start.pose.position.x, aim.position.y - start.pose.position.y
    end_by_id = {
        model.model_id: Pose.at(
            model.pose.position.x + dx,
            model.pose.position.y + dy,
            model.pose.position.z,
            model.pose.facing.degrees,
        )
        for model in moving
    }
    return _coherent_witness(survivors, coherency, end_by_id)


def _surge_repair_witness(
    survivors: tuple[Model, ...],
    targets: tuple[Model, ...],
    coherency: UnitCoherencyContext,
    distance: float,
    engagement: float,
) -> PathWitness | None:
    end_by_id: dict[str, Pose] = {}
    for model in survivors:
        target = min(targets, key=model.range_to)
        # Supply only an approach into Engagement Range. The policy does
        # not search for a maximum approach when engagement is out of reach.
        amount = max(0.0, model.base_distance_to(target) - engagement + 0.01)
        if amount > distance or model.pose.position.z != target.pose.position.z:
            return None
        end_by_id[model.model_id] = _advance_towards(model.pose, target.pose, amount)
    return _coherent_witness(survivors, coherency, end_by_id)


def _advance_towards(start: Pose, target: Pose, distance: float) -> Pose:
    separation = start.distance_2d_to(target)
    if separation == 0 or distance == 0:
        return start
    ratio = distance / separation
    return Pose.at(
        start.position.x + (target.position.x - start.position.x) * ratio,
        start.position.y + (target.position.y - start.position.y) * ratio,
        start.position.z,
        start.facing.degrees,
    )


def _coherent_witness(
    survivors: tuple[Model, ...],
    coherency: UnitCoherencyContext,
    end_by_id: dict[str, Pose],
) -> PathWitness | None:
    endpoints = tuple(
        replace(model, pose=end_by_id.get(model.model_id, model.pose)) for model in survivors
    )
    if endpoints == survivors or not coherency.validate_models(endpoints).is_coherent:
        return None
    return PathWitness.for_paths(
        tuple(
            (start.model_id, (start.pose, end.pose))
            for start, end in zip(survivors, endpoints, strict=True)
        )
    )


def _casualty_source(decision_type: str, payload: dict[str, JsonValue]) -> tuple[str, str] | None:
    if decision_type == SELECT_DAMAGE_ALLOCATION_MODEL_DECISION_TYPE:
        allocation = payload.get("allocation_context")
        if not isinstance(allocation, dict):
            raise PolicyError("Damage allocation request lacks the target formation.")
        return _model_id(allocation.get("target_unit_instance_id")), "selected_model_id"
    if decision_type == SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE:
        return _model_id(payload.get("target_unit_instance_id")), "selected_model_id"
    if decision_type == SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE:
        # This native route also carries unrelated faction rules.
        if (
            payload.get("source_rule_id")
            != world_eaters_faction_pack_2026_09.THE_BETRAYER_SOURCE_ID
        ):
            return None
        return _model_id(payload.get("rules_unit_instance_id")), "selected_model_instance_id"
    raise PolicyError("Unsupported casualty risk decision type.")


def _fixed_pose_cleanup_risk(coherency: UnitCoherencyContext, survivors: tuple[Model, ...]) -> int:
    result = coherency.validate_models(survivors)
    if result.is_coherent:
        return 0

    # Canonical single-group violations identify every model outside a largest
    # connected component. Deleting models cannot create a missing edge.
    disconnected = sum(
        violation.violation_code == "unit_coherency_not_single_group"
        for violation in result.violations
    )
    if disconnected >= 2:
        return disconnected
    if any(
        coherency.validate_models(_without_model(survivors, model.model_id)).is_coherent
        for model in survivors
    ):
        return 1
    return 2


def _without_model(models: tuple[Model, ...], model_id: str) -> tuple[Model, ...]:
    return tuple(model for model in models if model.model_id != model_id)


def _model_id(value: JsonValue) -> str:
    if not isinstance(value, str) or not value:
        raise PolicyError("Casualty request identity is missing.")
    return value


def _visible_formation(
    formation: dict[str, BattlefieldModelEntityPayload],
    displays: dict[str, ModelDisplayPayload],
) -> tuple[Model, ...] | None:
    models: list[Model] = []
    for model_id, entity in formation.items():
        display = displays.get(model_id)
        pose = entity["pose"]
        if (
            pose is None
            or display is None
            or display["redaction"]["hidden"]
            or not isinstance(display["geometry"], dict)
        ):
            return None
        geometry = ModelGeometry.from_payload(cast(ModelGeometryPayload, display["geometry"]))
        position = pose["position"]
        models.append(
            Model(
                model_id=model_id,
                pose=Pose.at(
                    position["x_inches"],
                    position["y_inches"],
                    position["z_inches"],
                    pose["facing_degrees"],
                ),
                base=geometry.base_shape(),
                volume=ModelVolume(height=geometry.root_height_inches),
                body_parts=geometry.body_parts,
                measures_every_part="FRAME" in display["keywords"],
            )
        )
    return tuple(models)
