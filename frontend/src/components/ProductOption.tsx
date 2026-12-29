import type { ProductSuggestion } from "../types/api";
import { formatPriceRange } from "../state/basket";
import { ProductImage } from "./ProductImage";

export const TOTAL_CHAINS = 3;

/** Coverage matters for B1: a product missing from a chain can't be in the compared total. */
export function ChainCoverage({ count }: { count: number }) {
  const full = count >= TOTAL_CHAINS;
  return (
    <span
      className={full ? "badge badge--ok" : "badge badge--warn"}
      title={full ? undefined : "מוצר שלא נמכר בכל הרשתות לא ייכלל בסכום המושווה"}
    >
      {full ? "בכל 3 הרשתות" : `ב-${count} מתוך ${TOTAL_CHAINS} רשתות`}
    </span>
  );
}

interface Props {
  product: ProductSuggestion;
  selected?: boolean;
  actionLabel: string;
  onPick: () => void;
}

export function ProductOption({ product, selected = false, actionLabel, onPick }: Props) {
  return (
    <li>
      <button
        type="button"
        className={selected ? "option option--selected" : "option"}
        onClick={onPick}
        aria-pressed={selected}
      >
        <ProductImage url={product.image_url} />
        <span className="option-main">
          <span className="option-name">{product.name}</span>
          <span className="option-meta">
            {product.manufacturer && <span>{product.manufacturer}</span>}
            <ChainCoverage count={product.chain_count} />
          </span>
        </span>
        <span className="option-side">
          <span className="option-price">{formatPriceRange(product.min_price, product.max_price)}</span>
          <span className="option-action">{actionLabel}</span>
        </span>
      </button>
    </li>
  );
}
