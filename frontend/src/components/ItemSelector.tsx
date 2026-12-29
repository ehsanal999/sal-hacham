import { useState } from "react";
import { useProductSearch } from "../hooks/useProductSearch";
import { formatPriceRange, formatRequested, packSize, type ListItem } from "../state/basket";
import type { ProductSuggestion } from "../types/api";
import { ProductImage } from "./ProductImage";
import { ChainCoverage, ProductOption } from "./ProductOption";
import { QuantityStepper } from "./QuantityStepper";

interface Props {
  item: ListItem;
  index: number;
  onChoose: (product: ProductSuggestion) => void;
  onUnchoose: () => void;
  onSkip: () => void;
  onRemove: () => void;
  onPackages: (n: number) => void;
}

/** W2 — one list line: up to 5 suggestions from the DB, the user picks one (or skips). */
export function ItemSelector({ item, index, onChoose, onUnchoose, onSkip, onRemove, onPackages }: Props) {
  const { selection } = item;
  const titleId = `${item.id}-title`;

  return (
    <article className={`item-card item-card--${selection.kind}`} aria-labelledby={titleId}>
      <header className="item-head">
        <span className="item-index" aria-hidden="true">{index + 1}</span>
        <div className="item-heading">
          <h2 id={titleId} className="item-title">{item.name}</h2>
          {item.source === "list" && (
            <span className="item-requested">ביקשתם: {formatRequested(item.requestedQty, item.unit)}</span>
          )}
          {item.typedAs && <span className="item-typed">כתבתם: {item.typedAs}</span>}
        </div>
        <button type="button" className="icon-button" onClick={onRemove} aria-label={`הסרת ${item.name} מהרשימה`}>
          ✕
        </button>
      </header>

      {selection.kind === "chosen" && (
        <div className="chosen">
          <div className="chosen-product">
            <span className="chosen-check" aria-hidden="true">✓</span>
            <ProductImage url={selection.product.image_url} />
            <div>
              <div className="option-name">{selection.product.name}</div>
              <div className="option-meta">
                <span>{formatPriceRange(selection.product.min_price, selection.product.max_price)} ליחידה</span>
                <ChainCoverage count={selection.product.chain_count} />
              </div>
            </div>
          </div>
          <div className="chosen-actions">
            <QuantityStepper value={item.packages} onChange={onPackages} label={`כמות של ${item.name}`} />
            <button type="button" className="link-button" onClick={onUnchoose}>החלפת מוצר</button>
          </div>
          {item.source === "list" && <PackageHint item={item} product={selection.product} />}
        </div>
      )}

      {selection.kind === "skipped" && (
        <div className="skipped">
          <span>המוצר לא ייכלל בסל.</span>
          <button type="button" className="link-button" onClick={onUnchoose}>בחירת מוצר בכל זאת</button>
        </div>
      )}

      {selection.kind === "pending" && <Suggestions initialQuery={item.name} onChoose={onChoose} onSkip={onSkip} />}
    </article>
  );
}

/** Explain when what was asked for and what goes in the basket aren't the same count. */
function PackageHint({ item, product }: { item: ListItem; product: ProductSuggestion }) {
  const asked = formatRequested(item.requestedQty, item.unit);
  if (item.unit !== "יח'") {
    return <p className="hint">ביקשתם {asked} — בדקו את גודל האריזה ועדכנו את מספר היחידות.</p>;
  }
  const pack = packSize(product.name);
  if (pack && item.requestedQty > 1) {
    const packs = item.packages === 1 ? "אריזה אחת" : `${item.packages} אריזות`;
    return (
      <p className="hint">
        ביקשתם {asked}, ובאריזה יש {pack} — לכן נבחרו {packs}. אפשר לשנות.
      </p>
    );
  }
  return null;
}

function Suggestions({ initialQuery, onChoose, onSkip }: {
  initialQuery: string;
  onChoose: (p: ProductSuggestion) => void;
  onSkip: () => void;
}) {
  const [query, setQuery] = useState(initialQuery);
  const { results, loading, error, query: shownQuery } = useProductSearch(query);
  const settled = !loading && shownQuery === query.trim().replace(/\s+/g, " ");

  return (
    <div className="suggestions">
      <label className="search-field">
        <span className="visually-hidden">חיפוש מוצר</span>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="חפשו שם מוצר או מותג"
          maxLength={100}
          enterKeyHint="search"
        />
        {loading && <span className="spinner spinner--small" aria-hidden="true" />}
      </label>

      <div aria-live="polite">
        {error && <p className="inline-error">{error}</p>}
        {settled && !error && results.length === 0 && query.trim().length >= 2 && (
          <p className="empty">לא נמצאו מוצרים. נסו מילה אחרת, למשל רק את סוג המוצר או המותג.</p>
        )}
      </div>

      {results.length > 0 && (
        <ul className="options" aria-busy={loading}>
          {results.map((p) => (
            <ProductOption key={p.itemcode} product={p} actionLabel="בחירה" onPick={() => onChoose(p)} />
          ))}
        </ul>
      )}

      <button type="button" className="link-button link-button--muted" onClick={onSkip}>
        דלגו על המוצר הזה
      </button>
    </div>
  );
}
