import { describe, expect, it } from "vitest";
import type { Branch, CompareResponse, CompareRow } from "../types/api";
import {
  agorot,
  bestBranchesToDrop,
  cheapestInRow,
  formatAge,
  formatShekel,
  groupByChain,
  rankTotals,
  savings,
} from "./compare";

const branch = (id: string, chain: string): Branch => ({
  branch_id: id,
  chain,
  chain_name: chain,
  store_id: 1,
  name: id,
  address: null,
  item_count: 100,
});
const A = branch("shufersal-1", "shufersal");
const B = branch("rami_levy-1", "rami_levy");
const C = branch("yohananof-1", "yohananof");

const row = (prices: [string, string][], missing: string[] = []): CompareRow => ({
  itemcode: "7290000000001",
  name: "x",
  qty: 1,
  prices: prices.map(([branch_id, line_total]) => ({
    branch_id,
    unit_price: line_total,
    line_total,
    price_update_date: "2026-11-01T00:00:00Z",
    price_age_days: 11,
  })),
  missing_branch_ids: missing,
});

const response = (totals: [string, string][], extra: Partial<CompareResponse> = {}): CompareResponse => ({
  branches: [A, B, C],
  comparable: [],
  not_comparable: [],
  totals: totals.map(([branch_id, total]) => ({ branch_id, total })),
  cheapest_branch_id: null,
  freshness: { status: "ok", last_update: null, last_pipeline_run: null, age_days: 1, message: null },
  ...extra,
});

describe("rankTotals / savings", () => {
  it("sorts cheapest first with the difference from it", () => {
    const r = rankTotals(response([[A.branch_id, "120.50"], [B.branch_id, "100.00"], [C.branch_id, "110.00"]]));
    expect(r.map((x) => x.branch.branch_id)).toEqual([B.branch_id, C.branch_id, A.branch_id]);
    expect(r.map((x) => x.diff)).toEqual([0, 1000, 2050]);
    expect(r[2]!.diffPct).toBeCloseTo(20.5);
    expect(savings(r)).toEqual({ amount: 2050, pct: expect.closeTo((2050 / 12050) * 100) });
  });

  it("ties share a rank and there are no savings when all are equal", () => {
    const r = rankTotals(response([[A.branch_id, "50.00"], [B.branch_id, "50.00"]]));
    expect(r.map((x) => x.rank)).toEqual([1, 1]);
    expect(savings(r)).toBeNull();
  });

  it("nothing comparable → no ranking (W11)", () => {
    expect(rankTotals(response([]))).toEqual([]);
    expect(savings([])).toBeNull();
  });

  it("avoids float rounding", () => {
    expect(agorot("0.29") + agorot("0.01")).toBe(30);
    expect(formatShekel(agorot("16.90") * 3)).toBe("₪50.70");
  });
});

describe("cheapestInRow", () => {
  it("marks the lowest line total, including ties", () => {
    expect(cheapestInRow(row([[A.branch_id, "5.90"], [B.branch_id, "4.90"], [C.branch_id, "4.90"]])))
      .toEqual(new Set([B.branch_id, C.branch_id]));
  });
  it("marks nothing when every branch charges the same", () => {
    expect(cheapestInRow(row([[A.branch_id, "5.90"], [B.branch_id, "5.90"]])).size).toBe(0);
  });
});

describe("formatAge (B4)", () => {
  it.each([
    [0, "עודכן היום"],
    [1, "עודכן אתמול"],
    [12, "עודכן לפני 12 ימים"],
    [45, "עודכן לפני חודש"],
    [200, "עודכן לפני 6 חודשים"],
    [400, "עודכן לפני יותר משנה"],
    [800, "עודכן לפני 2 שנים"],
  ])("%i days → %s", (days, text) => {
    expect(formatAge(days)).toBe(text);
  });
});

describe("branch helpers", () => {
  it("groups by chain in order", () => {
    const g = groupByChain([A, B, branch("shufersal-2", "shufersal")]);
    expect(g.map((x) => [x.chain, x.branches.length])).toEqual([["shufersal", 2], ["rami_levy", 1]]);
  });

  it("suggests dropping a whole chain when every branch of it lacks the item", () => {
    const A2 = branch("shufersal-2", "shufersal");
    const res = response([], {
      branches: [A, A2, B, C],
      not_comparable: [row([], [A.branch_id, A2.branch_id])],
    });
    // Dropping only one Shufersal branch would change nothing.
    expect(bestBranchesToDrop(res)).toEqual({ branchIds: [A2.branch_id, A.branch_id].sort(), label: "shufersal", unblocks: 1 });
  });

  it("prefers the set that unblocks the most items, then the smaller set", () => {
    const res = response([], {
      branches: [A, B, C, branch("x-1", "x")],
      not_comparable: [
        row([], [C.branch_id]),
        row([], [C.branch_id]),
        row([], [A.branch_id, C.branch_id]),   // dropping A+C unblocks all 3
      ],
    });
    const s = bestBranchesToDrop(res)!;
    expect(s.unblocks).toBe(3);
    expect(s.branchIds).toEqual([A.branch_id, C.branch_id].sort());
  });

  it("never suggests leaving fewer than two branches", () => {
    const res = response([], { branches: [A, B], not_comparable: [row([], [A.branch_id])] });
    expect(bestBranchesToDrop(res)).toBeNull();
    expect(bestBranchesToDrop(response([]))).toBeNull();
  });
});
