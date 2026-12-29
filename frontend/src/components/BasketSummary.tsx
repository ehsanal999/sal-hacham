import { MAX_BASKET_ITEMS, type BasketRow } from "../state/basket";
import { ProductImage } from "./ProductImage";
import { ChainCoverage } from "./ProductOption";

interface Props {
  basket: BasketRow[];
  pending: number;
  onContinue: () => void;
}

/** Hebrew puts "one" after the noun: "מוצר אחד", but "2 מוצרים". */
const countOf = (n: number, one: string, many: string) => (n === 1 ? one : `${n} ${many}`);

/** The confirmed basket, after B3 merging — exactly what will be compared. */
export function BasketSummary({ basket, pending, onContinue }: Props) {
  const units = basket.reduce((n, r) => n + r.qty, 0);
  const tooMany = basket.length > MAX_BASKET_ITEMS;
  const partial = basket.filter((r) => r.product.chain_count < 3).length;

  return (
    <section className="card summary" aria-labelledby="summary-title">
      <h2 id="summary-title" className="card-title">
        הסל שלכם
        <span className="card-count">{countOf(basket.length, "מוצר אחד", "מוצרים")} · {countOf(units, "יחידה אחת", "יחידות")}</span>
      </h2>

      {basket.length === 0 ? (
        <p className="empty">עוד לא בחרתם מוצרים.</p>
      ) : (
        <ul className="summary-list">
          {basket.map((r) => (
            <li key={r.itemcode} className="summary-row">
              <span className="summary-qty">{r.qty}×</span>
              <ProductImage url={r.product.image_url} />
              <span className="summary-name">
                {r.name}
                {r.fromItemIds.length > 1 && (
                  <span className="merged-note"> · אוחד מ-{r.fromItemIds.length} שורות ברשימה</span>
                )}
              </span>
              {r.product.chain_count < 3 && <ChainCoverage count={r.product.chain_count} />}
            </li>
          ))}
        </ul>
      )}

      {partial > 0 && (
        <p className="hint">
          {partial === 1
            ? "מוצר אחד לא נמכר בכל הרשתות, ולכן לא ייכלל בסכום המושווה — הוא יוצג בנפרד."
            : `${partial} מוצרים לא נמכרים בכל הרשתות, ולכן לא ייכללו בסכום המושווה — הם יוצגו בנפרד.`}
        </p>
      )}
      {pending > 0 && (
        <p className="hint">
          {pending === 1
            ? "נשארה שורה אחת בלי בחירה. אפשר לבחור מוצר או לדלג עליה."
            : `נשארו ${pending} שורות בלי בחירה. אפשר לבחור מוצר או לדלג עליהן.`}
        </p>
      )}
      {tooMany && <p className="inline-error">אפשר להשוות עד {MAX_BASKET_ITEMS} מוצרים שונים.</p>}

      <button
        type="button"
        className="button button--primary button--block"
        disabled={basket.length === 0 || tooMany}
        onClick={onContinue}
      >
        המשך לבחירת סניפים
      </button>
    </section>
  );
}
