"""Report December Secured Stratagems separately from historical pack coverage."""

from typing import TypedDict

from warhammer40k_core.rules.source_packages.warhammer_40000_11th.sticky_v1008 import (
    profiles,
)

_TEST = "tests/rules/section15/test_december_sticky.py"


class Response(TypedDict):
    owner: str
    detachment_id: str
    detachment: str
    name: str
    source_id: str
    stratagem_id: str
    cp: int
    target: str
    when: str
    effect: str
    inherited_views: list[str]
    load_status: str
    semantic_status: str
    inherited_evidence: str
    tests: list[str]


def responses() -> list[Response]:
    return [
        Response(
            owner=p.owner,
            detachment_id=p.detachment,
            detachment=p.label,
            name=p.name,
            source_id=p.card.source_id,
            stratagem_id=p.card.stratagem_id,
            cp=p.cost,
            target=p.target,
            when=p.when,
            effect=p.effect,
            inherited_views=sorted(set(p.views) - {p.owner}),
            load_status="supported",
            semantic_status="implemented",
            inherited_evidence="binding_only",
            tests=[f"{_TEST}::test_native", f"{_TEST}::test_routes"],
        )
        for p in sorted(profiles(), key=lambda p: p.parent)
    ]


def selected(view: str) -> list[Response]:
    return [r for r in responses() if view == r["owner"] or view in r["inherited_views"]]


def view_rows(view: str) -> list[tuple[str, str, str]]:
    return [
        (r["detachment"], r["name"], "Supported" if view == r["owner"] else "Partial")
        for r in selected(view)
    ]


def source_notes(view: str) -> list[str]:
    rows = selected(view)
    if not rows:
        return []
    notes = [
        "",
        "[December v1008 Secured Stratagems](../ABILITY_SUPPORT_MATRIX_V2.md"
        "#december-secured-objectives) let a unit secure one objective it controls. "
        "Owner tests use priced stock rosters with provisional geometry. "
        "Inherited views have routing checks only.",
        "",
        *(
            f"- {r['detachment']} · **{r['name']}** ({r['cp']} CP) · {r['when']} "
            f"{r['target']} · `{r['source_id']}`"
            for r in rows
        ),
    ]
    if view == "adeptus-custodes":
        notes.append("Anathema Psykana inherits Impenetrable Bastion from Adeptus Custodes.")
    return notes


def matrix(records: list[Response]) -> list[str]:
    views = sum(1 + len(r["inherited_views"]) for r in records)
    return [
        "",
        "## December Secured objectives",
        "",
        f"The v1008 opt-in covers **{len(records)} owner cards** in {views} displayed contexts. "
        "Each secures one objective the target unit controls. It stays secured when the unit "
        "leaves, until the opponent has greater control at a phase end. "
        "The Orks card permits either Movement boundary, with one use per phase.",
        "",
        f"[Stock session tests](../{_TEST}) cover payment, decline, restore and replay "
        "for the owners. Inherited views have routing checks only. These results are "
        "separate from historical pack totals and do not certify complete armies. "
        "[Card provenance](../src/warhammer40k_core/rules/source_packages/"
        "warhammer_40000_11th/december_2026/sticky.json)",
        "",
        "| Owner | Detachment | Stratagem | CP | When | Target | Inherited views |",
        "| --- | --- | --- | ---: | --- | --- | --- |",
        *(
            f"| {r['owner']} | {r['detachment']} | {r['name']} | {r['cp']} | "
            f"{r['when']} | {r['target']} | {', '.join(r['inherited_views']) or '—'} |"
            for r in records
        ),
    ]
