"""Exquisite Swordsmanship uses the native mandatory grant and activation identities."""

from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
    WeaponProfile,
)
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
    rules_unit_charged_this_turn,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FightUnitSelectedContext,
    FightUnitSelectedGrant,
    FightUnitSelectedGrantBinding,
    FightUnitSelectedTimedEffect,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)

SOURCE = "40k-app-v1008:emperors-children:peerless-bladesmen:exquisite-swordsmanship"
CONTRIBUTION_ID = SOURCE
_ABILITIES = {
    WeaponKeyword.LETHAL_HITS: (AbilityDescriptor.lethal_hits(), "Lethal Hits"),
    WeaponKeyword.SUSTAINED_HITS: (AbilityDescriptor.sustained_hits(1), "Sustained Hits 1"),
}


def _binding(keyword: WeaponKeyword) -> FightUnitSelectedGrantBinding:
    hook_id = f"{SOURCE}:{keyword.value}"

    def grant(context: FightUnitSelectedContext) -> FightUnitSelectedGrant | None:
        state = context.state
        army = state.army_definition_for_player(context.player_id)
        if army is None or "peerless-bladesmen" not in army.detachment_selection.detachment_ids:
            return None
        unit = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
        phase = state.fight_phase_state
        active = None if phase is None else phase.active_activation
        extra = (
            active is not None
            and active.additional_model_instance_id is not None
            and active.request_id == context.request_id
            and active.result_id == context.result_id
            and active.unit_instance_id == context.unit_instance_id
        )
        if (
            unit.owner_player_id != context.player_id
            or "EMPEROR'S CHILDREN" not in unit.faction_keywords
            or (
                not extra
                and not rules_unit_charged_this_turn(
                    state=state, unit_instance_id=context.unit_instance_id
                )
            )
        ):
            return None
        effect = FightUnitSelectedTimedEffect(
            expiration="end_phase",
            effect_payload={
                "effect_kind": SOURCE,
                "activation_request_id": context.request_id,
                "activation_result_id": context.result_id,
                "unit_instance_id": context.unit_instance_id,
                "keyword": keyword.value,
            },
        )
        return FightUnitSelectedGrant(
            hook_id=hook_id,
            source_id=SOURCE,
            label=_ABILITIES[keyword][1],
            decline_allowed=extra,
            replay_payload=effect.effect_payload,
            timed_effects=(effect,),
        )

    return FightUnitSelectedGrantBinding(hook_id=hook_id, source_id=SOURCE, handler=grant)


def _profile(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    phase = context.state.fight_phase_state
    if (
        context.source_phase is not BattlePhase.FIGHT
        or profile.range_profile.kind is not RangeProfileKind.MELEE
        or phase is None
        or phase.active_activation is None
        or phase.active_activation.unit_instance_id != context.attacking_unit_instance_id
    ):
        return profile
    activation = phase.active_activation
    if (
        activation.additional_model_instance_id is not None
        and activation.additional_model_instance_id != context.attacker_model_instance_id
    ):
        return profile
    # A second selection of the same unit has its own choice, even within this phase.
    selected: WeaponKeyword | None = None
    for effect in context.state.persisting_effects_for_unit(activation.unit_instance_id):
        if effect.source_rule_id != SOURCE or effect.owner_player_id != activation.player_id:
            continue
        payload = effect.effect_payload
        if not isinstance(payload, dict) or payload.get("effect_kind") != SOURCE:
            raise GameLifecycleError("Invalid Exquisite Swordsmanship effect.")
        if (payload.get("activation_request_id"), payload.get("activation_result_id")) == (
            activation.request_id,
            activation.result_id,
        ):
            key = payload.get("keyword")
            if selected is not None or key not in tuple(k.value for k in _ABILITIES):
                raise GameLifecycleError("Expected one Exquisite Swordsmanship choice.")
            selected = next(k for k in _ABILITIES if k.value == key)
    if selected is None:
        return profile
    keyword = selected
    return grant_weapon_ability(
        profile,
        keyword=keyword,
        ability=_ABILITIES[keyword][0],
        source_id=SOURCE,
        source_instance_id=f"{SOURCE}:{activation.result_id}",
    )


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        fight_unit_selected_grant_hook_bindings=tuple(_binding(k) for k in _ABILITIES),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=SOURCE,
                source_id=SOURCE,
                handler=_profile,
            ),
        ),
    )
