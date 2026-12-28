"""Destroy the Daemonic, v1008 owner 8eb990cb."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.keyword_attack_rerolls import KeywordAttackOnes

SOURCE_ID = "phase17e:imperial-agents:ordo-malleus-daemon-hunters:rule"
CONTRIBUTION_ID = (
    "warhammer_40000_11th:imperial_agents:detachment:ordo_malleus_daemon_hunters:rule:attack-ones"
)


def runtime_contribution() -> RuntimeContentContribution:
    keywords = ("INQUISITOR", "INQUISITORIAL AGENTS", "ORDO MALLEUS")
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        attack_reroll_permission_bindings=(
            KeywordAttackOnes(
                "imperial-agents",
                "ordo-malleus-daemon-hunters",
                SOURCE_ID,
                keywords,
                "attack_sequence.hit",
            ).binding(),
            KeywordAttackOnes(
                "imperial-agents",
                "ordo-malleus-daemon-hunters",
                SOURCE_ID,
                keywords,
                "attack_sequence.wound",
                "DAEMON",
            ).binding(),
        ),
    )
