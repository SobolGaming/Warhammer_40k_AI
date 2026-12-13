"""Core battle-size duplication limits over canonical catalog keywords."""

from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.engine.list_validation import BattleSize, BattleSizeMusteringPolicy
from warhammer40k_core.engine.roster_keyword_grants import keyword_grants


def datasheet_unit_limit(
    datasheet: DatasheetDefinition,
    *,
    policy: BattleSizeMusteringPolicy,
    selected: tuple[DetachmentDefinition, ...] = (),
) -> int:
    """Apply the Dedicated Transport exception only at source-backed battle sizes."""
    if (
        "BATTLELINE" in datasheet.effective_keywords
        or any(g.granted == "BATTLELINE" for g in keyword_grants(datasheet, selected))
        or (
            policy.battle_size in (BattleSize.INCURSION, BattleSize.STRIKE_FORCE)
            and "DEDICATED TRANSPORT" in datasheet.effective_keywords
        )
    ):
        return policy.battleline_unit_limit
    return policy.unit_limit
