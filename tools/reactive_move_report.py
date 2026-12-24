"""December paid movement evidence, independent of the historical pack totals."""

from typing import TypedDict

from warhammer40k_core.rules.source_packages.warhammer_40000_11th.reactive_move_v1008 import (
    profiles,
)


class Response(TypedDict):
    owner: str
    detachment: str
    name: str
    source_id: str
    stratagem_id: str
    inherited_views: list[str]
    trigger: str
    distance: str
    cp: int
    load_status: str
    semantic_status: str
    evidence: str


def responses() -> list[Response]:
    return [
        Response(
            owner=p.owner,
            detachment=p.detachment,
            name=p.name,
            source_id=p.card.source_id,
            stratagem_id=p.card.stratagem_id,
            inherited_views=sorted(set(p.views) - {p.owner}),
            trigger={
                "nearby": "Enemy ends move within 8″",
                "fall_back": "Previously engaged enemy ends Fall Back",
                "shot": "Targeting enemy finishes Shooting",
                "phase_end": "End of Movement after opening engagement",
            }[p.trigger],
            distance={"d6": "D6″", "fixed6": "6″", "d3_plus_3": "D3+3″"}[p.distance],
            cp=p.cost,
            load_status="supported",
            semantic_status="implemented",
            evidence="Stock" if p.trigger in {"nearby", "phase_end", "fall_back"} else "Component",
        )
        for p in sorted(profiles(), key=lambda p: p.parent)
    ]


def selected(view: str) -> list[Response]:
    return [r for r in responses() if view == r["owner"] or view in r["inherited_views"]]


def view_rows(view: str) -> list[tuple[str, str, str]]:
    return [
        (
            r["detachment"]
            .replace("-", " ")
            .title()
            .replace(" Of ", " of ")
            .replace(" The ", " the "),
            r["name"],
            "Partial",
        )
        for r in selected(view)
    ]


def source_notes(view: str) -> list[str]:
    rows = selected(view)
    if not rows:
        return []
    return [
        "",
        "December v1008 paid Normal moves have partial verification. "
        "See [movement matrix](../ABILITY_SUPPORT_MATRIX_V2.md#december-reactive-normal-moves).",
        "",
        *(
            f"- {r['name']} · {r['evidence'] if view == r['owner'] else 'Inherited routing'} · "
            f"`{r['source_id']}`"
            for r in rows
        ),
    ]


def matrix(rows: list[Response]) -> list[str]:
    return [
        "",
        "## December reactive Normal moves",
        "",
        "These 12 optional owner cards cover 25 displayed views. Each costs 1 CP and requires "
        "an unengaged target in the opponent's indicated phase. Stock means a priced December "
        "roster with provisional geometry. Component tests use the same engine decisions with "
        "controlled geometry. Sammael still needs the FRAME body shape, position over the "
        "base and underside clearance. Inherited views have routing checks only. These local "
        "checks do not establish independent review, merge status or complete army support.",
        "",
        "[Card provenance](../src/warhammer40k_core/rules/source_packages/"
        "warhammer_40000_11th/december_2026/reactive-move.json) · "
        "[Native controls](../tests/rules/section15/)",
        "",
        "| Owner | Detachment | Stratagem | Trigger | Up to | Evidence | Views | Source ID |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        *(
            f"| {r['owner']} | {r['detachment']} | {r['name']} | {r['trigger']} | "
            f"{r['distance']} | {r['evidence']} | {', '.join(r['inherited_views']) or '—'} | "
            f"`{r['source_id']}` |"
            for r in rows
        ),
    ]
