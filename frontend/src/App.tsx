import { useEffect, useMemo, useReducer, useState } from "react";
import { ApiError, parseList } from "./api/client";
import { BasketSummary } from "./components/BasketSummary";
import { CompareScreen } from "./components/CompareScreen";
import { WakeScreen } from "./components/WakeScreen";
import { useServerWake } from "./hooks/useServerWake";
import type { Freshness } from "./types/api";
import { ItemSelector } from "./components/ItemSelector";
import { Container, Footer, Header, NoticeBar } from "./components/Layout";
import { ListInput } from "./components/ListInput";
import { ManualSearch } from "./components/ManualSearch";
import { MAX_BASKET_ITEMS, buildBasket, initialState, pendingCount, reducer } from "./state/basket";

export default function App() {
  const wake = useServerWake();
  const [state, dispatch] = useReducer(reducer, initialState);
  // Null = the default (every pinned branch). Kept across visits to the compare step.
  const [branchIds, setBranchIds] = useState<string[] | null>(null);
  const basket = useMemo(() => buildBasket(state.items), [state.items]);
  const pending = pendingCount(state.items);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [state.step]);

  async function handleParse() {
    dispatch({ type: "parseStart" });
    try {
      const res = await parseList(state.rawText);
      dispatch(res.items.length ? { type: "parseSuccess", items: res.items } : { type: "parseEmpty" });
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      const manual = err?.suggestsManualSearch ?? false;
      dispatch({
        type: "parseFailed",
        manual,
        notice: {
          tone: manual ? "warning" : "error",
          text: err?.message ?? "אירעה שגיאה. נסו שוב.",
        },
      });
    }
  }

  if (wake.phase === "waking" || wake.phase === "failed") return <WakeScreen wake={wake} />;

  return (
    <div className="app">
      <Header step={state.step} onHome={() => dispatch({ type: "goTo", step: "write" })} />
      <Container>
        {wake.health && <DataNotice freshness={wake.health.freshness} />}
        {state.notice && <NoticeBar notice={state.notice} onDismiss={() => dispatch({ type: "dismissNotice" })} />}

        {state.step === "write" && (
          <ListInput
            text={state.rawText}
            parsing={state.parsing}
            onChange={(text) => dispatch({ type: "setText", text })}
            onSubmit={handleParse}
            onManual={() => dispatch({ type: "goTo", step: "select" })}
          />
        )}

        {state.step === "select" && (
          <section className="screen" aria-labelledby="select-title">
            <div className="screen-head">
              <h1 id="select-title" className="screen-title">בחירת מוצרים</h1>
              <button type="button" className="link-button" onClick={() => dispatch({ type: "goTo", step: "write" })}>
                ← עריכת הרשימה
              </button>
            </div>
            {state.items.some((i) => i.source === "list") && (
              <p className="screen-lead">לכל שורה ברשימה, בחרו את המוצר המדויק. אפשר לשנות את מילת החיפוש.</p>
            )}

            <div className="select-layout">
              <div className="items">
                {state.items.map((item, index) => (
                  <ItemSelector
                    key={item.id}
                    item={item}
                    index={index}
                    onChoose={(product) => dispatch({ type: "choose", id: item.id, product })}
                    onUnchoose={() => dispatch({ type: "unchoose", id: item.id })}
                    onSkip={() => dispatch({ type: "skip", id: item.id })}
                    onRemove={() => dispatch({ type: "remove", id: item.id })}
                    onPackages={(packages) => dispatch({ type: "setPackages", id: item.id, packages })}
                  />
                ))}
                <ManualSearch
                  disabled={state.items.length >= MAX_BASKET_ITEMS}
                  onAdd={(product) => dispatch({ type: "addManual", product })}
                />
              </div>
              <aside className="sidebar">
                <BasketSummary basket={basket} pending={pending} onContinue={() => dispatch({ type: "goTo", step: "compare" })} />
              </aside>
            </div>
          </section>
        )}

        {state.step === "compare" && (
          <CompareScreen
            basket={basket}
            selected={branchIds}
            onSelect={setBranchIds}
            onBack={() => dispatch({ type: "goTo", step: "select" })}
          />
        )}
      </Container>
      <Footer />
    </div>
  );
}

/** Freshness known from /api/health, shown before the user invests time in a list (W6). */
function DataNotice({ freshness }: { freshness: Freshness }) {
  if ((freshness.status !== "warning" && freshness.status !== "blocked") || !freshness.message) return null;
  return (
    <div className={freshness.status === "blocked" ? "notice notice--error" : "notice notice--warning"} role="status">
      <span>{freshness.message}</span>
    </div>
  );
}
