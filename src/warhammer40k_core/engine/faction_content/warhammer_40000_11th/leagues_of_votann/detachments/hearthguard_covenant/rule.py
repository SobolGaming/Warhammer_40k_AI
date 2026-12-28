"""Avatars of the Ancestors ranged permission, v1008 owner 291c61a7."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.keyword_attack_rerolls import KeywordAttackOnes

SOURCE_ID = "phase17e:leagues-of-votann:hearthguard-covenant:rule"
CONTRIBUTION_ID = f"{SOURCE_ID}:ranged-wound-ones"


def runtime_contribution() -> RuntimeContentContribution:
    grant = KeywordAttackOnes(
        faction_id="leagues-of-votann",
        detachment_id="hearthguard-covenant",
        source_id=SOURCE_ID,
        attacker_keywords=("KÂHL", "EINHYR CHAMPION", "EINHYR HEARTHGUARD", "ÛTHAR THE DESTINED"),
        roll="attack_sequence.wound",
        keyword_scope="unit",
        mandatory=False,
        ranged_target_within_inches=9.0,
    )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        attack_reroll_permission_bindings=(grant.binding(),),
    )
