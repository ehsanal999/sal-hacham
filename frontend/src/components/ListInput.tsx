import { useEffect, useState, type FormEvent } from "react";
import { MAX_LIST_CHARS } from "../state/basket";

interface Props {
  text: string;
  parsing: boolean;
  onChange: (text: string) => void;
  onSubmit: () => void;
  onManual: () => void;
}

const EXAMPLE = "חלב 3%, 2 לחם, קילו עוף\nחצי קילו גבינה לבנה\n6 ביצים, קפה עלית";

export function ListInput({ text, parsing, onChange, onSubmit, onManual }: Props) {
  const remaining = MAX_LIST_CHARS - text.length;
  const canSubmit = text.trim().length > 0 && !parsing;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (canSubmit) onSubmit();
  }

  return (
    <section className="screen" aria-labelledby="write-title">
      <h1 id="write-title" className="screen-title">מה צריך לקנות?</h1>
      <p className="screen-lead">
        כתבו את רשימת הקניות כמו שאתם רגילים — עם פסיקים או בשורות נפרדות. נזהה את המוצרים והכמויות, ונשווה את
        מחיר הסל בין שופרסל, רמי לוי ויוחננוף בבאר שבע.
      </p>

      <form onSubmit={submit} className="card">
        <label htmlFor="list-text" className="field-label">רשימת קניות</label>
        <textarea
          id="list-text"
          className="list-textarea"
          value={text}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(e);
          }}
          placeholder={EXAMPLE}
          rows={7}
          maxLength={MAX_LIST_CHARS}
          disabled={parsing}
          aria-describedby="list-counter"
          autoFocus
        />
        <div className="field-footer">
          <span id="list-counter" className={remaining < 100 ? "counter counter--low" : "counter"}>
            {remaining} תווים נותרו
          </span>
          {!text && (
            <button type="button" className="link-button" onClick={() => onChange(EXAMPLE)}>
              מלא דוגמה
            </button>
          )}
        </div>

        {parsing ? (
          <ParsingProgress />
        ) : (
          <button type="submit" className="button button--primary button--block" disabled={!canSubmit}>
            זהה מוצרים
          </button>
        )}
      </form>

      <p className="aside">
        מעדיפים לחפש מוצר-מוצר?{" "}
        <button type="button" className="link-button" onClick={onManual} disabled={parsing}>
          חיפוש ידני
        </button>
      </p>
    </section>
  );
}

/** W1 loading state. After a few seconds, explain that the free server may be waking up (W10). */
function ParsingProgress() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), 5000);
    return () => clearTimeout(t);
  }, []);
  return (
    <div className="progress" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>
        {slow ? "השרת מתעורר — בפעם הראשונה זה יכול לקחת עד חצי דקה…" : "מזהים את המוצרים ברשימה…"}
      </span>
    </div>
  );
}
