"""Consume attack rerolls gated by source, weapon and target."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.engine.abilities import AbilitySourceKind
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
    CatalogDatasheetClauseSource,
    current_effect_target_model_ids,
    source_applies_to_rules_unit,
)
from warhammer40k_core.engine.catalog_nested_attack_reroll_runtime import (
    target_is_closest_eligible,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.generic_rule_attack_conditions import (
    closest_attack_target_distance_inches,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.rules_units import rules_unit_is_battle_shocked, rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionHookRegistry
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleTargetKind,
    parameter_payload,
)
from warhammer40k_core.rules.rule_template_ids import REROLL_PERMISSION_TEMPLATE_ID


@dataclass(frozen=True, slots=True)
class ScopedAttackReroll:
    roll_type: str
    unmodified_value: int | None = None
    closest_range_inches: float | None = None
    mandatory: bool = False
    all_attacks: bool = False
    weapon_profile_id: str | None = None
    target_keywords: tuple[str, ...] = ()
    exclude_keywords: bool = False
    requires_spotted_target: bool = False
    requires_closest_eligible: bool = False
    requires_unshocked_melee_model: bool = False
    unit_hit_source: AbilitySourceKind | None = None


def scoped_attack_reroll(clause: RuleClause) -> ScopedAttackReroll | None:
    if (
        not clause.is_supported
        or clause.template_id != REROLL_PERMISSION_TEMPLATE_ID
        or clause.trigger is not None
        or clause.duration is not None
        or clause.target is None
        or clause.target.parameters
        or len(clause.effects) != 1
        or len(clause.conditions) != 1
    ):
        return None
    condition = clause.conditions[0]
    effect = clause.effects[0]
    if (
        condition.kind is not RuleConditionKind.TARGET_CONSTRAINT
        or effect.kind is not RuleEffectKind.REROLL_PERMISSION
    ):
        return None
    gate = parameter_payload(condition.parameters)
    params = parameter_payload(effect.parameters)
    if (
        clause.target.kind is RuleTargetKind.THIS_MODEL
        and gate == {"relationship": "this_model_unit_not_battle_shocked"}
        and params == {"attack_kind": "melee", "mandatory": False, "roll_type": "hit"}
        and params["mandatory"] is False
    ):
        return ScopedAttackReroll(roll_type="hit", requires_unshocked_melee_model=True)
    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and gate == {"relationship": "this_model_leading_unit"}
        and params.get("mandatory") is False
        and params.get("attack_kind") == "any"
        and set(params) == {"attack_kind", "mandatory", "roll_type"}
        and isinstance(full_roll := params.get("roll_type"), str)
        and full_roll in ("hit", "wound")
    ):
        return ScopedAttackReroll(roll_type=full_roll, all_attacks=True)
    explicit = "mandatory" in params
    mandatory = params.pop("mandatory", False)
    roll = params.get("roll_type")
    value = params.get("reroll_unmodified_value")
    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and gate == {"relationship": "attacking_unit_spotted_target"}
        and explicit
        and mandatory is False
        and params == {"attack_kind": "any", "roll_type": "hit"}
    ):
        return ScopedAttackReroll(
            roll_type="hit",
            unit_hit_source=AbilitySourceKind.DATASHEET,
            all_attacks=True,
            requires_spotted_target=True,
        )
    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and gate == {"relationship": "this_model_leading_unit"}
        and type(roll) is str
        and roll in {"hit", "wound"}
        and type(value) is int
        and 1 <= value <= 6
        and type(mandatory) is bool
        and params == {"attack_kind": "melee", "roll_type": roll, "reroll_unmodified_value": value}
    ):
        return ScopedAttackReroll(roll_type=roll, unmodified_value=value, mandatory=mandatory)

    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and (gate, params.get("attack_kind"))
        in (
            ({"relationship": "wargear_bearer_unit"}, "any"),
            ({"relationship": "wargear_bearer_unit"}, "ranged"),
            ({"relationship": "attacking_unit"}, "ranged"),
            ({"relationship": "attacking_unit_closest_eligible"}, "ranged"),
        )
        and mandatory is True
        and type(value) is int
        and value == 1
        and roll == "hit"
        and set(params) == {"attack_kind", "roll_type", "reroll_unmodified_value"}
    ):
        return ScopedAttackReroll(
            roll_type="hit",
            unmodified_value=value,
            mandatory=True,
            all_attacks=params["attack_kind"] == "any",
            requires_closest_eligible=gate["relationship"] == "attacking_unit_closest_eligible",
            unit_hit_source=AbilitySourceKind.WARGEAR
            if gate["relationship"] == "wargear_bearer_unit"
            else AbilitySourceKind.DATASHEET,
        )

    profile_id = gate.get("weapon_profile_id")
    keywords = gate.get("required_keywords")
    mode = gate.get("keyword_match")
    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and isinstance(profile_id, str)
        and profile_id.strip()
        and isinstance(keywords, tuple)
        and keywords
        and mode in ("any", "none")
        and set(gate) == {"weapon_profile_id", "required_keywords", "keyword_match"}
        and mandatory is True
        and type(value) is int
        and value == 1
        and params == {"attack_kind": "ranged", "roll_type": "wound", "reroll_unmodified_value": 1}
    ):
        return ScopedAttackReroll(
            roll_type="wound",
            unmodified_value=value,
            mandatory=True,
            weapon_profile_id=profile_id,
            target_keywords=keywords,
            exclude_keywords=mode == "none",
        )

    if (
        clause.target.kind is RuleTargetKind.THIS_MODEL
        and explicit
        and mandatory is False
        and roll == "hit"
        and set(params) == {"attack_kind", "roll_type"}
        and isinstance(keywords, tuple)
        and gate
        == {"gate_subject": "attack_target", "keyword_match": "any", "required_keywords": keywords}
        and (params["attack_kind"], keywords)
        in (
            ("any", ("CHARACTER",)),
            ("any", ("FLY",)),
            ("ranged", ("FLY",)),
            ("ranged", ("TITANIC", "TOWERING")),
        )
    ):
        return ScopedAttackReroll(
            roll_type="hit", target_keywords=keywords, all_attacks=params["attack_kind"] == "any"
        )
    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and explicit
        and gate
        == {
            "gate_subject": "attack_target",
            "keyword_match": "any",
            "required_keywords": ("MONSTER", "VEHICLE"),
        }
    ):
        if mandatory is False and params == {"attack_kind": "any", "roll_type": "wound"}:
            return ScopedAttackReroll(
                roll_type="wound", target_keywords=("MONSTER", "VEHICLE"), all_attacks=True
            )
        if (
            mandatory is True
            and type(value) is int
            and value == 1
            and isinstance(roll, str)
            and roll in ("hit", "wound")
            and params == {"attack_kind": "ranged", "roll_type": roll, "reroll_unmodified_value": 1}
        ):
            return ScopedAttackReroll(
                roll_type=roll,
                mandatory=True,
                unmodified_value=1,
                target_keywords=("MONSTER", "VEHICLE"),
            )

    distance = gate.get("maximum_distance_inches")
    if (
        clause.target.kind is RuleTargetKind.THIS_MODEL
        and type(distance) in {int, float}
        and isinstance(distance, int | float)
        and distance > 0
        and gate
        == {
            "gate_subject": "attack_target",
            "target_constraint": "closest_eligible",
            "maximum_distance_inches": distance,
        }
        and mandatory is False
        and params == {"attack_kind": "ranged", "roll_type": "hit"}
    ):
        return ScopedAttackReroll(roll_type="hit", closest_range_inches=float(distance))
    return None


def is_melee_attack_reroll(context: AttackRerollPermissionContext) -> bool:
    if context.source_phase is not BattlePhase.FIGHT:
        return False
    weapon = context.weapon_profile
    if weapon is None:
        # The native Wound continuation authenticates the attack from its
        # Fight sequence and passes no profile in the permission context.
        return context.roll_type == "attack_sequence.wound"
    return weapon.range_profile.kind is RangeProfileKind.MELEE


def scoped_attack_reroll_handler(
    source: CatalogDatasheetClauseSource,
    descriptor: ScopedAttackReroll,
    restrictions: ShootingTargetRestrictionHookRegistry | None,
    army_catalog: ArmyCatalog | None,
) -> Callable[[AttackRerollPermissionContext], SourceBackedRerollPermissionContext | None]:
    def handler(
        context: AttackRerollPermissionContext,
    ) -> SourceBackedRerollPermissionContext | None:
        if (
            context.player_id != source.player_id
            or context.roll_type != f"attack_sequence.{descriptor.roll_type}"
            or context.timing_window != context.roll_type
            or not source_applies_to_rules_unit(
                source=source,
                context_unit_id=context.attacking_unit_instance_id,
                state=context.state,
            )
            or context.attacker_model_instance_id
            not in current_effect_target_model_ids(state=context.state, source=source)
        ):
            return None
        if descriptor.requires_unshocked_melee_model:
            if not is_melee_attack_reroll(context) or rules_unit_is_battle_shocked(
                state=context.state, unit_instance_id=source.unit.unit_instance_id
            ):
                return None
        elif descriptor.unit_hit_source is not None or descriptor.target_keywords:
            if (
                descriptor.unit_hit_source is not None
                and source.record.source_kind is not descriptor.unit_hit_source
            ):
                return None
            weapon = context.weapon_profile
            if weapon is None:
                return None
            if context.source_phase is BattlePhase.SHOOTING:
                if weapon.range_profile.kind is not RangeProfileKind.DISTANCE:
                    return None
            elif not (descriptor.all_attacks and is_melee_attack_reroll(context)):
                return None
            if descriptor.requires_spotted_target:
                from warhammer40k_core.engine.faction_content.attack_target_status import (
                    attack_target_is_spotted,
                )

                if not attack_target_is_spotted(context):
                    return None
            if descriptor.requires_closest_eligible and (
                context.shooting_type is None
                or army_catalog is None
                or not target_is_closest_eligible(context, restrictions, army_catalog)
            ):
                return None
            if descriptor.target_keywords:
                if (
                    descriptor.weapon_profile_id is not None
                    and weapon.profile_id != descriptor.weapon_profile_id
                ):
                    return None
                target = rules_unit_view_by_id(
                    state=context.state, unit_instance_id=context.target_unit_instance_id
                )
                matched = not set(descriptor.target_keywords).isdisjoint(
                    (*target.keywords, *target.faction_keywords)
                )
                if matched == descriptor.exclude_keywords:
                    return None
        elif descriptor.closest_range_inches is not None:
            if (
                context.weapon_profile is None
                or context.weapon_profile.range_profile.kind is not RangeProfileKind.DISTANCE
                or context.shooting_type is None
                or army_catalog is None
                or closest_attack_target_distance_inches(
                    state=context.state,
                    attacking_unit_instance_id=context.attacking_unit_instance_id,
                    attacker_model_instance_id=context.attacker_model_instance_id,
                    target_unit_instance_id=context.target_unit_instance_id,
                )
                > descriptor.closest_range_inches
                or not target_is_closest_eligible(context, restrictions, army_catalog)
            ):
                return None
        else:
            # Rule 19.04 preserves a starting Leader/Support's own grant after
            # Bodyguard loss. Source lifetime and living recipients are checked above.
            if not context.state.unit_started_battle_as_attached_leader_or_support(
                source.unit.unit_instance_id
            ):
                return None
            if descriptor.all_attacks:
                if context.source_phase not in {BattlePhase.SHOOTING, BattlePhase.FIGHT}:
                    return None
            elif not is_melee_attack_reroll(context):
                return None

        payload: dict[str, JsonValue] = {
            "catalog_record_id": source.record.record_id,
            "source_rule_id": source.rule_ir.source_id,
            "source_unit_instance_id": source.unit.unit_instance_id,
        }
        if descriptor.unmodified_value is not None:
            payload[f"conditional_{descriptor.roll_type}_reroll"] = {
                "reroll_unmodified_values": [descriptor.unmodified_value],
            }
        return SourceBackedRerollPermissionContext(
            permission=RerollPermission(
                source_id=source.binding_id,
                timing_window=context.timing_window,
                owning_player_id=context.player_id,
                eligible_roll_type=context.roll_type,
                component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
                mandatory=descriptor.mandatory,
            ),
            source_payload=payload,
        )

    return handler


def scoped_attack_reroll_bindings(
    sources: tuple[tuple[CatalogDatasheetClauseSource, ScopedAttackReroll], ...],
    shooting_target_restriction_hooks: ShootingTargetRestrictionHookRegistry | None,
    army_catalog: ArmyCatalog | None,
) -> tuple[AttackRerollPermissionBinding, ...]:
    return tuple(
        AttackRerollPermissionBinding(
            modifier_id=source.binding_id,
            source_id=source.rule_ir.source_id,
            handler=scoped_attack_reroll_handler(
                source, descriptor, shooting_target_restriction_hooks, army_catalog
            ),
        )
        for source, descriptor in sources
    )
