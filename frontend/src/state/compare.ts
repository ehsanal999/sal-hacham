// Pure helpers for the comparison screen. The server does the arithmetic that matters
// (B1 split, B2 line totals, totals) in Decimal; here we only rank and format it.

import type { Branch, BranchPrice, CompareResponse, CompareRow } from "../types/api";

/** Prices are decimal strings; compare in integer agorot to avoid float ties going wrong. */
export const agorot = (price: string): number => Math.round(Number(price) * 100);

export function formatShekel(agorotValue: number): string {
  return `₪${(agorotValue / 100).toFixed(2)}`;
}

export interface RankedTotal {
  branch: Branch;
  total: number;        // agorot
  diff: number;         // agorot above the cheapest
  diffPct: number;      // % above the cheapest
  rank: number;         // 1 = cheapest (ties share a rank)
}

/** Totals from cheapest to most expensive. Empty when nothing is comparable (W11). */
export function rankTotals(res: CompareResponse): RankedTotal[] {
  const byId = new Map(res.branches.map((b) => [b.branch_id, b]));
  const rows = res.totals
    .map((t) => ({ branch: byId.get(t.branch_id)!, total: agorot(t.total) }))
    .filter((r) => r.branch)
    .sort((a, b) => a.total - b.total || a.branch.chain.localeCompare(b.branch.chain));
  const min = rows[0]?.total ?? 0;
  let rank = 0;
  let prev = -1;
  return rows.map((r, i) => {
    if (r.total !== prev) rank = i + 1;
    prev = r.total;
    return { ...r, diff: r.total - min, diffPct: min ? ((r.total - min) / min) * 100 : 0, rank };
  });
}

/** How much the cheapest selected branch saves over the most expensive one.
 *  The percentage is out of the most expensive total: "X% less than the priciest branch". */
export function savings(ranked: RankedTotal[]): { amount: number; pct: number } | null {
  if (ranked.length < 2) return null;
  const last = ranked[ranked.length - 1]!;
  return last.diff > 0 ? { amount: last.diff, pct: (last.diff / last.total) * 100 } : null;
}

/** Branch ids whose line total is the lowest in this row (several on a tie). */
export function cheapestInRow(row: CompareRow): Set<string> {
  if (row.prices.length < 2) return new Set();
  const min = Math.min(...row.prices.map((p) => agorot(p.line_total)));
  const winners = row.prices.filter((p) => agorot(p.line_total) === min);
  // When every branch charges the same, nobody is "cheapest".
  return winners.length === row.prices.length ? new Set() : new Set(winners.map((p) => p.branch_id));
}

/** B4 — the age of a single price, as information. Old here doesn't mean wrong. */
export function formatAge(days: number): string {
  if (days <= 0) return "עודכן היום";
  if (days === 1) return "עודכן אתמול";
  if (days < 30) return `עודכן לפני ${days} ימים`;
  const months = Math.floor(days / 30);
  if (months < 12) return months === 1 ? "עודכן לפני חודש" : `עודכן לפני ${months} חודשים`;
  const years = Math.floor(days / 365);
  return years <= 1 ? "עודכן לפני יותר משנה" : `עודכן לפני ${years} שנים`;
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("he-IL", { day: "numeric", month: "numeric", year: "numeric" });
}

export function branchLabel(b: Branch): string {
  return b.name ? `${b.chain_name} · ${b.name}` : b.chain_name;
}

export function priceFor(row: CompareRow, branchId: string): BranchPrice | undefined {
  return row.prices.find((p) => p.branch_id === branchId);
}

export interface ChainGroup {
  chain: string;
  chainName: string;
  branches: Branch[];
}

export function groupByChain(branches: Branch[]): ChainGroup[] {
  const groups = new Map<string, ChainGroup>();
  for (const b of branches) {
    const g = groups.get(b.chain) ?? { chain: b.chain, chainName: b.chain_name, branches: [] };
    g.branches.push(b);
    groups.set(b.chain, g);
  }
  return [...groups.values()];
}

export interface DropSuggestion {
  branchIds: string[];
  label: string;      // "שופרסל" when it's a whole chain, else the branch names
  unblocks: number;   // items that would join the compared total
}

/**
 * B1 — which branches to untick so the most missing items become comparable.
 * An item only joins the total once *every* branch it's missing from is dropped, so
 * the suggestion is a set ("בלי שופרסל" when all three Shufersal branches lack eggs),
 * never a single branch that wouldn't change anything.
 */
export function bestBranchesToDrop(res: CompareResponse, minRemaining = 2): DropSuggestion | null {
  const selected = res.branches.map((b) => b.branch_id);
  const candidates = new Map<string, string[]>();
  for (const row of res.not_comparable) {
    const ids = [...row.missing_branch_ids].sort();
    if (ids.length && selected.length - ids.length >= minRemaining) candidates.set(ids.join(","), ids);
  }
  let best: DropSuggestion | null = null;
  for (const ids of candidates.values()) {
    const drop = new Set(ids);
    const unblocks = res.not_comparable.filter((r) => r.missing_branch_ids.every((id) => drop.has(id))).length;
    if (!best || unblocks > best.unblocks || (unblocks === best.unblocks && ids.length < best.branchIds.length)) {
      best = { branchIds: ids, label: dropLabel(res.branches, drop), unblocks };
    }
  }
  return best;
}

function dropLabel(branches: Branch[], drop: Set<string>): string {
  const dropped = branches.filter((b) => drop.has(b.branch_id));
  const chains = [...new Set(dropped.map((b) => b.chain))];
  const wholeChains = chains.every((c) => branches.filter((b) => b.chain === c).every((b) => drop.has(b.branch_id)));
  if (wholeChains) {
    return chains.map((c) => dropped.find((b) => b.chain === c)!.chain_name).join(" ו");
  }
  return dropped.map(branchLabel).join(", ");
}
