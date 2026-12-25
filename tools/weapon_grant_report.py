"""Report December selected-unit grants independently of historical pack totals."""

from typing import TypedDict

from warhammer40k_core.rules.source_packages.warhammer_40000_11th.weapon_grants_v1008 import (
    grants,
)


class GrantRow(TypedDict):
    owner: str
    detachment_id: str
    detachment: str
    name: str
    source_id: str
    stratagem_id: str
    cp: int
    timing: list[str]
    effect: str
    target: str
    when: str
    inherited_views: list[str]
    load_status: str
    semantic_status: str
    inherited_evidence: str
    tests: list[str]


def rows() -> list[GrantRow]:
    return [
        GrantRow(
            owner=p.owner,
            detachment_id=p.detachment,
            detachment=p.label,
            name=p.name,
            source_id=p.card.source_id,
            stratagem_id=p.card.stratagem_id,
            cp=p.cost,
            timing=list(p.phases),
            effect=p.effect,
            target=p.target,
            when=p.when,
            inherited_views=sorted(set(p.views) - {p.owner}),
            load_status="supported",
            semantic_status="implemented",
            inherited_evidence="binding_only",
            tests=[
                "tests/rules/section15/test_december_weapon_grants.py::test_stock_grant"
                f"[{p.detachment}-{tag}]"
                for tag in p.phases
            ],
        )
        for p in sorted(grants(), key=lambda g: (g.owner, g.detachment))
    ]


def view_rows(view: str) -> list[tuple[str, str, str]]:
    return [
        (r["detachment"], r["name"], "Supported" if r["owner"] == view else "Partial")
        for r in rows()
        if view == r["owner"] or view in r["inherited_views"]
    ]


def source_notes(view: str) -> list[str]:
    selected = [r for r in rows() if view == r["owner"] or view in r["inherited_views"]]
    if not selected:
        return []
    notes = [
        "[December v1008 weapon grants](../ABILITY_SUPPORT_MATRIX_V2.md#december-weapon-grants) "
        "use the selected unit window. Owner tests cover priced stock rosters with provisional "
        "geometry. Inherited views have routing checks only.",
        "",
        *(
            f"- {r['detachment']} · **{r['name']}** ({r['cp']} CP) · {r['effect']} "
            f"· `{r['source_id']}`"
            for r in selected
        ),
    ]
    if view == "adeptus-custodes":
        notes.append("Anathema Psykana shares the card. Its routing was checked separately.")
    return notes


def matrix(records: list[GrantRow]) -> list[str]:
    return [
        "",
        "## December weapon grants",
        "",
        "These opt-in v1008 Stratagems use the normal selected-unit decision. "
        "Shooting requires your turn. Fight works on either turn. Grants expire at phase end. "
        "The [stock roster tests](../tests/rules/section15/test_december_weapon_grants.py) "
        "cover payment, decline, attacks, restore and replay for each owner window. "
        "Inherited views have catalog routing checks only. These results are separate "
        "from historical pack totals and do not certify complete armies.",
        "",
        "Advanced Stabilisers allows an unengaged advanced unit to select Assault shooting "
        "after payment. The Pallas control uses a provisional raised hull. "
        "Medusa's Wrath uses the Iron Hands card and Space Marines pricing. "
        "[Source captures](../src/warhammer40k_core/rules/source_packages/"
        "warhammer_40000_11th/december_2026/weapon-grants.json)",
        "",
        "| Owner | Detachment | Stratagem | CP | When | Effect | Inherited views |",
        "| --- | --- | --- | ---: | --- | --- | --- |",
        *(
            f"| {r['owner']} | {r['detachment']} | {r['name']} | {r['cp']} | "
            f"{r['when']} | {r['effect']} | {', '.join(r['inherited_views']) or '—'} |"
            for r in records
        ),
    ]
