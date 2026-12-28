"""A mandatory enemy selection at Command start granting optional model Hit rerolls."""

from dataclasses import dataclass

from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.command_phase_start_candidates import command_army_rule_candidate
from warhammer40k_core.engine.command_phase_start_hooks import (
    SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
    CommandPhaseStartEffectContext,
    CommandPhaseStartHookBinding,
    CommandPhaseStartRequestContext,
    CommandPhaseStartResultContext,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import (
    rules_unit_display_name,
    rules_unit_view_by_id,
    rules_unit_views_for_state,
)
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate


@dataclass(frozen=True, slots=True)
class CommandTargetHits:
    faction_id: str
    detachment_id: str
    source_id: str
    required_faction_keyword: str
    excluded_keyword: str

    @property
    def hook(self) -> str:
        return f"{self.source_id}:command-target-hit"

    def contribution(self) -> RuntimeContentContribution:
        return RuntimeContentContribution(
            contribution_id=self.hook,
            command_phase_start_hook_bindings=(
                CommandPhaseStartHookBinding(
                    hook_id=self.hook,
                    source_id=self.source_id,
                    request_handler=self.request,
                    result_handler=self.apply,
                    candidate_handler=self.candidates,
                ),
            ),
            attack_reroll_permission_bindings=(
                AttackRerollPermissionBinding(
                    modifier_id=self.hook, source_id=self.source_id, handler=self.permission
                ),
            ),
        )

    def candidates(self, c: CommandPhaseStartEffectContext) -> tuple[TimingRuleCandidate, ...]:
        return command_army_rule_candidate(
            c,
            request_handler=self.request,
            source_rule_id=self.source_id,
            hook_id=self.hook,
            requirement=SequencingRequirement.MANDATORY,
        )

    def request(self, c: CommandPhaseStartRequestContext) -> DecisionRequest | None:
        state = c.state
        player = c.active_player_id
        army = state.army_definition_for_player(player)
        if (
            army is None
            or army.detachment_selection.faction_id != self.faction_id
            or self.detachment_id not in army.detachment_selection.detachment_ids
        ):
            return None
        if any(
            e.source_rule_id == self.source_id and e.owner_player_id == player
            for e in state.persisting_effects
        ):
            return None
        targets = sorted(
            (
                u
                for u in rules_unit_views_for_state(state=state)
                if u.owner_player_id != player and u.alive_models()
            ),
            key=lambda u: u.unit_instance_id,
        )
        if not targets:
            return None
        common = {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "phase": BattlePhaseKind.COMMAND.value,
            "active_player_id": player,
            "player_id": player,
            "faction_id": self.faction_id,
            "source_rule_id": self.source_id,
            "hook_id": self.hook,
            "selection_kind": "command_target_hit",
            "effect_kind": "command_target_hit",
            "eligible_target_unit_instance_ids": [u.unit_instance_id for u in targets],
            "expires_at_battle_round": state.battle_round + 1,
        }
        return DecisionRequest(
            request_id=c.issue_request_id(),
            decision_type=SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
            actor_id=player,
            payload=validate_json_value(common),
            options=tuple(
                DecisionOption(
                    option_id="target:" + u.unit_instance_id,
                    label=rules_unit_display_name(u),
                    payload=validate_json_value(
                        {
                            **common,
                            "target_owner_player_id": u.owner_player_id,
                            "target_unit_instance_id": u.unit_instance_id,
                        }
                    ),
                )
                for u in targets
            ),
        )

    def apply(self, c: CommandPhaseStartResultContext) -> bool:
        req = c.request
        if not isinstance(req.payload, dict) or req.payload.get("hook_id") != self.hook:
            return False
        player = c.active_player_id
        if c.result.actor_id != player or req != self.request(
            CommandPhaseStartRequestContext(c.state, c.decisions, player, req.request_id)
        ):
            raise GameLifecycleError("Command target no longer matches the eligible units.")
        chosen = next((o for o in req.options if o.option_id == c.result.selected_option_id), None)
        if (
            chosen is None
            or not isinstance(chosen.payload, dict)
            or not isinstance(target := chosen.payload["target_unit_instance_id"], str)
        ):
            raise GameLifecycleError("Command target requires a current enemy selection.")
        turn = c.state.battle_round
        effect = PersistingEffect(
            effect_id=f"{self.hook}:{player}:{turn}",
            source_rule_id=self.source_id,
            owner_player_id=player,
            target_unit_instance_ids=(target,),
            started_battle_round=turn,
            started_phase=BattlePhaseKind.COMMAND,
            expiration=EffectExpiration.start_phase(
                battle_round=turn + 1, player_id=player, phase=BattlePhaseKind.COMMAND
            ),
            effect_payload={
                "effect_kind": "command_target_hit",
                "request_id": req.request_id,
                "result_id": c.result.result_id,
            },
        )
        c.state.record_persisting_effect(effect)
        c.decisions.event_log.append(
            "command_target_hit_selected", validate_json_value(effect.to_payload())
        )
        return True

    def permission(
        self, c: AttackRerollPermissionContext
    ) -> SourceBackedRerollPermissionContext | None:
        if (
            c.roll_type != "attack_sequence.hit"
            or c.timing_window != c.roll_type
            or c.attacker_model_instance_id is None
        ):
            return None
        army = c.state.army_definition_for_player(c.player_id)
        if (
            army is None
            or army.detachment_selection.faction_id != self.faction_id
            or self.detachment_id not in army.detachment_selection.detachment_ids
        ):
            return None
        if not any(
            e.source_rule_id == self.source_id
            and e.owner_player_id == c.player_id
            and c.target_unit_instance_id in e.target_unit_instance_ids
            for e in c.state.persisting_effects
        ):
            return None
        attacker = rules_unit_view_by_id(
            state=c.state, unit_instance_id=c.attacking_unit_instance_id
        )
        if attacker.owner_player_id != c.player_id:
            return None
        model = attacker.model_by_id(c.attacker_model_instance_id)
        if (
            not model.is_alive
            or self.required_faction_keyword not in model.faction_keywords
            or self.excluded_keyword in model.keywords
        ):
            return None
        return SourceBackedRerollPermissionContext(
            permission=RerollPermission(
                source_id=self.source_id,
                timing_window=c.timing_window,
                owning_player_id=c.player_id,
                eligible_roll_type=c.roll_type,
                component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
                mandatory=False,
            ),
            source_payload={"target_unit_instance_id": c.target_unit_instance_id},
        )
