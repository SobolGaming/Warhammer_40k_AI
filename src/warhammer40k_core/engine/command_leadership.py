"""Shared round-start and targeted Core Stratagem policies for admitted grants.

The source owner supplies complete, reviewed descriptors. No ability is inferred
from a display name, a faction or a datasheet. There are no live pins here.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battle_round_hooks import (
    BattleRoundStartHookBinding,
    BattleRoundStartRequestContext,
)
from warhammer40k_core.engine.command_points import CommandPointGainStatus, CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.stratagem_catalog import (
    eleventh_edition_core_stratagem_catalog_records,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import (
    StratagemCostModifierBinding,
    StratagemCostModifierContext,
)
from warhammer40k_core.engine.stratagems import StratagemAvailabilityKind
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_factory import UnitInstance


def _match(
    unit: UnitInstance, approved: tuple[DatasheetAbilityDescriptor, ...]
) -> DatasheetAbilityDescriptor | None:
    matches: list[DatasheetAbilityDescriptor] = []
    for current in unit.datasheet_abilities:
        for expected in approved:
            if (current.ability_id, current.source_id) != (expected.ability_id, expected.source_id):
                continue
            if current != expected:
                raise GameLifecycleError("Command ability descriptor drift.")
            matches.append(expected)
    if len(matches) > 1:
        raise GameLifecycleError("Ambiguous command ability grant.")
    return matches[0] if matches else None


@dataclass(frozen=True, slots=True)
class CommandLeadership:
    strategic_commander: tuple[DatasheetAbilityDescriptor, ...]
    tactical_leader: tuple[DatasheetAbilityDescriptor, ...]
    tactical_source_rule_id: str

    def __post_init__(self) -> None:
        grants = (*self.strategic_commander, *self.tactical_leader)
        if not self.tactical_source_rule_id or len(
            {(item.ability_id, item.source_id) for item in grants}
        ) != len(grants):
            raise GameLifecycleError("Command leadership grants require unique source identity.")

    def round_bindings(
        self, armies: tuple[ArmyDefinition, ...]
    ) -> tuple[BattleRoundStartHookBinding, ...]:
        result: list[BattleRoundStartHookBinding] = []
        for army in armies:
            owners = [
                _Commander(army.player_id, model.model_instance_id, grant)
                for unit in army.units
                if (grant := _match(unit, self.strategic_commander)) is not None
                for model in unit.own_models
                if "WARLORD" in model.keyword_assignment.keywords
            ]
            if len(owners) > 1:
                raise GameLifecycleError("Strategic Commander requires a unique Warlord.")
            if owners:
                owner = owners[0]
                result.append(
                    BattleRoundStartHookBinding(
                        hook_id=owner.hook_id,
                        source_id=owner.grant.source_id,
                        request_handler=owner.resolve,
                        candidate_handler=owner.candidates,
                        history_validator=owner.validate_history,
                    )
                )
        return tuple(result)

    def cost_bindings(
        self, armies: tuple[ArmyDefinition, ...]
    ) -> tuple[StratagemCostModifierBinding, ...]:
        # A single ID per army survives losses, attachment changes and round transitions.
        return tuple(
            StratagemCostModifierBinding(
                modifier_id=f"{self.tactical_source_rule_id}:{army.player_id}",
                source_id=self.tactical_source_rule_id,
                handler=partial(self._discount, army.player_id),
            )
            for army in armies
            if any(_match(unit, self.tactical_leader) is not None for unit in army.units)
        )

    def _discount(
        self, player_id: str, context: StratagemCostModifierContext
    ) -> ModifierTerm | None:
        target = context.target_binding
        eligibility = context.eligibility_context
        state = context.state
        if (
            eligibility.player_id != player_id
            or eligibility.game_id != state.game_id
            or eligibility.battle_round != state.battle_round
            or target is None
            or target.target_player_id != player_id
            or target.target_unit_instance_id is None
        ):
            return None
        if not any(
            row.availability_kind is StratagemAvailabilityKind.CORE
            and not row.disabled
            and row.definition == context.definition
            for row in eleventh_edition_core_stratagem_catalog_records()
        ):
            return None
        if any(
            record.player_id == player_id
            and record.battle_round == state.battle_round
            and f"{self.tactical_source_rule_id}:{player_id}" in record.command_point_modifier_ids
            for record in state.stratagem_use_records
        ):
            return None
        target_view = rules_unit_view_by_id(
            state=state, unit_instance_id=target.target_unit_instance_id
        )
        if target_view.owner_player_id != player_id:
            return None
        for component in target_view.rules_present_components:
            unit = component.unit
            if _match(unit, self.tactical_leader) is None:
                continue
            active = active_ability_model_ids_for_unit(state=state, unit=unit)
            if any(
                model.is_alive and model.model_instance_id in active for model in unit.own_models
            ):
                return ModifierTerm(ModifierOperation.SUBTRACT, 1)
        return None


@dataclass(frozen=True, slots=True)
class _Commander:
    player_id: str
    model_id: str
    grant: DatasheetAbilityDescriptor

    @property
    def hook_id(self) -> str:
        return f"{self.grant.source_id}:{self.player_id}:{self.model_id}"

    def _available(self, context: BattleRoundStartRequestContext) -> bool:
        state = context.state
        army = state.army_definition_for_player(self.player_id)
        if army is None:
            raise GameLifecycleError("Strategic Commander lacks its source army.")
        if any(
            record.event_type in {"command_points_gained", "command_points_gain_capped"}
            and isinstance(record.payload, dict)
            and record.payload.get("source_id") == self.grant.source_id
            and record.payload.get("player_id") == self.player_id
            and record.payload.get("battle_round") == state.battle_round
            for record in context.decisions.event_log.records
        ):
            return False
        return any(
            model.model_instance_id == self.model_id
            and model.is_alive
            and "WARLORD" in model.keyword_assignment.keywords
            for unit in army.units
            if _match(unit, (self.grant,)) is not None
            for model in unit.own_models
        )

    def candidates(
        self, context: BattleRoundStartRequestContext
    ) -> tuple[TimingRuleCandidate, ...]:
        if not self._available(context):
            return ()
        return (
            TimingRuleCandidate(
                participant=SequencingParticipant(
                    participant_id=f"{self.hook_id}:round:{context.state.battle_round}",
                    player_id=self.player_id,
                    source_rule_id=self.grant.source_id,
                    requirement=SequencingRequirement.MANDATORY,
                    payload={
                        "source_model_id": self.model_id,
                        "battle_round": context.state.battle_round,
                    },
                ),
                activate=partial(self.resolve, context),
            ),
        )

    def resolve(self, context: BattleRoundStartRequestContext) -> None:
        if not self._available(context):
            raise GameLifecycleError("Strategic Commander source or occurrence drift.")
        gain = context.state.gain_command_points(
            player_id=self.player_id,
            amount=1,
            source_id=self.grant.source_id,
            source_kind=CommandPointSourceKind.OTHER,
        )
        context.decisions.event_log.append(
            "command_points_gained"
            if gain.status is CommandPointGainStatus.APPLIED
            else "command_points_gain_capped",
            validate_json_value(gain.to_payload()),
        )

    def validate_history(self, state: GameState, decisions: DecisionController) -> None:
        transactions = [
            tx.to_payload()
            for tx in state.command_point_ledger_for_player(self.player_id).transactions
            if tx.source_id == self.grant.source_id
        ]
        observed: list[object] = []
        seen: set[int] = set()
        for event in decisions.event_log.records:
            payload = event.payload
            if event.event_type not in {
                "command_points_gained",
                "command_points_gain_capped",
            } or not isinstance(payload, dict):
                continue
            if (
                payload.get("source_id") != self.grant.source_id
                or payload.get("player_id") != self.player_id
            ):
                continue
            number = payload.get("battle_round")
            applied = event.event_type == "command_points_gained"
            if (
                type(number) is not int
                or number in seen
                or number < 1
                or number > state.battle_round
                or payload.get("requested_amount") != 1
                or payload.get("applied_amount") != int(applied)
                or payload.get("source_kind") != CommandPointSourceKind.OTHER.value
                or payload.get("status") != ("applied" if applied else "capped")
                or (payload.get("transaction") is not None) != applied
            ):
                raise GameLifecycleError("Strategic Commander gain history drift.")
            seen.add(number)
            if applied:
                observed.append(payload["transaction"])
        if observed != transactions:
            raise GameLifecycleError("Strategic Commander ledger drift.")
