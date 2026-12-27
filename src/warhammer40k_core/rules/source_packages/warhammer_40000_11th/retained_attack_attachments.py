"""Reviewed attached datasheet grants for the 19.04 lifetime, independent of solo grants."""

from __future__ import annotations

from typing import cast

from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload

from . import chaos_daemons_hellflayers_v1008 as chariots


def reviewed_attachment_grant(
    *,
    leader: tuple[str, tuple[str, ...]],
    bodyguard: tuple[str, tuple[str, ...]],
    rule: RuleIR,
) -> bool:
    if (leader[0], bodyguard[0]) != (chariots.LEADER, chariots.UNIT):
        return False
    (linked, guard), _, _ = chariots.linked_components()
    return (
        leader == (linked.datasheet_id, linked.source_ids)
        and bodyguard == (guard.datasheet_id, guard.source_ids)
        and any(
            ability.source_id == rule.source_id
            and ability.rule_ir_payload is not None
            and RuleIR.from_payload(cast(RuleIRPayload, ability.rule_ir_payload)).ir_hash()
            == rule.ir_hash()
            for ability in linked.abilities
        )
    )
