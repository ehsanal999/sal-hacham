import type { ServerWake } from "../hooks/useServerWake";

/** W10 — shown while the free-tier server (Render) and database (Neon) wake up. */
export function WakeScreen({ wake }: { wake: ServerWake }) {
  const failed = wake.phase === "failed";
  return (
    <div className="wake" role={failed ? "alert" : "status"} aria-live="polite">
      <div className="wake-card">
        <img src="/favicon.svg" alt="" width={56} height={56} className={failed ? undefined : "wake-logo"} />
        {failed ? (
          <>
            <h1 className="wake-title">השרת לא מגיב כרגע</h1>
            <p className="wake-text">ניסינו להעיר אותו במשך דקה וחצי בלי הצלחה. אפשר לנסות שוב, או לחזור בעוד כמה דקות.</p>
            <button type="button" className="button button--primary" onClick={wake.retry}>
              לנסות שוב
            </button>
          </>
        ) : (
          <>
            <h1 className="wake-title">{wake.waitingForDb ? "מתחברים למאגר המחירים…" : "מעירים את השרת…"}</h1>
            <p className="wake-text">
              סל חכם רץ על שרת חינמי שנרדם כשאין בו שימוש. ההתעוררות לוקחת בדרך כלל עד חצי דקה — רק בפעם הראשונה.
            </p>
            <div className="wake-progress">
              <span className="spinner" aria-hidden="true" />
              <span>{wake.elapsedS > 0 ? `${wake.elapsedS} שניות` : "רגע…"}</span>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
