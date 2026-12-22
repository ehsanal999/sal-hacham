import { useEffect, useState } from "react";
import { ApiError, compareBasket, getBranches, isAbort } from "../api/client";
import type { BasketRow } from "../state/basket";
import type { Branch, CompareResponse } from "../types/api";
import { BranchPicker, MIN_BRANCHES } from "./BranchPicker";
import { CompareResults } from "./CompareResults";

type Phase =
  | { kind: "loadingBranches" }
  | { kind: "pick" }
  | { kind: "comparing" }
  | { kind: "results"; result: CompareResponse }
  | { kind: "error"; message: string; stale: boolean; retry: () => void };

interface Props {
  basket: BasketRow[];
  /** Null until the user changes it: then every pinned branch is selected. */
  selected: string[] | null;
  onSelect: (ids: string[]) => void;
  onBack: () => void;
}

/** W3 — pick branches, POST /api/compare, show the results. */
export function CompareScreen({ basket, selected, onSelect, onBack }: Props) {
  const [branches, setBranches] = useState<Branch[]>([]);
  const [phase, setPhase] = useState<Phase>({ kind: "loadingBranches" });
  const ids = selected ?? branches.map((b) => b.branch_id);

  function loadBranches(signal?: AbortSignal) {
    setPhase({ kind: "loadingBranches" });
    getBranches(signal)
      .then((res) => {
        setBranches(res.branches);
        setPhase({ kind: "pick" });
      })
      .catch((e: unknown) => {
        if (isAbort(e)) return;
        setPhase({ kind: "error", message: errorText(e), stale: false, retry: () => loadBranches() });
      });
  }

  useEffect(() => {
    const controller = new AbortController();
    loadBranches(controller.signal);
    return () => controller.abort();
  }, []);

  async function compare(branchIds: string[]) {
    setPhase({ kind: "comparing" });
    window.scrollTo({ top: 0 });
    try {
      const result = await compareBasket(basket.map((r) => ({ itemcode: r.itemcode, qty: r.qty })), branchIds);
      setPhase({ kind: "results", result });
    } catch (e) {
      const stale = e instanceof ApiError && e.code === "data_stale";
      setPhase({ kind: "error", message: errorText(e), stale, retry: () => compare(branchIds) });
    }
  }

  function dropBranches(drop: string[]) {
    const next = ids.filter((x) => !drop.includes(x));
    onSelect(next);
    if (next.length >= MIN_BRANCHES) void compare(next);
  }

  return (
    <section className="screen" aria-labelledby="compare-title">
      <div className="screen-head">
        <h1 id="compare-title" className="screen-title">השוואת מחירים</h1>
        <div className="head-links">
          {phase.kind === "results" && (
            <button type="button" className="link-button" onClick={() => setPhase({ kind: "pick" })}>שינוי סניפים</button>
          )}
          <button type="button" className="link-button" onClick={onBack}>← עריכת הסל</button>
        </div>
      </div>

      {phase.kind === "loadingBranches" && <Loading text="טוענים את רשימת הסניפים…" />}
      {phase.kind === "comparing" && <Loading text={`משווים ${basket.length} מוצרים ב-${ids.length} סניפים…`} />}

      {phase.kind === "pick" && (
        <BranchPicker
          branches={branches}
          selected={ids}
          onChange={onSelect}
          onCompare={() => compare(ids)}
          basketSize={basket.length}
        />
      )}

      {phase.kind === "results" && (
        <CompareResults result={phase.result} onEditBranches={() => setPhase({ kind: "pick" })} onDropBranches={dropBranches} />
      )}

      {phase.kind === "error" && (
        <div className={phase.stale ? "notice notice--warning" : "notice notice--error"} role="alert">
          <span>{phase.message}</span>
          {!phase.stale && (
            <button type="button" className="button button--small" onClick={phase.retry}>לנסות שוב</button>
          )}
        </div>
      )}
    </section>
  );
}

function Loading({ text }: { text: string }) {
  return (
    <div className="progress progress--page" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{text}</span>
    </div>
  );
}

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : "אירעה שגיאה. נסו שוב.";
}
