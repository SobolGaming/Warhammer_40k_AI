"""December v1008 Disciple accounting for an explicitly bound Pact of Blood.

The owner observed the 995-point subtotal with Disciple and the 1,005-point
warning without it in the app on 15 December 2026. The faction pack governs
keyword replacement and attachment. This module does not admit a catalog.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.datasheet_faction_access import ConversionCapDisposition

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_points import MfmEnhancementPointLine, MfmUnitPointLine
    from warhammer40k_core.engine.datasheet_faction_access import DetachmentAllyAccess

_MFM = "gw-11e-mfm-2026-12"
_FACTION = f"{_MFM}:faction:world-eaters"
_DAEMONKIN = f"{_FACTION}:detachment:khorne-daemonkin"
_DISCIPLE = f"{_DAEMONKIN}:enhancement:disciple-of-khorne"
_PACT_PAGE = "v1008:sha256:b0b5e9cd004ed9168f6e8a6784db93d21f744ffe0ae4df0a6eb4d7213870e254"
_LORD_SOURCES = (
    "faction-app:world-eaters:datasheet:lord-on-juggernaut",
    "v1008:sha256:33370c7b6c5f04c0c6bf6d4e424ba97ac259dd4d65e6e4b75d28a841736f0d26",
)


def disciple_cap_disposition(
    access: DetachmentAllyAccess, unit: MfmUnitPointLine, payment: MfmEnhancementPointLine
) -> ConversionCapDisposition:
    """Check roster origin before the effective faction keyword is replaced."""
    if access.conversion is None:
        return ConversionCapDisposition.UNRESOLVED
    enhancement, native = access.conversion
    card = access.detachment
    if (
        access.points_package_id == _MFM
        and access.source_id == _PACT_PAGE
        and access.ally_keyword == "BLOOD LEGIONS"
        and card.faction_id == "world-eaters"
        and card.detachment_id == card.canonical_detachment_id == "khorne-daemonkin"
        and card.source_ids == (_DAEMONKIN,)
        and native.datasheet_id == unit.datasheet_id == "000002625"
        and native.source_ids == _LORD_SOURCES
        and native.keywords.faction_keywords == ("WORLD EATERS",)
        and "LORD ON JUGGERNAUT" in native.keywords.keywords
        and unit.mfm_unit_record_id == "units-lord-on-juggernaut"
        and unit.mfm_unit_id == "lord-on-juggernaut"
        and f"{_FACTION}:unit:units-lord-on-juggernaut" in unit.source_ids
        and unit.model_count == 1
        and unit.base_points == unit.total_points == 105
        and unit.unit_selection_id == payment.target_unit_selection_id
        and enhancement.enhancement_id == payment.enhancement_id == "disciple-of-khorne"
        and enhancement.source_id == payment.source_id == _DISCIPLE
        and enhancement.points == payment.points == 15
    ):
        return ConversionCapDisposition.EXCLUDE_NATIVE_BEARER_AND_ENHANCEMENT
    return ConversionCapDisposition.UNRESOLVED
