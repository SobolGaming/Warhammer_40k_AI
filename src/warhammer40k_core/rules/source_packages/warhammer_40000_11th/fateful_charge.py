"""December Fateful Performance charge grant, pinned to the audited occurrence."""

import hashlib
import json
from functools import cache

from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)


@cache
def charge_rule() -> RuleIR:
    raw = package_artifact_bytes(
        __name__.rpartition(".")[0], "december_2026/fateful-performance-charge.json"
    )
    if (
        hashlib.sha256(raw).hexdigest()
        != "bc8c9056ff7d61739226592d64b032999612f1cb0713973f9821c54fd869b1f0"
    ):
        raise SourcePackageArtifactError("Fateful Performance charge source drifted.")
    rule = RuleIR.from_payload(json.loads(raw)["rule_ir"])
    if (
        not rule.is_supported
        or len(rule.clauses) != 1
        or rule.ir_hash() != "b0bc8c5ed8134b277d23b3e0b2c4849ca3b0c409e77bcf0698198a191a571567"
    ):
        raise SourcePackageArtifactError("Fateful Performance charge clause drifted.")
    return rule
