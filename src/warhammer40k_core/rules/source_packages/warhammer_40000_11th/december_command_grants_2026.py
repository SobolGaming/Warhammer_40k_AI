"""Exact per-datasheet command grants from the closed v1008 faction handoffs."""

import json
from hashlib import sha256
from importlib.resources import files

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor

EXPECTED_SHA256 = "670d5574371d45d095f17a728ead27ba430e8a78c58e53f4447202a2c53d9652"


def _descriptors() -> tuple[
    tuple[DatasheetAbilityDescriptor, ...], tuple[DatasheetAbilityDescriptor, ...], str
]:
    data = (
        files("warhammer40k_core.rules.source_packages.warhammer_40000_11th")
        .joinpath("december_command_grants_2026.json")
        .read_bytes()
    )
    if sha256(data).hexdigest() != EXPECTED_SHA256:
        raise ValueError("December command source bindings drifted.")
    source = json.loads(data)
    rows = source["grants"].values()
    return (
        tuple(DatasheetAbilityDescriptor.from_payload(row["strategic_commander"]) for row in rows),
        tuple(
            DatasheetAbilityDescriptor.from_payload(row["tactical_leader"])
            for row in (*rows, *source["allied_tactical_leaders"].values())
            if "tactical_leader" in row
        ),
        source["tactical_source_rule_id"],
    )


STRATEGIC_COMMANDER, TACTICAL_LEADER, TACTICAL_SOURCE_RULE_ID = _descriptors()
