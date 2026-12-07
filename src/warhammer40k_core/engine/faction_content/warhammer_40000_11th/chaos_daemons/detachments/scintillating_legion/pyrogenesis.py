"""Bind Pyrogenesis's printed base and Flux-boosted modes."""

from dataclasses import replace

from warhammer40k_core.core.weapon_profiles import WeaponProfile
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.faction_resource_transfer import (
    FactionResourceTransfer,
    prepare_faction_resource_transfer,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.profile_modifiers import profile_with_delta
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.stratagem_effect_modes import (
    EFFECT_MODE_SELECTION_KIND,
    StratagemEffectMode,
    selected_effect_mode,
)
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.stratagems_model import (
    NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_SOURCE_ID = source.PYROGENESIS_SOURCE_ID
_HANDLER_ID = f"{_SOURCE_ID}:weapon-profile"
_STANDARD = StratagemEffectMode("strength", "+2 Strength")
_ENHANCED = StratagemEffectMode(
    "flux", "Spend 1 Flux for +3 Strength and improved AP", source.FLUX_RESOURCE_KIND, 1
)


def records() -> tuple[StratagemCatalogRecord, ...]:
    matched = tuple(
        record
        for record in source_backed_detachment_stratagem_activation_records()
        if record.detachment_id == source.SCINTILLATING_LEGION
        and record.definition.stratagem_id == source.PYROGENESIS_STRATAGEM_ID
    )
    if (
        {record.definition.timing.phase for record in matched}
        != {BattlePhase.SHOOTING, BattlePhase.FIGHT}
        or len(matched) != 2
        or any(
            record.definition.name != "PYROGENESIS" or record.definition.command_point_cost != 1
            for record in matched
        )
    ):
        raise GameLifecycleError("Pyrogenesis source records drifted.")
    return tuple(_record(record) for record in matched)


def _record(record: StratagemCatalogRecord) -> StratagemCatalogRecord:
    definition = record.definition
    shooting = definition.timing.phase is BattlePhase.SHOOTING
    return replace(
        record,
        definition=replace(
            definition,
            source_id=_SOURCE_ID,
            timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
            target_spec=replace(
                definition.target_spec,
                target_policy_id=NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID
                if shooting
                else NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
                required_keywords=("TZEENTCH",),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            handler_id=_HANDLER_ID,
            effect_payload={
                "requires_own_turn": shooting,
                "effect_selection_kind": EFFECT_MODE_SELECTION_KIND,
                "effect_modes": [_STANDARD.metadata(), _ENHANCED.metadata()],
            },
        ),
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(handler_id=_HANDLER_ID, handler=_apply, validator=_validate)


def profile_binding() -> WeaponProfileModifierBinding:
    return WeaponProfileModifierBinding(
        modifier_id=_HANDLER_ID, source_id=_SOURCE_ID, handler=_modify_profile
    )


def _prepare(
    context: StratagemHandlerContext,
) -> tuple[PersistingEffect, FactionResourceTransfer | None]:
    use = context.use_record
    (target,) = use.targeted_unit_instance_ids
    mode = selected_effect_mode(context.definition.effect_payload, use.effect_selection)
    if mode not in (_STANDARD, _ENHANCED) or use.active_player_id is None:
        raise GameLifecycleError("Pyrogenesis requires a legal mode and a turn owner.")
    boosted = mode == _ENHANCED
    transfer = None
    if boosted:
        transfer = prepare_faction_resource_transfer(
            state=context.state,
            payer_id=use.player_id,
            resource_kind=source.FLUX_RESOURCE_KIND,
            amount=1,
            source_id=use.use_id,
        )
    effect = PersistingEffect(
        effect_id=f"{use.use_id}:pyrogenesis",
        source_rule_id=_SOURCE_ID,
        owner_player_id=use.player_id,
        target_unit_instance_ids=(target,),
        started_battle_round=use.battle_round,
        started_phase=use.phase,
        expiration=EffectExpiration.end_phase(
            battle_round=use.battle_round, phase=use.phase, player_id=use.active_player_id
        ),
        effect_payload={"mode_id": _ENHANCED.mode_id if boosted else _STANDARD.mode_id},
    )
    return effect, transfer


def _validate(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    try:
        _prepare(context)
    except GameLifecycleError as exc:
        return StratagemHandlerExecutionResult.invalid(handler_id=_HANDLER_ID, reason=str(exc))
    return StratagemHandlerExecutionResult.applied(handler_id=_HANDLER_ID)


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    effect, transfer = _prepare(context)
    context.state.record_persisting_effect(effect)
    if transfer is not None:
        context.state.faction_resource_ledgers = list(transfer.updated_ledgers)
        context.decisions.event_log.append(
            "stratagem_faction_resource_transferred",
            {
                "use_id": context.use_record.use_id,
                "source_rule_id": _SOURCE_ID,
                "spend": validate_json_value(transfer.spend.to_payload()),
                "gain": validate_json_value(transfer.gain.to_payload()),
            },
        )
    return StratagemHandlerExecutionResult.applied(
        handler_id=_HANDLER_ID, replay_payload=validate_json_value(effect.to_payload())
    )


def _modify_profile(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if _SOURCE_ID in profile.source_ids:
        return profile
    effect = next(
        (
            row
            for row in context.state.persisting_effects_for_unit(context.attacking_unit_instance_id)
            if row.source_rule_id == _SOURCE_ID and row.started_phase is context.source_phase
        ),
        None,
    )
    if effect is None:
        return profile
    payload = effect.effect_payload
    if not isinstance(payload, dict) or payload.get("mode_id") not in {
        _STANDARD.mode_id,
        _ENHANCED.mode_id,
    }:
        raise GameLifecycleError("Pyrogenesis's persisted mode is invalid.")
    boosted = payload["mode_id"] == _ENHANCED.mode_id
    return replace(
        profile,
        strength=profile_with_delta(profile.strength, 3 if boosted else 2, source_id=_SOURCE_ID),
        armor_penetration=profile_with_delta(profile.armor_penetration, -1, source_id=_SOURCE_ID)
        if boosted
        else profile.armor_penetration,
        source_ids=tuple(sorted((*profile.source_ids, _SOURCE_ID))),
    )
