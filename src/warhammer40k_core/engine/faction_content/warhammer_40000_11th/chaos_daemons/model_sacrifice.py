"""December selected-to-fight grant for the physical Split variant."""

from hashlib import sha256

from warhammer40k_core.engine.fight_model_sacrifice import damage_continuation
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FightModelSacrifice,
    FightUnitSelectedGrantBinding,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.rules.ability_damage_source import (
    AbilityDamageClassification,
    AbilityDamageSource,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008,
)

SHEET = "000002583"
ABILITY = SHEET + ":exploding-horrors"
PAGE = "40k-app:v1008:chaos-daemons:blue-horrors"
SOURCE = PAGE + ":" + ABILITY
HOOK = "fight_model_sacrifice:" + SOURCE


def binding() -> FightUnitSelectedGrantBinding:
    catalog, _ = chaos_daemons_admission_v1008.expanded_catalog()
    (descriptor,) = (
        a
        for a in catalog.datasheet_by_id(SHEET).abilities
        if a.ability_id == ABILITY and a.source_id == SOURCE
    )
    damage = AbilityDamageSource(
        SOURCE,
        sha256(descriptor.effect_description.encode()).hexdigest(),
        AbilityDamageClassification.OTHER,
    )
    return FightUnitSelectedGrantBinding(
        hook_id=HOOK,
        source_id=SOURCE,
        handler=FightModelSacrifice(
            datasheet_id=SHEET,
            sheet_source_id=PAGE,
            descriptor=descriptor,
            source=damage,
            profile_id=SHEET + ":blue-horrors",
            materialization_id="horror-materialization:brimstone-horror",
            threshold=4,
        ),
    )


def continuation() -> MortalWoundFeelNoPainContinuationHookBinding:
    return damage_continuation(SOURCE)
