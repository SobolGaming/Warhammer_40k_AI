"""Detachment keyword grants shared by duplication checks and instantiated models."""

from dataclasses import dataclass

from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.engine.model_keyword_grants import grant_unit_keywords
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)


@dataclass(frozen=True, slots=True)
class RosterKeywordGrant:
    source_id: str
    faction: str
    detachment: str
    any_keywords: tuple[str, ...]
    granted: str

    def applies(
        self, sheet: DatasheetDefinition, selected: tuple[DetachmentDefinition, ...]
    ) -> bool:
        return bool(set(self.any_keywords).intersection(sheet.effective_keywords)) and any(
            row.faction_id == self.faction
            and row.detachment_id == self.detachment
            and self.source_id in row.rule_source_ids
            and sheet.datasheet_id in row.unit_datasheet_ids
            for row in selected
        )


_GRANTS = (
    RosterKeywordGrant(cult.KEYWORDS, cult.FACTION, cult.DETACHMENT, cult.CULTISTS, "BATTLELINE"),
)


def keyword_grants(
    sheet: DatasheetDefinition, selected: tuple[DetachmentDefinition, ...]
) -> tuple[RosterKeywordGrant, ...]:
    return tuple(grant for grant in _GRANTS if grant.applies(sheet, selected))


def apply_roster_keywords(
    unit: UnitInstance, sheet: DatasheetDefinition, selected: tuple[DetachmentDefinition, ...]
) -> UnitInstance:
    for grant in keyword_grants(sheet, selected):
        unit = grant_unit_keywords(unit, keywords=(grant.granted,), source_id=grant.source_id)
    return unit
