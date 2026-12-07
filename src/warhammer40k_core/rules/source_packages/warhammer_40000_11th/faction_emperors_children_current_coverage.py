"""Current Mercurial Host and Coterie coverage over the retained July inventory."""

from dataclasses import replace

from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_generic_ir_support_2026_27 as generic_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_mercurial_host_ir_support_2026_27 as mercurial_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_stratagem_activation_2026_27 as activation,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_subrules_2026_27,
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_coverage_2026_27 import (
    Phase17ECoverageKind,
    Phase17ECoverageRow,
    Phase17ECoverageStatus,
    Phase17EFactionCoverageError,
)

FACTION_ID = "emperors-children"
MERCURIAL_HOST_ID = "mercurial-host"
COTERIE_ID = "coterie-of-the-conceited"
DETACHMENT_IDS = frozenset((MERCURIAL_HOST_ID, COTERIE_ID))
_ARMOUR_ID = "000010015007"
_PLEDGE_RUNTIME_ID = "warhammer_40000_11th:emperors_children:coterie:pledges"
_RULE_NAMES = {
    MERCURIAL_HOST_ID: "Quicksilver Grace",
    COTERIE_ID: "Pledges to the Dark Prince",
}

# The activation records are keyed by source card and window. Multiple records can
# execute one card while the coverage row keeps its retained source identity.
_STRATAGEM_WINDOWS = {
    "000009999002": ("fight",),
    "000009999003": ("fight",),
    "000009999004": ("movement:during_phase", "movement:start_phase"),
    "000009999005": ("movement",),
    "000009999006": ("shooting",),
    "000009999007": ("fight",),
    "000010015002": ("any:attack_allocated", "any:mortal_wound_allocated"),
    "000010015003": ("command",),
    "000010015004": ("fight",),
    "000010015005": ("fight",),
    "000010015006": ("fight", "shooting"),
    _ARMOUR_ID: ("fight", "shooting"),
}
_PLEDGE_ENHANCEMENT_EFFECTS = {
    "000010014002": ("phase-end",),
    "000010014003": ("leadership", "objective-control"),
    "000010014004": ("mortal-wounds", "shooting-start"),
    "000010014005": (),
}


def promote_emperors_children_rows(
    rows: tuple[Phase17ECoverageRow, ...],
) -> tuple[Phase17ECoverageRow, ...]:
    points = {
        record.detachment_id: record
        for record in mfm_2026_10.faction_record(FACTION_ID).detachments
        if record.detachment_id in DETACHMENT_IDS
    }
    promoted: list[Phase17ECoverageRow] = []
    for row in rows:
        detachment_id = row.detachment_id
        if (
            row.faction_id == FACTION_ID
            and detachment_id is not None
            and detachment_id in DETACHMENT_IDS
        ):
            detachment = points[detachment_id]
            row = _promote_row(
                replace(
                    row,
                    detachment_point_cost=detachment.detachment_point_cost,
                    force_disposition_id=detachment.force_disposition_id,
                ),
                detachment_id=detachment.detachment_id,
            )
        promoted.append(row)
    return tuple(promoted)


def _promote_row(row: Phase17ECoverageRow, *, detachment_id: str) -> Phase17ECoverageRow:
    match row.coverage_kind:
        case Phase17ECoverageKind.DETACHMENT_RULE:
            rule = replace(row, rule_name=_RULE_NAMES[detachment_id])
            if detachment_id == MERCURIAL_HOST_ID:
                return rule
            return _native(
                rule,
                tuple(
                    f"{_PLEDGE_RUNTIME_ID}:{effect}"
                    for effect in (
                        "end-round",
                        "melee-abilities",
                        "penalty",
                        "reroll-ones",
                        "start",
                    )
                ),
            )
        case Phase17ECoverageKind.DETACHMENT_ENHANCEMENT:
            return _promote_enhancement(row, detachment_id=detachment_id)
        case Phase17ECoverageKind.DETACHMENT_STRATAGEM:
            assert row.rule_id is not None
            prefix = f"{activation.SOURCE_PACKAGE_ID}:phase17s:stratagem:{FACTION_ID}"
            consumers = tuple(
                f"{prefix}:{detachment_id}:{row.rule_id}:phase:{window}"
                for window in _STRATAGEM_WINDOWS[row.rule_id]
            )
            if row.rule_id == _ARMOUR_ID:
                return replace(row, runtime_consumer_ids=consumers)
            return _native(row, consumers)
        case _:
            raise Phase17EFactionCoverageError("Unexpected Emperor's Children detachment row.")


def _promote_enhancement(row: Phase17ECoverageRow, *, detachment_id: str) -> Phase17ECoverageRow:
    if detachment_id == MERCURIAL_HOST_ID:
        if row.rule_id == mercurial_ir.TACTICAL_PERFECTION_ID:
            effect_id = (
                f"{mercurial_ir.SOURCE_PACKAGE_ID}:"
                f"{mercurial_ir.TACTICAL_PERFECTION_SOURCE_ROW_ID}:redeploy"
            )
            return _native(row, (effect_id,))
        return replace(
            row,
            rule_ir_hash=generic_ir.generic_rule_ir_hash_by_coverage_descriptor_id(
                row.descriptor_id
            ),
        )

    assert row.rule_id is not None
    source_id = (
        f"{faction_subrules_2026_27.SOURCE_PACKAGE_ID}:enhancement:"
        f"{FACTION_ID}:{detachment_id}:{row.rule_id}"
    )
    effects = _PLEDGE_ENHANCEMENT_EFFECTS[row.rule_id]
    return _native(row, tuple(f"{source_id}:{effect}" for effect in effects) or (source_id,))


def _native(row: Phase17ECoverageRow, consumers: tuple[str, ...]) -> Phase17ECoverageRow:
    return replace(
        row,
        status=Phase17ECoverageStatus.NATIVE_RUNTIME_BOUND,
        runtime_support_status=faction_subrules_2026_27.SourceSubruleRuntimeStatus.ENGINE_CONSUMED,
        runtime_consumer_ids=consumers,
        handler_id=None,
        rule_ir_hash=None,
    )
