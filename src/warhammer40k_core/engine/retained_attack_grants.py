"""Source-neutral retained-attack grants from catalog and persisting RuleIR."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.damage_allocation import DestructionReactionSource
from warhammer40k_core.engine.destruction_reaction_kind import DestructionReactionKind
from warhammer40k_core.engine.effects import GENERIC_RULE_EFFECT_KIND
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleEffectKind,
    RuleEffectSpec,
    RuleEffectSpecPayload,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
        CatalogDatasheetClauseSource,
    )
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState

RETAINED_ATTACK_ABILITY = "retained_destruction_attack"
RETAINED_ATTACK_TEMPLATE_ID = "retained-attack:model-destruction-grant"
RETAINED_ATTACK_CONSUMER_ID = "catalog-ir:retained-destruction-attack-source"
_identifier = IdentifierValidator(GameLifecycleError)


@dataclass(frozen=True, slots=True)
class RetainedAttackGrant:
    reaction_kind: DestructionReactionKind
    trigger_roll_threshold: int | None
    requires_not_shot_or_fought_this_phase: bool
    shooting_hazardous_tests_automatically_pass: bool
    requires_destroyed_by_melee_attack: bool
    unit_wide: bool = False

    def source_payload(self) -> dict[str, JsonValue]:
        payload: dict[str, JsonValue] = {
            "requires_not_shot_or_fought_this_phase": self.requires_not_shot_or_fought_this_phase,
            "shooting_hazardous_tests_automatically_pass": (
                self.shooting_hazardous_tests_automatically_pass
            ),
        }
        if self.trigger_roll_threshold is not None:
            payload["trigger_roll_threshold"] = self.trigger_roll_threshold
        if self.requires_destroyed_by_melee_attack:
            payload["requires_destroyed_by_melee_attack"] = True
        return payload


def retained_attack_grant_for_effect(effect: RuleEffectSpec) -> RetainedAttackGrant | None:
    parameters = parameter_payload(effect.parameters)
    if (
        effect.kind is not RuleEffectKind.GRANT_ABILITY
        or parameters.get("ability") != RETAINED_ATTACK_ABILITY
    ):
        return None
    if parameters.keys() - {"requires_destroyed_by_melee_attack", "trigger_roll_threshold"} != {
        "ability",
        "actions",
        "optional",
        "requires_not_shot_or_fought_this_phase",
        "shooting_hazardous_tests_automatically_pass",
    }:
        raise GameLifecycleError("Retained attack RuleIR grant parameters drift.")
    kinds: dict[tuple[str, ...], DestructionReactionKind] = {
        ("shoot",): DestructionReactionKind.SHOOT_ON_DEATH,
        ("fight",): DestructionReactionKind.FIGHT_ON_DEATH,
        ("shoot", "fight"): DestructionReactionKind.SHOOT_OR_FIGHT_ON_DEATH,
    }
    actions = parameters["actions"]
    if not isinstance(actions, tuple) or actions not in kinds:
        raise GameLifecycleError("Retained attack grant action combination is unsupported.")
    threshold = parameters.get("trigger_roll_threshold")
    previous = parameters["requires_not_shot_or_fought_this_phase"]
    hazardous = parameters["shooting_hazardous_tests_automatically_pass"]
    melee_only = parameters.get("requires_destroyed_by_melee_attack", False)
    if (
        parameters["optional"] is not True
        or (
            "trigger_roll_threshold" in parameters
            and (type(threshold) is not int or not 2 <= threshold <= 6)
        )
        or type(previous) is not bool
        or type(hazardous) is not bool
        or type(melee_only) is not bool
        or (hazardous and "shoot" not in actions)
    ):
        raise GameLifecycleError("Retained attack grant permissions are invalid.")
    return RetainedAttackGrant(
        kinds[actions],
        threshold if type(threshold) is int else None,
        previous,
        hazardous,
        melee_only,
    )


def retained_attack_descriptor_for_clause(clause: RuleClause) -> RetainedAttackGrant | None:
    if clause.template_id != RETAINED_ATTACK_TEMPLATE_ID:
        return None
    unit_wide = clause.target is not None and clause.target.kind is RuleTargetKind.THIS_UNIT
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.MODEL_DESTROYED
        or parameter_payload(clause.trigger.parameters)
        != {
            "destroyed_target": "model_in_this_unit" if unit_wide else "this_model",
            "timing_window": "after_attacking_unit_finished_attacks",
        }
        or clause.target is None
        or clause.target.kind not in {RuleTargetKind.THIS_MODEL, RuleTargetKind.THIS_UNIT}
        or clause.target.parameters
        or clause.conditions
        or clause.duration is not None
        or len(clause.effects) != 1
    ):
        raise GameLifecycleError("Retained attack catalog clause shape is unsupported.")
    descriptor = retained_attack_grant_for_effect(clause.effects[0])
    if unit_wide:
        if descriptor is None or descriptor != RetainedAttackGrant(
            reaction_kind=DestructionReactionKind.FIGHT_ON_DEATH,
            trigger_roll_threshold=None,
            requires_not_shot_or_fought_this_phase=True,
            shooting_hazardous_tests_automatically_pass=False,
            requires_destroyed_by_melee_attack=False,
        ):
            raise GameLifecycleError("Unit retention must grant an unrolled unfought Fight.")
        return replace(descriptor, unit_wide=True)
    if descriptor is None or descriptor.trigger_roll_threshold is None:
        raise GameLifecycleError(
            "Retained attack catalog clause must grant a rolled retained attack."
        )
    return descriptor


def static_retained_attack_source(
    *,
    source: CatalogDatasheetClauseSource,
    descriptor: RetainedAttackGrant,
    model_instance_id: str,
) -> DestructionReactionSource:
    identity = f"{source.rule_ir.source_id}:{source.clause.clause_id}"
    owner: dict[str, JsonValue] = {}
    if descriptor.unit_wide:
        bearers = source.unit.own_model_ids()
        if len(bearers) != 1:
            raise GameLifecycleError("Unit retention requires one physical source model.")
        owner["bearer_model_instance_id"] = bearers[0]
        identity += f":{bearers[0]}"
    return DestructionReactionSource(
        source_id=f"{identity}:{model_instance_id}:retained-attack",
        source_rule_id=source.rule_ir.source_id,
        reaction_kind=descriptor.reaction_kind,
        payload={
            **descriptor.source_payload(),
            **owner,
            "catalog_record_id": source.record.record_id,
            "clause_id": source.clause.clause_id,
            "consumer_id": RETAINED_ATTACK_CONSUMER_ID,
            "rule_ir_hash": source.rule_ir.ir_hash(),
            "unit_instance_id": source.unit.unit_instance_id,
            "model_instance_id": model_instance_id,
        },
    )


def catalog_retained_sources(
    *,
    state: GameState,
    grants: tuple[tuple[CatalogDatasheetClauseSource, RetainedAttackGrant, tuple[str, ...]], ...],
    restoring: bool,
) -> tuple[tuple[str, DestructionReactionSource], ...]:
    """Authenticate independently of the saved source inventory before registering."""
    from warhammer40k_core.engine.abilities import AbilitySourceKind
    from warhammer40k_core.engine.event_log import canonical_json
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    pairs: list[tuple[str, DestructionReactionSource]] = []
    expected: list[tuple[str, str]] = []
    unit_rules: set[str] = set()
    clauses: set[tuple[str, str]] = set()
    for source, grant, physical_ids in grants:
        clauses.add((source.record.record_id, source.clause.clause_id))
        if grant.unit_wide:
            if source.record.source_kind is not AbilitySourceKind.DATASHEET:
                raise GameLifecycleError("Unit retention requires a datasheet source.")
            group = rules_unit_view_by_id(
                state=state, unit_instance_id=source.unit.unit_instance_id
            )
            if group.is_attached_rules_unit:
                from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
                    retained_attack_attachments,
                )

                guards = [c.unit for c in group.components if c.role == "bodyguard"]
                leaders = [c.unit for c in group.components if c.role == "leader"]
                if (
                    group.attached_unit is None
                    or len(group.components) != 2
                    or len(guards) != 1
                    or leaders != [source.unit]
                    or group.owner_player_id != source.player_id
                    or not retained_attack_attachments.reviewed_attachment_grant(
                        leader=(source.unit.datasheet_id, source.unit.datasheet_source_ids),
                        bodyguard=(guards[0].datasheet_id, guards[0].datasheet_source_ids),
                        rule=source.rule_ir,
                    )
                ):
                    raise GameLifecycleError("Unreviewed attached retained attack source.")
            recipients = tuple(model.model_instance_id for model in group.own_models)
            unit_rules.add(source.rule_ir.source_id)
        else:
            recipients = physical_ids
        for victim in recipients:
            reaction = static_retained_attack_source(
                source=source, descriptor=grant, model_instance_id=victim
            )
            pairs.append((victim, reaction))
            if restoring:
                expected.append((victim, canonical_json(reaction.to_payload())))
    if restoring:
        registered = [
            (mid, canonical_json(row.to_payload()))
            for mid, inventory in state.destruction_reaction_sources_by_model_id.items()
            for row in inventory
            if row.source_rule_id in unit_rules
            or (
                isinstance(row.payload, dict)
                and (
                    row.payload.get("consumer_id") == RETAINED_ATTACK_CONSUMER_ID
                    or (
                        isinstance(rid := row.payload.get("catalog_record_id"), str)
                        and isinstance(cid := row.payload.get("clause_id"), str)
                        and (rid, cid) in clauses
                    )
                )
            )
        ]
        if sorted(registered) != sorted(expected):
            raise GameLifecycleError("Unit retention registry drift.")
    return tuple(pairs)


def unit_retention_grants(
    items: tuple[DestructionReactionSource, ...],
) -> tuple[DestructionReactionSource, ...]:
    return tuple(
        s
        for s in items
        if isinstance(s.payload, dict)
        and s.payload.get("consumer_id") == RETAINED_ATTACK_CONSUMER_ID
        and "bearer_model_instance_id" in s.payload
    )


def inactive_unit_retention_sources(
    *,
    state: GameState,
    sources: tuple[DestructionReactionSource, ...],
    target_unit_instance_id: str,
    victim_id: str,
    logical_death_event_id: str,
    attack: dict[str, JsonValue] | None,
    opening_index: int,
    battle_round: int,
    turn_player_id: str | None,
    phase: str | None,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
) -> frozenset[str]:
    """Reconstruct the bearer at logical death, before removal or further attacks."""

    grants = unit_retention_grants(sources)
    registered = unit_retention_grants(
        state.destruction_reaction_sources_by_model_id.get(victim_id, ())
    )
    if grants != registered:
        raise GameLifecycleError("Retained unit grant inventory drift.")
    if not grants:
        return frozenset()
    from warhammer40k_core.engine.fight_model_authority_history import (
        battle_rules_unit_model_ids_before_event,
        build_model_authority_timeline,
    )

    indexes = [i for i, e in enumerate(event_records) if e.event_id == logical_death_event_id]
    if len(indexes) != 1 or not indexes[0] < opening_index <= len(event_records):
        raise GameLifecycleError("Retained unit grant requires one logical death.")
    index = indexes[0]
    members = battle_rules_unit_model_ids_before_event(
        state=state,
        event_records=event_records,
        unit_instance_id=target_unit_instance_id,
        event_index=index,
    )
    timeline = build_model_authority_timeline(
        state=state, event_records=event_records, decision_records=decision_records
    )
    inactive: set[str] = set()
    for source in grants:
        data = cast(dict[str, JsonValue], source.payload)
        bearer = _identifier("bearer_model_instance_id", data.get("bearer_model_instance_id"))
        if (
            victim_id not in members
            or data.get("model_instance_id") != victim_id
            or not timeline.has_placed_living_model_before_event(
                model_instance_id=victim_id, event_index=index
            )
        ):
            raise GameLifecycleError("Retained unit recipient identity drift.")
        if bearer not in members:
            inactive.add(source.source_id)
            continue
        if timeline.has_placed_living_model_before_event(
            model_instance_id=bearer, event_index=index
        ):
            continue
        from warhammer40k_core.engine.attack_ability_source_retention import (
            retained_for_same_attack,
        )

        if attack is None or not retained_for_same_attack(
            state=state,
            timeline=timeline,
            records=event_records,
            opening_index=opening_index,
            victim_index=index,
            victim_id=victim_id,
            bearer_id=bearer,
            bearer_unit_id=_identifier("unit_instance_id", data.get("unit_instance_id")),
            group_id=target_unit_instance_id,
            attack=attack,
            battle_round=battle_round,
            turn_player_id=turn_player_id,
            phase=phase,
        ):
            inactive.add(source.source_id)
    return frozenset(inactive)


def persisted_retained_attack_sources(
    *,
    state: GameState,
    model_instance_id: str,
) -> tuple[DestructionReactionSource, ...]:
    from warhammer40k_core.engine.rules_unit_effects import (
        rules_unit_effect_applications_from_inventory,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    owners = [
        unit
        for army in state.army_definitions
        for unit in army.units
        if model_instance_id in unit.own_model_ids()
    ]
    if len(owners) != 1:
        raise GameLifecycleError("Retained attack source query requires one physical model owner.")
    view = rules_unit_view_by_id(state=state, unit_instance_id=owners[0].unit_instance_id)
    result: list[DestructionReactionSource] = []
    applications = rules_unit_effect_applications_from_inventory(
        armies=tuple(state.army_definitions),
        effects=tuple(state.persisting_effects),
        rules_unit=view,
    )
    for application in applications:
        effect = application.effect
        payload = effect.effect_payload
        if not isinstance(payload, dict) or payload.get("effect_kind") != GENERIC_RULE_EFFECT_KIND:
            continue
        raw_effect = payload.get("effect")
        if not isinstance(raw_effect, dict):
            raise GameLifecycleError("Generic RuleIR persisted effect lacks its effect descriptor.")
        grant = retained_attack_grant_for_effect(
            RuleEffectSpec.from_payload(cast(RuleEffectSpecPayload, raw_effect))
        )
        if grant is None:
            continue
        if effect.owner_player_id != view.owner_player_id:
            raise GameLifecycleError(
                "Retained attack effect owner differs from its friendly target."
            )
        result.append(
            DestructionReactionSource(
                source_id=f"{effect.effect_id}:{model_instance_id}:retained-attack",
                source_rule_id=effect.source_rule_id,
                reaction_kind=grant.reaction_kind,
                payload={
                    **grant.source_payload(),
                    "rule_ir_hash": _identifier("rule_ir_hash", payload.get("rule_ir_hash")),
                    "clause_id": _identifier("clause_id", payload.get("clause_id")),
                    "requires_active_persisting_effect": {"effect_id": effect.effect_id},
                    "model_instance_id": model_instance_id,
                },
            )
        )
    return tuple(sorted(result, key=lambda source: source.source_id))


def destruction_reaction_sources_for_model(
    *, state: GameState, model_instance_id: str
) -> tuple[DestructionReactionSource, ...]:
    model_id = _identifier("model_instance_id", model_instance_id)
    sources = (
        *state.destruction_reaction_sources_by_model_id.get(model_id, ()),
        *persisted_retained_attack_sources(state=state, model_instance_id=model_id),
    )
    if len({source.source_id for source in sources}) != len(sources):
        raise GameLifecycleError("Retained attack source identity is duplicated.")
    return sources
