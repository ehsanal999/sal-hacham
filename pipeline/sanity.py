"""Sanity checks that gate the atomic swap (D2, D4, W8).

Pure functions over stats collected by etl.py — no I/O — so they are unit-testable.
A failing check means: no swap, run logged as `failed_sanity`, non-zero exit
(GitHub Actions then emails the repo owner about the failed scheduled run).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from pipeline import config


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class SanityResult:
    checks: list[Check] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def add(self, name: str, passed: bool, detail: str) -> None:
        self.checks.append(Check(name, passed, detail))

    def summary(self) -> str:
        lines = [f"[{'PASS' if c.passed else 'FAIL'}] {c.name}: {c.detail}" for c in self.checks]
        lines += [f"[WARN] {w}" for w in self.warnings]
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "checks": [c.__dict__ for c in self.checks],
            "warnings": self.warnings,
        }


def _rate(num: int, den: int) -> float:
    return num / den if den else 0.0


def run_checks(
    chain_stats: dict[str, dict],
    selected_branches: dict[str, list[int]],
    rows_loaded: int,
    previous: dict | None = None,
    db_bytes: int | None = None,
    source_updated_at: datetime | None = None,
) -> SanityResult:
    """Evaluate every gate.

    chain_stats:        per chain, the dict form of etl.ChainStats
    selected_branches:  per chain, store ids that will be loaded
    previous:           {"rows_loaded": int, "branch_count": int} of last successful run
    db_bytes:           pg_database_size() after staging load (None in dry-run)
    """
    r = SanityResult()

    # D2 — orphan rows (no branch after forward-fill / filename fallback).
    total = sum(s["total_rows"] for s in chain_stats.values())
    orphans = sum(s["orphan_rows"] for s in chain_stats.values())
    rate = _rate(orphans, total)
    r.add("orphan_rows", rate <= config.MAX_ORPHAN_RATE,
          f"{orphans:,}/{total:,} rows without branch ({rate:.2%}, max {config.MAX_ORPHAN_RATE:.0%})")

    # ≤5% dropped — per chain, among manufacturer-barcode rows in Beer Sheva stores.
    for chain, s in chain_stats.items():
        invalid = s["invalid_barcode"] + s["invalid_price"] + s["invalid_date"] + s["missing_name"]
        rate = _rate(invalid, s["manufacturer_rows"])
        r.add(f"invalid_rows[{chain}]", rate <= config.MAX_INVALID_RATE,
              f"{invalid:,}/{s['manufacturer_rows']:,} dropped ({rate:.2%}, max {config.MAX_INVALID_RATE:.0%})")

    # Branch count — every chain present, pinned stores all found, same total as last time.
    for chain, stores in selected_branches.items():
        pinned = config.PINNED_STORE_IDS.get(chain) or []
        if pinned:
            missing = sorted(set(pinned) - set(stores))
            r.add(f"branches[{chain}]", not missing,
                  f"pinned {pinned}, missing {missing}" if missing else f"all pinned stores present {pinned}")
        else:
            r.add(f"branches[{chain}]", len(stores) >= 1, f"{len(stores)} selected {stores}")

    branch_count = sum(len(v) for v in selected_branches.values())
    if previous and previous.get("branch_count"):
        r.add("branch_count_stable", branch_count == previous["branch_count"],
              f"{branch_count} now vs {previous['branch_count']} last successful run")

    # Row count — non-empty and no collapse vs last run.
    r.add("rows_loaded", rows_loaded > 0, f"{rows_loaded:,} rows")
    if previous and previous.get("rows_loaded"):
        floor = int(previous["rows_loaded"] * (1 - config.MAX_ROW_COUNT_DROP))
        r.add("rows_not_collapsed", rows_loaded >= floor,
              f"{rows_loaded:,} now vs {previous['rows_loaded']:,} last run (min {floor:,})")

    # Neon 1 GB — live + previous + staging all exist at this moment.
    if db_bytes is not None:
        r.add("db_size", db_bytes <= config.MAX_DB_BYTES,
              f"{db_bytes / 1024**2:,.0f} MB (max {config.MAX_DB_BYTES / 1024**2:,.0f} MB)")

    # Source freshness is a warning only: swapping in stale data is no worse than keeping
    # older data, and the API's W6 freshness check is what protects users.
    if source_updated_at is not None:
        age = datetime.now(timezone.utc) - source_updated_at
        if age.days > config.STALE_SOURCE_DAYS:
            r.warnings.append(f"Kaggle dataset last updated {age.days} days ago ({source_updated_at:%Y-%m-%d})")

    return r
