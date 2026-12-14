"""Shadow Legion Penumbral Puppetry, December faction pack v1.3 pp. 1 and 5."""

from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_rule_execution import default_faction_rule_ir_resolver
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.rule_ir import RuleIR

RULES_OVERLAY_ID = "candidate:40k-app:v1008:shadow-legion"
SOURCE_ID = "faction-app:chaos-daemons:detachment:shadow-legion:penumbral-puppetry:v1008"
COVERAGE_ID = "phase17e:chaos-daemons:shadow-legion:rule"
_PREDECESSOR_HASH = "c1b6d002f3d138a539fa515c4d97a3f5c9e2767a85f3ce8be8413238b907365a"
_OLD_RANGED_CLAUSE_ID = (
    f"gw-11e-phase17e-faction-coverage-2026-27:{COVERAGE_ID}:source-text:effect:002"
)
_EFFECT_KIND = "penumbral_puppetry_v1008"
_KEYWORDS = frozenset(("SHADOW LEGION", "TZEENTCH"))


def applies(
    *,
    source_package_id: str,
    selected_detachment_ids: tuple[str, ...],
    rules_overlay_ids: tuple[str, ...],
) -> bool:
    """Keep the explicit overlay reproducible on earlier roster packages."""
    if RULES_OVERLAY_ID in rules_overlay_ids:
        return True
    if "shadow-legion" not in selected_detachment_ids:
        return False
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

    return (
        source_package_id
        == mfm_2026_12.faction_package().source_catalog.package_id.stable_identity()
    )


def resolve_rule_ir(coverage_descriptor_id: str) -> RuleIR:
    rule = default_faction_rule_ir_resolver(coverage_descriptor_id)
    if coverage_descriptor_id != COVERAGE_ID:
        return rule
    if rule.ir_hash() != _PREDECESSOR_HASH:
        raise GameLifecycleError("Penumbral Puppetry v1008 predecessor RuleIR drifted.")
    return replace(
        rule,
        clauses=tuple(
            clause for clause in rule.clauses if clause.clause_id != _OLD_RANGED_CLAUSE_ID
        ),
    )


def runtime_contribution() -> RuntimeContentContribution:
    from ...selected_shooter_stealth import SelectedShooterStealth

    return SelectedShooterStealth(
        source_id=SOURCE_ID,
        effect_kind=_EFFECT_KIND,
        target_keywords=_KEYWORDS,
        detachment_id="shadow-legion",
        aura_radius=None,
        opponent_shooting_phase_only=True,
    ).contribution(RULES_OVERLAY_ID)
