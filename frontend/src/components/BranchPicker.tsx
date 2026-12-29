import { groupByChain } from "../state/compare";
import type { Branch } from "../types/api";

export const MIN_BRANCHES = 2;

interface Props {
  branches: Branch[];
  selected: string[];
  onChange: (ids: string[]) => void;
  onCompare: () => void;
  basketSize: number;
}

export function BranchPicker({ branches, selected, onChange, onCompare, basketSize }: Props) {
  const chosen = new Set(selected);
  const toggle = (id: string) =>
    onChange(chosen.has(id) ? selected.filter((x) => x !== id) : branches.filter((b) => b.branch_id === id || chosen.has(b.branch_id)).map((b) => b.branch_id));
  const enough = selected.length >= MIN_BRANCHES;

  return (
    <div className="card branches" aria-labelledby="branches-title">
      <div className="card-title">
        <h2 id="branches-title" className="card-title-text">באילו סניפים להשוות?</h2>
        <span className="card-count">{selected.length} מתוך {branches.length} נבחרו</span>
      </div>
      <p className="screen-lead">
        הסכום המושווה כולל רק מוצרים שנמכרים בכל הסניפים שבחרתם. סניף קטן עם פחות מוצרים יכול להוציא חלק מהסל מההשוואה.
      </p>

      <div className="branch-groups">
        {groupByChain(branches).map((g) => (
          <fieldset key={g.chain} className="branch-group">
            <legend>{g.chainName}</legend>
            {g.branches.map((b) => (
              <label key={b.branch_id} className={chosen.has(b.branch_id) ? "branch branch--on" : "branch"}>
                <input type="checkbox" checked={chosen.has(b.branch_id)} onChange={() => toggle(b.branch_id)} />
                <span className="branch-text">
                  <span className="branch-name">{b.name ?? g.chainName}</span>
                  <span className="branch-meta">
                    {b.address && <span>{b.address}</span>}
                    <span>כ-{b.item_count.toLocaleString("he-IL")} מוצרים</span>
                  </span>
                </span>
              </label>
            ))}
          </fieldset>
        ))}
      </div>

      <div className="branch-actions">
        <button type="button" className="link-button" onClick={() => onChange(branches.map((b) => b.branch_id))}>
          בחירת הכל
        </button>
        <button type="button" className="link-button link-button--muted" onClick={() => onChange([])}>
          ניקוי
        </button>
      </div>

      {!enough && <p className="hint">בחרו לפחות {MIN_BRANCHES} סניפים כדי להשוות.</p>}
      <button type="button" className="button button--primary button--block" disabled={!enough} onClick={onCompare}>
        השוואת {basketSize === 1 ? "מוצר אחד" : `${basketSize} מוצרים`} ב{selected.length === 1 ? "סניף אחד" : `-${selected.length} סניפים`}
      </button>
    </div>
  );
}
