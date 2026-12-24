"""December v1008 opt-in Stratagem evidence, separate from the faction pack inventory."""

from typing import TypedDict

from warhammer40k_core.engine.faction_content.warhammer_40000_11th.target_profile_v1008 import (
    contributions_for_catalog,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.target_profile_v1008 import (
    profiles,
    stock_control,
)


class Response(TypedDict):
    owner: str
    detachment_id: str
    detachment: str
    name: str
    source_id: str
    stratagem_id: str
    cp: int
    timing: list[str]
    characteristic: str
    inherited_views: list[str]
    load_status: str
    semantic_status: str
    inherited_evidence: str
    test: str


def responses() -> list[Response]:
    catalog, _, _ = stock_control()
    names = {row.detachment_id: row.name for row in catalog.detachments}
    result: list[Response] = []
    for p in sorted(profiles(), key=lambda p: (p.owner, p.detachment)):
        (binding,) = contributions_for_catalog(catalog, (p.detachment,))
        cards = [record.definition for record in binding.stratagem_records]
        if len(cards) != len(p.card.timing_tags) or any(
            card.source_id != p.card.source_id or card.stratagem_id != p.card.stratagem_id
            for card in cards
        ):
            raise ValueError(f"Stock response identity drifted for {p.parent}.")
        result.append(
            Response(
                owner=p.owner,
                detachment_id=p.detachment,
                detachment=names[p.detachment]
                .title()
                .replace(" Of ", " of ")
                .replace(" The ", " the ")
                .replace("'S ", "'s "),
                name=p.name,
                source_id=p.card.source_id,
                stratagem_id=p.card.stratagem_id,
                cp=p.cost,
                timing=list(p.card.timing_tags),
                characteristic="Damage" if p.damage else "AP",
                inherited_views=sorted(set(p.views) - {p.owner}),
                load_status="supported",
                semantic_status="implemented",
                inherited_evidence="binding_only",
                test="tests/rules/section15/test_december_target_profile.py::test_stock_response"
                f"[{p.detachment}]",
            )
        )
    return result


def view_rows(view: str) -> list[tuple[str, str, str]]:
    return [
        (r["detachment"], r["name"], "Supported" if view == r["owner"] else "Partial")
        for r in responses()
        if view == r["owner"] or view in r["inherited_views"]
    ]


def source_notes(view: str) -> list[str]:
    selected = [r for r in responses() if view == r["owner"] or view in r["inherited_views"]]
    if not selected:
        return []
    result = [
        "The December v1008 Stratagems below supplement the pack inventory. "
        "Supported responses were tested on priced stock rosters with provisional geometry. "
        "Partial inherited entries share the parent card and have routing checks only. "
        "Neither rating certifies a complete detachment or army.",
        "",
    ]
    for r in selected:
        result.append(
            f"- {r['detachment']} · **{r['name']}** ({r['cp']} CP) · "
            f"[{r['owner']}](../ABILITY_SUPPORT_MATRIX_V2.md#december-target-responses) "
            f"· `{r['source_id']}`"
        )
    if view == "tyranids":
        result.append("Subdermal Cysts replaces Massive Impact. Use the WHEN clause.")
    if view == "drukhari":
        result.append("Sacrificial Sloughskin replaces Salting the Wound. Use the WHEN clause.")
    if view == "adeptus-mechanicus":
        result.append(
            "Scriptural Prognosis follows the WHEN clause per Rule 15.01, despite Any Phase."
        )
    if view == "adeptus-custodes":
        result.append("Anathema Psykana displays these same three cards. Only routing was checked.")
    return result


def matrix(rows: list[Response]) -> list[str]:
    views = sum(1 + len(r["inherited_views"]) for r in rows)
    return [
        "",
        "## December target responses",
        "",
        f"The v1008 opt-in covers **{len(rows)} owner cards** in {views} displayed contexts. "
        "Each owner has a strict December roster test covering payment, attack modifiers, "
        "expiry, restore and replay. Inherited views share that identity and have partial "
        "coverage limited to routing. Full armies remain unverified. These counts are "
        "separate from the pack totals.",
        "",
        "[Native controls](../tests/rules/section15/test_december_target_profile.py) · "
        "[Card provenance](../src/warhammer40k_core/rules/source_packages/"
        "warhammer_40000_11th/december_2026/target-profile.json)",
        "",
        "| Owner | Detachment | Stratagem | CP | Modifier | Inherited views | Source ID |",
        "| --- | --- | --- | ---: | --- | --- | --- |",
        *(
            f"| {r['owner']} | {r['detachment']} | {r['name']} | {r['cp']} | "
            f"{r['characteristic']} | {', '.join(r['inherited_views']) or '—'} | "
            f"`{r['source_id']}` |"
            for r in rows
        ),
    ]
