import type { ReactNode } from "react";
import type { Notice, Step } from "../state/basket";

const STEPS: { id: Step; label: string }[] = [
  { id: "write", label: "רשימה" },
  { id: "select", label: "בחירת מוצרים" },
  { id: "compare", label: "השוואה" },
];

export function Header({ step, onHome }: { step: Step; onHome: () => void }) {
  const current = STEPS.findIndex((s) => s.id === step);
  return (
    <header className="site-header">
      <div className="container header-inner">
        <button type="button" className="brand" onClick={onHome} aria-label="סל חכם — חזרה להתחלה">
          <img src="/favicon.svg" alt="" width={28} height={28} />
          <span>סל חכם</span>
        </button>
        <ol className="steps" aria-label="שלבים">
          {STEPS.map((s, i) => (
            <li
              key={s.id}
              className={i === current ? "step step--current" : i < current ? "step step--done" : "step"}
              aria-current={i === current ? "step" : undefined}
            >
              <span className="step-num">{i + 1}</span>
              <span className="step-label">{s.label}</span>
            </li>
          ))}
        </ol>
      </div>
    </header>
  );
}

export function NoticeBar({ notice, onDismiss }: { notice: Notice; onDismiss: () => void }) {
  return (
    <div className={`notice notice--${notice.tone}`} role={notice.tone === "error" ? "alert" : "status"}>
      <span>{notice.text}</span>
      <button type="button" className="icon-button" onClick={onDismiss} aria-label="סגירת ההודעה">✕</button>
    </div>
  );
}

export function Footer() {
  return (
    <footer className="site-footer">
      <div className="container">
        <p>
          המחירים הם מחירי מדף, ללא מבצעים. נתוני המחירים מבוססים על{" "}
          <a href="https://www.kaggle.com/datasets/erlichsefi/israeli-supermarkets-2024" target="_blank" rel="noreferrer">
            Open Israeli Supermarkets
          </a>
          , ברישיון{" "}
          <a href="https://creativecommons.org/licenses/by-nc-sa/3.0/igo/" target="_blank" rel="noreferrer">
            CC BY-NC-SA 3.0 IGO
          </a>
          .
        </p>
        <p>
          תמונות המוצרים:{" "}
          <a href="https://world.openfoodfacts.org" target="_blank" rel="noreferrer">Open Food Facts</a>
          {" "}והתורמים שלו, ברישיון{" "}
          <a href="https://creativecommons.org/licenses/by-sa/3.0/deed.he" target="_blank" rel="noreferrer">
            CC BY-SA 3.0
          </a>
          . התמונות להמחשה בלבד.
        </p>
        <p>פרויקט לא מסחרי. לא נשמר שום מידע אישי — הרשימה נשארת בדפדפן שלכם.</p>
      </div>
    </footer>
  );
}

export function Container({ children }: { children: ReactNode }) {
  return <main className="container main">{children}</main>;
}
