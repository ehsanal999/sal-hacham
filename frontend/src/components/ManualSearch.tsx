import { useState } from "react";
import { useProductSearch } from "../hooks/useProductSearch";
import type { ProductSuggestion } from "../types/api";
import { ProductOption } from "./ProductOption";

interface Props {
  disabled: boolean;
  onAdd: (p: ProductSuggestion) => void;
}

/** W4 — build the basket without the LLM. Always available, also as the fallback. */
export function ManualSearch({ disabled, onAdd }: Props) {
  const [query, setQuery] = useState("");
  const [lastAdded, setLastAdded] = useState<string | null>(null);
  const { results, loading, error, query: shownQuery } = useProductSearch(query);
  const settled = !loading && shownQuery === query.trim().replace(/\s+/g, " ");

  return (
    <section className="card manual" aria-labelledby="manual-title">
      <h2 id="manual-title" className="card-title">הוספת מוצר</h2>
      <label className="search-field">
        <span className="visually-hidden">חיפוש מוצר להוספה</span>
        <input
          type="search"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setLastAdded(null);
          }}
          placeholder="למשל: במבה, קוקה קולה, ברקוד"
          maxLength={100}
          disabled={disabled}
          enterKeyHint="search"
        />
        {loading && <span className="spinner spinner--small" aria-hidden="true" />}
      </label>
      {disabled && <p className="hint">הגעתם למספר המוצרים המרבי בסל (50).</p>}

      <div aria-live="polite">
        {lastAdded && <p className="success">נוסף לסל: {lastAdded}</p>}
        {error && <p className="inline-error">{error}</p>}
        {settled && !error && results.length === 0 && query.trim().length >= 2 && (
          <p className="empty">לא נמצאו מוצרים.</p>
        )}
      </div>

      {results.length > 0 && !disabled && (
        <ul className="options">
          {results.map((p) => (
            <ProductOption
              key={p.itemcode}
              product={p}
              actionLabel="הוספה"
              onPick={() => {
                onAdd(p);
                setLastAdded(p.name);
                setQuery("");
              }}
            />
          ))}
        </ul>
      )}
    </section>
  );
}
