"""W3 — basket comparison. Pure functions, no I/O, so the invariants are unit-tested.

B1 — only products found in *every* selected branch are summed; the rest are listed separately.
B2 — every line is unit price × quantity.
B3 — the same barcode appears once; quantities are summed.
B4 — every price carries its update date and age.
"""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.models.schemas import BasketItem, BranchPrice, BranchTotal, CompareRow

CENT = Decimal("0.01")


def merge_duplicates(items: list[BasketItem]) -> list[BasketItem]:
    """B3 — keep first-seen order, sum quantities of repeated barcodes."""
    merged: OrderedDict[str, float] = OrderedDict()
    for it in items:
        merged[it.itemcode] = merged.get(it.itemcode, 0.0) + it.qty
    return [BasketItem.model_construct(itemcode=c, qty=q) for c, q in merged.items()]


def line_total(unit_price: Decimal, qty: float) -> Decimal:
    """B2. Decimal(str(qty)) avoids float artifacts (0.1 × 3 ≠ 0.3)."""
    return (unit_price * Decimal(str(qty))).quantize(CENT, rounding=ROUND_HALF_UP)


def build_comparison(items: list[BasketItem], branch_ids: list[str], rows: list[dict],
                     *, now: datetime | None = None
                     ) -> tuple[list[CompareRow], list[CompareRow], list[BranchTotal], str | None]:
    """Return (comparable, not_comparable, totals, cheapest_branch_id).

    `rows` are price rows for the basket's barcodes, possibly from other branches too
    (used only to name products that none of the selected branches carry).
    """
    now = now or datetime.now(timezone.utc)
    items = merge_duplicates(items)
    selected = set(branch_ids)

    by_item: dict[str, dict[str, dict]] = {}
    any_name: dict[str, str] = {}
    for r in rows:
        any_name.setdefault(r["itemcode"], r["item_name"])
        if r["branch_id"] in selected:
            by_item.setdefault(r["itemcode"], {})[r["branch_id"]] = r

    comparable: list[CompareRow] = []
    not_comparable: list[CompareRow] = []
    totals = {b: Decimal("0.00") for b in branch_ids}

    for it in items:
        found = by_item.get(it.itemcode, {})
        prices = [
            BranchPrice(
                branch_id=b,
                unit_price=found[b]["price"],
                line_total=line_total(found[b]["price"], it.qty),
                price_update_date=found[b]["price_update_date"],
                price_age_days=max(0, (now - found[b]["price_update_date"]).days),
            )
            for b in branch_ids if b in found
        ]
        missing = [b for b in branch_ids if b not in found]
        name = next((found[b]["item_name"] for b in branch_ids if b in found),
                    any_name.get(it.itemcode, it.itemcode))
        row = CompareRow(itemcode=it.itemcode, name=name, qty=it.qty,
                         prices=prices, missing_branch_ids=missing)
        if missing:
            not_comparable.append(row)
        else:
            comparable.append(row)
            for p in prices:
                totals[p.branch_id] += p.line_total

    if not comparable:                       # W11 — no totals at all
        return comparable, not_comparable, [], None
    total_rows = [BranchTotal(branch_id=b, total=totals[b]) for b in branch_ids]
    cheapest = min(total_rows, key=lambda t: t.total).branch_id
    return comparable, not_comparable, total_rows, cheapest
