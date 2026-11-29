"""Normalize datasheet-only roster restrictions at the source boundary."""

from warhammer40k_core.core.datasheet import (
    MUSTERING_ENHANCEMENT_FORBIDDEN,
    MUSTERING_ENHANCEMENT_RULE_KEY,
    MUSTERING_WARLORD_FORBIDDEN,
    MUSTERING_WARLORD_REQUIRED,
    MUSTERING_WARLORD_RULE_KEY,
    CatalogJsonObject,
)


def datasheet_mustering_payload(normalized_description: str) -> CatalogJsonObject | None:
    text = normalized_description.strip().upper()
    if text == "THIS MODEL CANNOT BE YOUR WARLORD AND CANNOT BE GIVEN ENHANCEMENTS.":
        return {
            MUSTERING_WARLORD_RULE_KEY: MUSTERING_WARLORD_FORBIDDEN,
            MUSTERING_ENHANCEMENT_RULE_KEY: MUSTERING_ENHANCEMENT_FORBIDDEN,
        }
    if text == "THIS MODEL CANNOT BE GIVEN ENHANCEMENTS.":
        return {MUSTERING_ENHANCEMENT_RULE_KEY: MUSTERING_ENHANCEMENT_FORBIDDEN}
    if "CANNOT BE YOUR WARLORD" in text:
        return {MUSTERING_WARLORD_RULE_KEY: MUSTERING_WARLORD_FORBIDDEN}
    if "MUST BE YOUR WARLORD" in text:
        return {MUSTERING_WARLORD_RULE_KEY: MUSTERING_WARLORD_REQUIRED}
    return None
