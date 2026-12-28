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
    rules_unit_charged_this_turn,
    source_applies_to_rules_unit,
)
from warhammer40k_core.engine.catalog_nested_attack_reroll_runtime import (
    objectives_outside_player_control_in_target_range,
    target_is_closest_eligible,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.generic_rule_attack_conditions import (
    closest_attack_target_distance_inches,
    source_unit_strength_context,
    target_unit_strength_context,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_is_battle_shocked, rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionHookRegistry
from warhammer40k_core.engine.unit_proximity import rules_unit_within_friendly_keyworded_units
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
    requires_own_shooting: bool = False
    requires_ingress_this_turn: bool = False
    melee_only: bool = False
    melee_role_pair: tuple[str, str] | None = None
    at_or_below_half: bool = False
    target_strength: str | None = None
    requires_leading: bool = False
    full_reroll_when: str | None = None
    requires_objective_target: bool | None = None
    friendly_keywords: tuple[str, ...] = ()
    friendly_distance_inches: float | None = None

    def permits_source(self, kind: AbilitySourceKind) -> bool:
        if self.unit_hit_source is None or kind is self.unit_hit_source:
            return True
        # The equipped unit-wide Hit-one permission has the same printed
        # recipient as its datasheet counterpart. The bearer must still be live.
        return (
            self.unit_hit_source is AbilitySourceKind.DATASHEET
            and kind is AbilitySourceKind.WARGEAR
            and self.melee_only
            and self.roll_type == "hit"
            and self.unmodified_value == 1
            and not self.mandatory
            and not self.target_keywords
        )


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
    if set(gate) == {"required_model_profile_id", "recipient_model_profile_id"}:
        required = gate["required_model_profile_id"]
        recipient = gate["recipient_model_profile_id"]
        if (
            clause.target.kind is not RuleTargetKind.THIS_UNIT
            or not isinstance(required, str)
            or not required.strip()
            or not isinstance(recipient, str)
            or not recipient.strip()
            or required == recipient
            or not isinstance(roll, str)
            or roll not in ("hit", "wound")
            or not explicit
            or mandatory is not False
            or params != {"attack_kind": "melee", "roll_type": roll}
        ):
            return None
        return ScopedAttackReroll(
            roll_type=roll, melee_only=True, melee_role_pair=(required, recipient)
        )
    if set(gate) == {"weapon_profile_id"}:
        profile_key = gate["weapon_profile_id"]
        if (
            clause.target.kind is not RuleTargetKind.THIS_MODEL
            or not isinstance(profile_key, str)
            or not profile_key.strip()
            or not isinstance(roll, str)
            or roll not in ("hit", "wound")
            or mandatory is not False
            or not explicit
            or params != {"attack_kind": "melee", "roll_type": roll}
        ):
            return None
        return ScopedAttackReroll(
            roll_type=roll,
            melee_only=True,
            weapon_profile_id=profile_key,
            unit_hit_source=AbilitySourceKind.WARGEAR,
        )
    if set(gate) == {"target_in_objective_range"}:
        required = gate["target_in_objective_range"]
        if (
            clause.target.kind is not RuleTargetKind.THIS_UNIT
            or not isinstance(roll, str)
            or roll not in ("hit", "wound")
            or not isinstance(required, bool)
            or required is not (roll == "wound")
            or mandatory is not True
            or type(value) is not int
            or value != 1
            or params != {"attack_kind": "any", "roll_type": roll, "reroll_unmodified_value": 1}
        ):
            return None
        return ScopedAttackReroll(
            roll_type=roll,
            mandatory=True,
            unmodified_value=1,
            all_attacks=True,
            requires_objective_target=required,
        )
    if "full_reroll_when" in gate:
        upgrade = gate["full_reroll_when"]
        friendly_keywords: tuple[str, ...] = ()
        friendly_radius = None
        bound_profile: str | None = None
        if upgrade in ("friendly_keyword_range", "friendly_keyword_range_on_objective"):
            keys = {"full_reroll_when", "required_keywords", "distance_inches"}
            if upgrade == "friendly_keyword_range_on_objective":
                typed_id = gate.get("weapon_profile_id")
                if not isinstance(typed_id, str) or not typed_id.strip():
                    return None
                bound_profile = typed_id
                keys.add("weapon_profile_id")
            required = gate.get("required_keywords")
            expected_keywords = ("ADEPTUS MECHANICUS", "BATTLELINE")
            radius = gate.get("distance_inches")
            if (
                set(gate) != keys
                or required != expected_keywords
                or type(radius) is not float
                or radius != 6.0
            ):
                return None
            friendly_keywords = expected_keywords
            friendly_radius = radius
        elif len(gate) != 1:
            return None
        axis = params.get("attack_kind")
        if (
            clause.target.kind is not RuleTargetKind.THIS_UNIT
            or not isinstance(upgrade, str)
            or not isinstance(roll, str)
            or not explicit
            or type(mandatory) is not bool
            or type(value) is not int
            or value != 1
            or set(params) != {"roll_type", "attack_kind", "reroll_unmodified_value"}
            or (upgrade, axis, roll, mandatory)
            not in (
                ("neither_imperium_nor_chaos", "any", "hit", False),
                ("charged_this_turn", "melee", "hit", True),
                ("friendly_keyword_range", "any", "hit", True),
                ("friendly_keyword_range_on_objective", "ranged", "wound", True),
                ("closest_eligible", "ranged", "hit", True),
                ("target_in_objective_range", "any", "wound", True),
                ("objective_not_controlled", "ranged", "wound", True),
                ("led_below_starting", "any", "wound", True),
            )
        ):
            return None
        return ScopedAttackReroll(
            roll_type=roll,
            mandatory=mandatory,
            unmodified_value=1,
            all_attacks=axis == "any",
            melee_only=axis == "melee",
            full_reroll_when=upgrade,
            friendly_keywords=friendly_keywords,
            friendly_distance_inches=friendly_radius,
            weapon_profile_id=bound_profile,
        )
    if "target_strength" in gate:
        strength = gate["target_strength"]
        axis = params.get("attack_kind")
        if (
            set(gate)
            != ({"target_strength", "relationship"} if axis == "melee" else {"target_strength"})
            or (axis == "melee" and gate["relationship"] != "this_model_leading_unit")
            or not explicit
            or mandatory is not False
            or not isinstance(strength, str)
            or not isinstance(roll, str)
            or set(params) != {"roll_type", "attack_kind"}
            or (clause.target.kind, axis, roll, strength)
            not in (
                (RuleTargetKind.THIS_UNIT, "melee", "hit", "below_starting"),
                (RuleTargetKind.THIS_UNIT, "melee", "wound", "below_half"),
                (RuleTargetKind.THIS_MODEL, "any", "hit", "starting"),
                (RuleTargetKind.THIS_MODEL, "any", "hit", "below_starting"),
                (RuleTargetKind.THIS_MODEL, "any", "hit", "below_half"),
                (RuleTargetKind.THIS_MODEL, "any", "wound", "below_half"),
                (RuleTargetKind.THIS_UNIT, "ranged", "hit", "starting_or_ones"),
            )
        ):
            return None
        return ScopedAttackReroll(
            roll_type=roll,
            all_attacks=axis == "any",
            target_strength=strength,
            melee_only=axis == "melee",
            requires_leading=axis == "melee",
        )
    keyword_gate = gate.get("required_keywords")
    if (
        clause.target.kind in (RuleTargetKind.THIS_UNIT, RuleTargetKind.THIS_MODEL)
        and keyword_gate in (("CHARACTER",), ("INFANTRY",))
        and gate == {"keyword_match": "any", "required_keywords": keyword_gate}
        and explicit
        and mandatory is False
        and roll in ("hit", "wound")
        and type(value) is int
        and params == {"roll_type": roll, "attack_kind": "any", "reroll_unmodified_value": 1}
    ):
        return ScopedAttackReroll(
            roll_type=roll,
            unmodified_value=1,
            all_attacks=True,
            target_keywords=keyword_gate,
            unit_hit_source=AbilitySourceKind.DATASHEET,
        )
    half = gate.get("at_or_below_half")
    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and type(half) is bool
        and gate == {"relationship": "attacking_unit", "at_or_below_half": half}
        and explicit
        and mandatory is False
        and params == {"attack_kind": "melee", "roll_type": "wound" if half else "hit"}
    ):
        return ScopedAttackReroll(
            roll_type="wound" if half else "hit", melee_only=True, at_or_below_half=half
        )
    if "requires_ingress_this_turn" in gate:
        if (
            clause.target.kind is not RuleTargetKind.THIS_UNIT
            or set(gate) != {"relationship", "own_shooting_phase", "requires_ingress_this_turn"}
            or gate["relationship"] != "attacking_unit"
            or gate["own_shooting_phase"] is not True
            or gate["requires_ingress_this_turn"] is not True
            or not explicit
            or mandatory is not False
            or params != {"attack_kind": "ranged", "roll_type": "hit"}
        ):
            return None
        return ScopedAttackReroll(
            roll_type="hit",
            unit_hit_source=AbilitySourceKind.DATASHEET,
            requires_own_shooting=True,
            requires_ingress_this_turn=True,
        )
    own_phase = gate.get("own_shooting_phase")
    axis = params.get("attack_kind")
    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and type(own_phase) is bool
        and gate == {"relationship": "attacking_unit", "own_shooting_phase": own_phase}
        and (axis == "ranged" or (axis == "melee" and not own_phase))
        and explicit
        and mandatory is False
        and type(value) is int
        and isinstance(roll, str)
        and (roll == "hit" or (roll == "wound" and axis == "ranged" and not own_phase))
        and params == {"attack_kind": axis, "roll_type": roll, "reroll_unmodified_value": 1}
    ):
        return ScopedAttackReroll(
            roll_type=roll,
            unmodified_value=1,
            unit_hit_source=AbilitySourceKind.DATASHEET,
            requires_own_shooting=own_phase,
            melee_only=axis == "melee",
        )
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
        if mandatory is False and params == {"attack_kind": "melee", "roll_type": "wound"}:
            return ScopedAttackReroll(
                roll_type="wound",
                target_keywords=("MONSTER", "VEHICLE"),
                melee_only=True,
                unit_hit_source=AbilitySourceKind.DATASHEET,
            )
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


def _target_in_objective_range(context: AttackRerollPermissionContext) -> bool:
    from warhammer40k_core.engine.attack_sequence_dice_rerolls import (
        _target_unit_within_any_objective_marker_range,
    )

    return _target_unit_within_any_objective_marker_range(
        state=context.state, target_unit_instance_id=context.target_unit_instance_id
    )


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
        mandatory = descriptor.mandatory
        face = descriptor.unmodified_value
        if descriptor.melee_role_pair is not None:
            if (
                source.record.source_kind is not AbilitySourceKind.DATASHEET
                or context.source_phase is not BattlePhase.FIGHT
                or not is_melee_attack_reroll(context)
            ):
                return None
            required, recipient = descriptor.melee_role_pair
            own = {m.model_instance_id for m in source.unit.own_models}
            living = {
                m.model_instance_id: m.model_profile_id
                for m in rules_unit_view_by_id(
                    state=context.state, unit_instance_id=source.unit.unit_instance_id
                ).alive_models()
                if m.model_instance_id in own
            }
            if (
                living.get(context.attacker_model_instance_id) != recipient
                or required not in living.values()
            ):
                return None
        elif descriptor.melee_only and descriptor.weapon_profile_id is not None:
            if (
                source.record.source_kind is not AbilitySourceKind.WARGEAR
                or context.source_phase is not BattlePhase.FIGHT
                or not is_melee_attack_reroll(context)
                or context.weapon_profile is None
                or context.weapon_profile.profile_id != descriptor.weapon_profile_id
            ):
                return None
        elif descriptor.full_reroll_when is not None:
            if source.record.source_kind is not AbilitySourceKind.DATASHEET:
                return None
            if context.source_phase is BattlePhase.FIGHT:
                if not (
                    descriptor.melee_only or descriptor.all_attacks
                ) or not is_melee_attack_reroll(context):
                    return None
            elif context.source_phase is BattlePhase.SHOOTING:
                weapon = context.weapon_profile
                if descriptor.melee_only or (
                    weapon is not None
                    and weapon.range_profile.kind is not RangeProfileKind.DISTANCE
                ):
                    return None
            else:
                return None
            upgrade = descriptor.full_reroll_when
            if upgrade == "neither_imperium_nor_chaos":
                target = rules_unit_view_by_id(
                    state=context.state, unit_instance_id=context.target_unit_instance_id
                )
                improved = {"IMPERIUM", "CHAOS"}.isdisjoint(
                    (*target.keywords, *target.faction_keywords)
                )
            elif upgrade in ("friendly_keyword_range", "friendly_keyword_range_on_objective"):
                if upgrade == "friendly_keyword_range_on_objective" and (
                    context.weapon_profile is None
                    or context.weapon_profile.profile_id != descriptor.weapon_profile_id
                    or not _target_in_objective_range(context)
                ):
                    return None
                if descriptor.friendly_distance_inches is None:
                    raise GameLifecycleError("Friendly reroll grant requires a range.")
                improved = rules_unit_within_friendly_keyworded_units(
                    state=context.state,
                    source_unit_instance_id=context.attacking_unit_instance_id,
                    required_keyword_sequence=descriptor.friendly_keywords,
                    max_range_inches=descriptor.friendly_distance_inches,
                )
            elif upgrade == "charged_this_turn":
                improved = rules_unit_charged_this_turn(
                    state=context.state, unit_instance_id=context.attacking_unit_instance_id
                )
            elif upgrade == "target_in_objective_range":
                improved = _target_in_objective_range(context)
            elif upgrade == "objective_not_controlled":
                improved = bool(
                    objectives_outside_player_control_in_target_range(
                        context, include_uncontrolled=True
                    )
                )
            elif upgrade == "closest_eligible":
                if (
                    army_catalog is None
                    or context.weapon_profile is None
                    or context.shooting_type is None
                ):
                    return None
                improved = target_is_closest_eligible(context, restrictions, army_catalog)
            elif upgrade == "led_below_starting":
                if not context.state.unit_started_battle_as_attached_leader_or_support(
                    source.unit.unit_instance_id
                ):
                    return None
                improved = source_unit_strength_context(
                    state=context.state,
                    attacking_unit_instance_id=context.attacking_unit_instance_id,
                ).is_below_starting_strength
            else:
                return None
            if improved:
                mandatory = False
                face = None
        elif (
            descriptor.target_strength is not None
            or descriptor.requires_objective_target is not None
        ):
            if source.record.source_kind is not AbilitySourceKind.DATASHEET:
                return None
            if (
                descriptor.requires_leading
                and not context.state.unit_started_battle_as_attached_leader_or_support(
                    source.unit.unit_instance_id
                )
            ):
                return None
            if context.source_phase is BattlePhase.FIGHT:
                if not (
                    descriptor.all_attacks or descriptor.melee_only
                ) or not is_melee_attack_reroll(context):
                    return None
            elif context.source_phase is BattlePhase.SHOOTING:
                if descriptor.melee_only:
                    return None
                weapon = context.weapon_profile
                if (
                    weapon is not None
                    and weapon.range_profile.kind is not RangeProfileKind.DISTANCE
                ):
                    return None
            else:
                return None
            if descriptor.requires_objective_target is not None:
                if descriptor.requires_objective_target and not _target_in_objective_range(context):
                    return None
            elif descriptor.target_strength is not None:
                status = target_unit_strength_context(
                    state=context.state, target_unit_instance_id=context.target_unit_instance_id
                )
                if descriptor.target_strength == "starting_or_ones":
                    if status.is_below_starting_strength:
                        mandatory = True
                        face = 1
                elif not {
                    "starting": not status.is_below_starting_strength,
                    "below_starting": status.is_below_starting_strength,
                    "below_half": status.is_below_half_strength,
                }[descriptor.target_strength]:
                    return None
        elif descriptor.requires_unshocked_melee_model:
            if not is_melee_attack_reroll(context) or rules_unit_is_battle_shocked(
                state=context.state, unit_instance_id=source.unit.unit_instance_id
            ):
                return None
        elif (
            descriptor.melee_only
            and descriptor.unmodified_value is None
            and not descriptor.target_keywords
        ):
            if (
                source.record.source_kind is not AbilitySourceKind.DATASHEET
                or not is_melee_attack_reroll(context)
            ):
                return None
            if (
                descriptor.at_or_below_half
                and not source_unit_strength_context(
                    state=context.state,
                    attacking_unit_instance_id=context.attacking_unit_instance_id,
                ).is_at_or_below_half_strength
            ):
                return None
        elif descriptor.unit_hit_source is not None or descriptor.target_keywords:
            if not descriptor.permits_source(source.record.source_kind):
                return None
            weapon = context.weapon_profile
            # A Wound continuation can omit the profile for a phase-qualified
            # melee grant or a grant covering both weapon types.
            targeted_wound = (
                descriptor.roll_type == "wound"
                and descriptor.unit_hit_source is AbilitySourceKind.DATASHEET
                and bool(descriptor.target_keywords)
                and (descriptor.melee_only or descriptor.all_attacks)
            )
            if weapon is None and not targeted_wound:
                return None
            if descriptor.requires_own_shooting and (
                context.state.active_player_id != source.player_id
                or context.state.current_battle_phase is not BattlePhase.SHOOTING
            ):
                return None
            if descriptor.requires_ingress_this_turn and not any(
                row.is_ingress
                and row.battle_round == context.state.battle_round
                and row.turn_player_id == source.player_id
                and row.unit_instance_id == context.attacking_unit_instance_id
                for row in context.state.phase_movement_history
            ):
                return None
            if descriptor.melee_only:
                if not is_melee_attack_reroll(context):
                    return None
            elif context.source_phase is BattlePhase.SHOOTING:
                if (
                    weapon is not None
                    and weapon.range_profile.kind is not RangeProfileKind.DISTANCE
                ):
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
                if descriptor.weapon_profile_id is not None and (
                    weapon is None or weapon.profile_id != descriptor.weapon_profile_id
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
        if face is not None:
            payload[f"conditional_{descriptor.roll_type}_reroll"] = {
                "reroll_unmodified_values": [face],
            }
        return SourceBackedRerollPermissionContext(
            permission=RerollPermission(
                source_id=source.binding_id,
                timing_window=context.timing_window,
                owning_player_id=context.player_id,
                eligible_roll_type=context.roll_type,
                component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
                mandatory=mandatory,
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
