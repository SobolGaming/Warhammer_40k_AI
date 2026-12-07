"""Bind the two source modes for removing Tzeentch units to Strategic Reserves."""

from dataclasses import replace

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagem_effect_modes import (
    EFFECT_MODE_SELECTION_KIND,
    StratagemEffectMode,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    COMPANION_CANONICAL_RULES_UNIT_KEY,
    COMPANION_IS_STRATAGEM_TARGET_KEY,
    COMPANION_MATCHES_TARGET_POLICY_KEY,
    COMPANION_OPTIONAL_KEY,
    DECLARE_FIGHT_END_STRATAGEM_WINDOW,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_STANDARD = StratagemEffectMode(
    "retreat", "Remove one unengaged unit", unengaged_target_required=True
)
_FLUX = StratagemEffectMode(
    "flux",
    "Spend 1 Flux to remove up to two units",
    source.FLUX_RESOURCE_KIND,
    1,
    companion_allowed=True,
)


def stratagem_record() -> StratagemCatalogRecord:
    (retained,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.SCINTILLATING_LEGION
        and row.definition.stratagem_id == source.DELIRIUM_UNMADE_STRATAGEM_ID
    )
    definition = retained.definition
    if (
        definition.name != "DELIRIUM UNMADE"
        or definition.command_point_cost != 1
        or definition.timing.phase is not BattlePhase.FIGHT
        or definition.timing.trigger_kind is not TimingTriggerKind.END_PHASE
    ):
        raise GameLifecycleError("Delirium Unmade source record drifted.")
    rule = source.delirium_unmade_rule_ir()
    return replace(
        retained,
        definition=replace(
            definition,
            source_id=rule.source_id,
            target_spec=replace(
                definition.target_spec,
                target_policy_id=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
                required_keywords=("TZEENTCH",),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(
                {
                    "rule_ir": rule.to_payload(),
                    "requires_opponent_turn": True,
                    DECLARE_FIGHT_END_STRATAGEM_WINDOW: True,
                    "effect_selection_kind": EFFECT_MODE_SELECTION_KIND,
                    "effect_modes": [_STANDARD.metadata(), _FLUX.metadata()],
                    COMPANION_OPTIONAL_KEY: True,
                    COMPANION_CANONICAL_RULES_UNIT_KEY: True,
                    COMPANION_MATCHES_TARGET_POLICY_KEY: True,
                    COMPANION_IS_STRATAGEM_TARGET_KEY: True,
                }
            ),
        ),
    )
