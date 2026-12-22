import {
  agorot,
  branchLabel,
  cheapestInRow,
  formatAge,
  formatDate,
  formatShekel,
  bestBranchesToDrop,
  priceFor,
  rankTotals,
  savings,
  type DropSuggestion,
} from "../state/compare";
import type { Branch, CompareResponse, CompareRow } from "../types/api";

interface Props {
  result: CompareResponse;
  onEditBranches: () => void;
  onDropBranches: (ids: string[]) => void;
}

export function CompareResults({ result, onEditBranches, onDropBranches }: Props) {
  const ranked = rankTotals(result);
  const save = savings(ranked);
  const drop = bestBranchesToDrop(result);
  // Columns follow the ranking (cheapest first) so the table reads like the summary.
  const columns: Branch[] = ranked.length ? ranked.map((r) => r.branch) : result.branches;
  const totalItems = result.comparable.length + result.not_comparable.length;

  return (
    <div className="results">
      <Freshness result={result} />

      {ranked.length === 0 ? (
        // W11 — nothing is sold in every selected branch: no totals at all.
        <section className="card" aria-labelledby="none-title">
          <h2 id="none-title" className="card-title-text">אין מוצרים להשוואה</h2>
          <p>
            אף מוצר בסל לא נמכר בכל {result.branches.length} הסניפים שבחרתם, ולכן אי אפשר להשוות סכום הוגן.
            אפשר להוריד סניף מההשוואה או להחליף מוצרים.
          </p>
          <DropBranchTip drop={drop} onDrop={onDropBranches} />
          <button type="button" className="button button--primary" onClick={onEditBranches}>שינוי סניפים</button>
        </section>
      ) : (
        <section className="card winner" aria-labelledby="winner-title">
          <p className="winner-kicker">הסל הכי זול</p>
          <h2 id="winner-title" className="winner-name">
            {ranked[0]!.branch.chain_name}
            <span className="winner-branch">{ranked[0]!.branch.name}</span>
          </h2>
          <p className="winner-total num">{formatShekel(ranked[0]!.total)}</p>
          {save ? (
            <p className="winner-save">
              חיסכון של <strong className="num">{formatShekel(save.amount)}</strong> ({save.pct.toFixed(0)}%) לעומת הסניף היקר ביותר
            </p>
          ) : (
            <p className="winner-save">כל הסניפים שנבחרו גובים אותו מחיר על הסל.</p>
          )}
          <p className="winner-scope">
            על {result.comparable.length} מתוך {totalItems} מוצרים — אלה שנמכרים בכל הסניפים שנבחרו.
          </p>

          <ol className="ranking">
            {ranked.map((r) => (
              <li key={r.branch.branch_id} className={r.rank === 1 ? "rank rank--best" : "rank"}>
                <span className="rank-pos">{r.rank}</span>
                <span className="rank-name">{branchLabel(r.branch)}</span>
                <span className="rank-total num">{formatShekel(r.total)}</span>
                <span className={r.diff ? "rank-diff num" : "rank-diff"}>{r.diff ? `+${formatShekel(r.diff)}` : "הכי זול"}</span>
              </li>
            ))}
          </ol>
        </section>
      )}

      {result.comparable.length > 0 && (
        <section className="card" aria-labelledby="table-title">
          <h2 id="table-title" className="card-title-text">פירוט לפי מוצר</h2>
          <p className="table-note">
            המחיר בכל תא הוא מחיר ליחידה × הכמות. מתחת לכל מחיר — מתי הרשת עדכנה אותו לאחרונה (מידע בלבד: מחיר שלא השתנה
            זמן רב עדיין תקף).
          </p>
          <div className="table-scroll" tabIndex={0} role="region" aria-label="טבלת מחירים, ניתנת לגלילה לצדדים">
            <table className="compare-table">
              <thead>
                <tr>
                  <th scope="col" className="col-item">מוצר</th>
                  {columns.map((b) => (
                    <th scope="col" key={b.branch_id} className={b.branch_id === result.cheapest_branch_id ? "col-best" : undefined}>
                      <span className="th-chain">{b.chain_name}</span>
                      <span className="th-branch">{b.name}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.comparable.map((row) => (
                  <PriceRow key={row.itemcode} row={row} columns={columns} />
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row" className="col-item">סה״כ</th>
                  {columns.map((b) => {
                    const t = result.totals.find((x) => x.branch_id === b.branch_id);
                    return (
                      <td key={b.branch_id} className={b.branch_id === result.cheapest_branch_id ? "cell-best" : undefined}>
                        <span className="num">{t ? formatShekel(agorot(t.total)) : "—"}</span>
                      </td>
                    );
                  })}
                </tr>
              </tfoot>
            </table>
          </div>
        </section>
      )}

      {result.not_comparable.length > 0 && (
        <section className="card" aria-labelledby="missing-title">
          <h2 id="missing-title" className="card-title-text">
            לא נכללו בסכום
            <span className="card-count">{result.not_comparable.length} מוצרים</span>
          </h2>
          <p className="table-note">המוצרים האלה חסרים לפחות באחד הסניפים שבחרתם, ולכן לא נספרו — כדי שסניף לא ייראה זול רק כי חסר בו מוצר.</p>
          {ranked.length > 0 && <DropBranchTip drop={drop} onDrop={onDropBranches} />}
          <ul className="missing-list">
            {result.not_comparable.map((row) => (
              <MissingRow key={row.itemcode} row={row} branches={result.branches} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function PriceRow({ row, columns }: { row: CompareRow; columns: Branch[] }) {
  const best = cheapestInRow(row);
  return (
    <tr>
      <th scope="row" className="col-item">
        <span className="item-name">{row.name}</span>
        {row.qty !== 1 && <span className="item-qty">× {row.qty}</span>}
      </th>
      {columns.map((b) => {
        const p = priceFor(row, b.branch_id);
        if (!p) return <td key={b.branch_id}>—</td>;
        return (
          <td key={b.branch_id} className={best.has(b.branch_id) ? "cell-best" : undefined}>
            <span className="cell-price num">{formatShekel(agorot(p.line_total))}</span>
            {row.qty !== 1 && (
              <span className="cell-unit num">
                {formatShekel(agorot(p.unit_price))} × {row.qty}
              </span>
            )}
            <span className="cell-age" title={formatDate(p.price_update_date)}>{formatAge(p.price_age_days)}</span>
          </td>
        );
      })}
    </tr>
  );
}

function MissingRow({ row, branches }: { row: CompareRow; branches: Branch[] }) {
  const missing = branches.filter((b) => row.missing_branch_ids.includes(b.branch_id));
  return (
    <li className="missing-row">
      <div className="missing-head">
        <span className="item-name">{row.name}</span>
        {row.qty !== 1 && <span className="item-qty">× {row.qty}</span>}
      </div>
      <div className="missing-badges">
        <span className="missing-label">חסר ב:</span>
        {missing.map((b) => (
          <span key={b.branch_id} className="badge badge--warn">{branchLabel(b)}</span>
        ))}
      </div>
      {row.prices.length > 0 && (
        <p className="missing-prices">
          נמצא ב-{row.prices.length} סניפים, החל מ-
          {formatShekel(Math.min(...row.prices.map((p) => agorot(p.line_total))))}
        </p>
      )}
    </li>
  );
}

/** B1 — the branch set whose removal brings the most missing items into the total. */
function DropBranchTip({ drop, onDrop }: { drop: DropSuggestion | null; onDrop: (ids: string[]) => void }) {
  if (!drop) return null;
  const items = drop.unblocks === 1 ? "מוצר אחד נוסף ייכלל" : `${drop.unblocks} מוצרים נוספים ייכללו`;
  return (
    <p className="tip">
      בלי {drop.label}, {items} בסכום.{" "}
      <button type="button" className="link-button" onClick={() => onDrop(drop.branchIds)}>
        השוואה בלי {drop.label}
      </button>
    </p>
  );
}

function Freshness({ result }: { result: CompareResponse }) {
  const f = result.freshness;
  if (f.status === "warning" && f.message) {
    return <div className="notice notice--warning" role="status"><span>{f.message}</span></div>;
  }
  return (
    <p className="freshness">
      {f.last_update ? `נתוני המחירים עודכנו ב-${formatDate(f.last_update)}.` : null} מחירי מדף, ללא מבצעים.
    </p>
  );
}
