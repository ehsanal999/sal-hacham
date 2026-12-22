"""W6 / B4 — dataset freshness.

Agreed rule (2026-11-12): freshness is measured on when the Kaggle dataset was last
updated (`pipeline_runs.source_updated_at` of the latest successful run). A row's
`price_update_date` records when that price last *changed*, so an old date there does
not mean the price is wrong — it is shown to the user as information only.

  age ≤ 2 days   → ok
  2–7 days       → warning (comparison allowed, user sees a notice)
  > 7 days       → blocked
  no data        → unknown (also blocks comparison)
"""
from __future__ import annotations

from datetime import datetime, timezone

from app.models.schemas import Freshness


def evaluate(run: dict | None, *, now: datetime | None = None,
             fresh_days: float = 2.0, block_days: float = 7.0) -> Freshness:
    now = now or datetime.now(timezone.utc)
    if not run:
        return Freshness(status="unknown", last_update=None, last_pipeline_run=None, age_days=None,
                         message="אין עדיין נתוני מחירים זמינים. נסו שוב מאוחר יותר.")
    finished = run.get("finished_at")
    source = run.get("source_updated_at") or finished
    if source is None:
        return Freshness(status="unknown", last_update=None, last_pipeline_run=finished, age_days=None,
                         message="לא ידוע מתי עודכנו המחירים לאחרונה.")
    age = max(0.0, (now - source).total_seconds() / 86400)
    if age <= fresh_days:
        status, message = "ok", None
    elif age <= block_days:
        status = "warning"
        message = f"המחירים עודכנו לפני {int(age)} ימים ועשויים להיות לא מעודכנים."
    else:
        status = "blocked"
        message = (f"המחירים עודכנו לאחרונה לפני {int(age)} ימים. "
                   "ההשוואה חסומה עד לעדכון הנתונים, כדי לא להציג מחירים ישנים.")
    return Freshness(status=status, last_update=source, last_pipeline_run=finished,
                     age_days=round(age, 2), message=message)


def blocks_comparison(f: Freshness) -> bool:
    return f.status in ("blocked", "unknown")
