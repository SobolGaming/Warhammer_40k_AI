"""December model-profile links for dependent models and their passenger cost."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

_DIGEST = "2444c8d10a55eff4c7036eba2da3ef3bbd1e5f791a59c762d9ecd145fe8d7eab"


@dataclass(frozen=True, slots=True)
class CompanionRule:
    sheet: str
    owner: str
    principal: str
    linked: frozenset[str]
    rule: str


def _load(data: bytes) -> dict[str, CompanionRule]:
    if hashlib.sha256(data).hexdigest() != _DIGEST:
        raise ValueError("Companion source bundle digest mismatch.")
    doc = json.loads(data)
    if doc["schema"] != 1:
        raise ValueError("Companion source bundle schema mismatch.")
    result: dict[str, CompanionRule] = {}
    for row in doc["rows"]:
        item = CompanionRule(
            row["sheet"], row["owner"], row["principal"], frozenset(row["linked"]), row["rule"]
        )
        if (
            item.sheet in result
            or not item.linked
            or item.principal in item.linked
            or len(row["linked"]) != len(item.linked)
        ):
            raise ValueError("Ambiguous companion model profiles.")
        result[item.sheet] = item
    return result


_RULES = _load(Path(__file__).with_suffix(".json").read_bytes())


def companion_rule(sheet: str, sources: tuple[str, ...]) -> CompanionRule | None:
    rule = _RULES.get(sheet)
    if rule is not None and rule.owner not in sources:
        raise ValueError("Companion datasheet source identity mismatch.")
    return rule
