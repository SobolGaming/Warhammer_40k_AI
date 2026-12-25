"""Bind the December Secured cards to the reviewed owner spans and all printed routes."""

import json
from hashlib import sha256
from pathlib import Path

from warhammer40k_core.rules.rule_ir import RuleEffectKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.sticky_v1008 import (
    profiles,
)

_AUDIT = Path(__file__).resolve().parents[2] / "data/source_audits/december_v1008"


def test_secured_sources_and_display_routes() -> None:
    manifest = json.loads((_AUDIT / "manifest.json").read_bytes())
    planning = json.loads((_AUDIT / "planning.json").read_bytes())
    holds = json.loads((_AUDIT / "holds.json").read_bytes())
    occurrences = json.loads((_AUDIT / "occurrences.json").read_bytes())
    sections = json.loads((_AUDIT / "sections.json").read_bytes())
    routes = json.loads((_AUDIT / "routes.json").read_bytes())
    (batch,) = (g for g in planning["groups"] if g["batch"] == "Sticky objectives")
    cards = profiles()
    assert batch["rank"] == 4
    assert len(cards) == len({p.card.source_id for p in cards}) == batch["rules"] == 7
    assert {p.key for p in cards} == set(batch["keys"])
    assert sum(len(p.views) for p in cards) == batch["views"] == 31
    for p in cards:
        reviewed = holds[p.key]
        source = reviewed["source"]
        assert reviewed["owner"] == source["route"] == f"{p.owner}/detachments/{p.detachment}"
        assert reviewed["page_sha256"] == p.page_sha256
        assert source["owner_source"] == p.parent
        assert source["exact_reconstruction"]
        assert source["sha256"] == p.sha256 == sha256(reviewed["card"].encode()).hexdigest()
        assert source["range"] == list(p.span)
        assert source["cp"] == p.cost == 1
        assert p.start == (p.when == "Start/end of your Movement phase.")
        if not p.start:
            assert p.when == "End of your Movement phase."
        assert {c[1] for c in p.captures} == set(reviewed["view_ids"])
        for view, key, filename, digest, index, start, end in p.captures:
            occurrence = occurrences[key]
            assert occurrence["span_sha256"] == occurrences[p.key]["span_sha256"]
            path = sections[occurrence["section"]]["route"]
            assert path == f"{view}/detachments/{p.detachment}"
            assert routes[path]["batch_filename"] == filename
            assert manifest["source_sha256"][filename] == digest
            assert routes[path]["card_index"] == index
            assert (occurrence["start_node"], occurrence["end_node_exclusive"]) == (start, end)


def test_reviewed_predicates_reconstruct_each_printed_target() -> None:
    for p in profiles():
        if p.any_of:
            assert not p.faction
            assert not p.required
            tokens = "/".join(p.any_of)
        else:
            tokens = " ".join((*p.faction, *p.required))
        target = f"One friendly {tokens} unit"
        if p.excluded:
            target += f" (excluding {'/'.join(p.excluded)} units)"
        if p.cargo:
            target += " that has an ADEPTUS ASTARTES BATTLELINE unit embarked within it"
        assert f"{target}." == p.target


def test_secured_rules_keep_distinct_owners() -> None:
    for p in profiles():
        rule = p.rule()
        assert rule.source_id == p.card.source_id
        assert rule.normalized_text == p.effect
        (clause,) = rule.clauses
        (effect,) = clause.effects
        assert effect.kind is RuleEffectKind.SET_CONTEXTUAL_STATUS
        assert {param.key: param.value for param in effect.parameters} == {
            "status": "sticky_objective_control",
            "objective_selection": "selected_controlled_objective_marker",
            "sticky_effect_kind": "secured",
        }


def test_secured_evidence_for_owner_and_inherited_views() -> None:
    from tools import sticky_report

    docs = _AUDIT.parents[2] / "docs" / "factions"
    for p in profiles():
        for view in p.views:
            expected = "Supported" if view == p.owner else "Partial"
            assert (p.label, p.name, expected) in sticky_report.view_rows(view)
            if view == "anathema-psykana":
                guide = (docs / "guides" / "adeptus-custodes.md").read_text(encoding="utf-8")
                assert "Anathema Psykana also displays Impenetrable Bastion" in guide
            else:
                guide = (docs / "guides" / f"{view}.md").read_text(encoding="utf-8")
                evidence = (
                    "Stock session"
                    if view == p.owner
                    else f"Inherited from {p.owner} · routing only"
                )
                assert f"| {p.label} | {p.name} | {p.when} | {p.target} | {evidence} |" in guide
            page = docs / f"{view}.md"
            if page.exists():
                assert page.read_text(encoding="utf-8").count(p.card.source_id) == 1
