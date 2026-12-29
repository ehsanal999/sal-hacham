"""Sal Hacham nightly pipeline (W5).

    Kaggle CSV → stream → forward-fill → filter (Beer Sheva, central branches,
    manufacturer barcodes) → newest per (itemcode, branch) → prices_staging
    → sanity checks → atomic swap → log to pipeline_runs

Usage (from repo root):
    python -m pipeline.etl                    # full run: download + load + swap
    python -m pipeline.etl --dry-run          # no DB: download, parse, print Day-1 report
    python -m pipeline.etl --local-dir DIR    # W3 fallback: use manually downloaded CSVs
    python -m pipeline.etl --reuse-downloads  # skip download if file already in --data-dir

Source CSV format (written by OpenIsraeliSupermarkets' CSVOutputWriter):
  * One row per <Item>; columns are the lower-cased XML tags plus the file-level
    roots (chainid, subchainid, storeid, bikoretno) and found_folder / file_name.
  * "Flattened": within each source XML file, any cell equal to the cell directly
    above it is written EMPTY. Applies to EVERY column (prices too), so the whole
    row must be forward-filled, not only branch metadata.
  * A genuinely empty source value is written as the literal two-char string ''.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import os
import re
import sys
import time
import urllib.parse
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterator, NamedTuple
from zoneinfo import ZoneInfo

from pipeline import config, sanity

log = logging.getLogger("pipeline")

REPO_ROOT = Path(__file__).resolve().parent.parent
IL_TZ = ZoneInfo("Asia/Jerusalem")
EMPTY_SENTINEL = "''"   # CSVOutputWriter.EMPTY_STRING

REQUIRED_PRICE_COLUMNS = ("storeid", "itemcode", "itemtype", "itemname", "itemprice", "priceupdatedate")
# Chains spell some XML tags differently. The dataset appends a column per spelling,
# so ONE file can hold several variants, filled per row ('' where unused). Verified
# 2026-11-11: Rami Levy's CSV has both priceupdatetime and priceupdatedate, itemname and
# itemnm. Values are coalesced per row: first non-empty variant wins.
COLUMN_ALIASES = {
    "priceupdatedate": ("priceupdatedate", "priceupdatetime"),
    "manufacturername": ("manufacturername", "manufacturename"),
    "itemname": ("itemname", "itemnm"),
}
FILENAME_STORE_RE = re.compile(r"Price(?:Full)?\d{13}-(?:\d{3}-)?(\d{1,4})-\d{8,12}", re.IGNORECASE)


class MissingSourceFile(RuntimeError):
    """The Kaggle dataset doesn't contain a file we asked for (404)."""


class SchemaError(RuntimeError):
    """Source CSV no longer has the structure we rely on (risk R1)."""


# ---------------------------------------------------------------------------
# Small parsers / validators
# ---------------------------------------------------------------------------
def normalize_city(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[\s\-'\"`׳״]", "", value).lower()


def is_beer_sheva(city: str | None) -> bool:
    if not city:
        return False
    raw = city.strip()
    return raw in config.BEER_SHEVA_CITY_CODES or normalize_city(raw) in config.BEER_SHEVA_CITY_NAMES


def store_in_beer_sheva(chain_key: str, store: "Store") -> bool:
    """City field first; if a chain leaves it blank/"0", fall back to name/address text."""
    if store.store_id in (config.EXTRA_BEER_SHEVA_STORE_IDS.get(chain_key) or []):
        return True
    if is_beer_sheva(store.city):
        return True
    city_usable = bool(store.city) and normalize_city(store.city) not in {"0", "unknown"}
    if city_usable:
        return False
    text = normalize_city(f"{store.name or ''} {store.address or ''}")
    return any(n in text for n in config.BEER_SHEVA_CITY_NAMES)


def parse_store_id(value: str | None) -> int | None:
    if value is None:
        return None
    v = value.strip()
    return int(v) if v.isascii() and v.isdigit() else None


def store_from_filename(file_name: str | None) -> int | None:
    """D2 fallback: PriceFull7290027600007-001-202611110300 → 1."""
    if not file_name:
        return None
    m = FILENAME_STORE_RE.search(file_name)
    return int(m.group(1)) if m else None


def normalize_barcode(code: str | None) -> str | None:
    """D3: return a canonical 13-digit GTIN, or None if not a manufacturer barcode.

    Chains disagree on zero padding (EAN-8, UPC-A, GTIN-14 with leading 0), so codes
    are stripped of leading zeros and re-padded to 13 — the GTIN check digit is
    invariant under left zero-padding, so one checksum covers all of them.
    Prefix 2 (20–29) is the GS1 in-store / variable-measure range → rejected.
    """
    if not code:
        return None
    c = code.strip()
    if not (c.isascii() and c.isdigit()):
        return None
    c = c.lstrip("0")
    if len(c) < 8 or len(c) > 13:
        return None
    c = c.zfill(13)
    if c[0] == "2":
        return None
    digits = [int(d) for d in c]
    check = (10 - sum(d * (3 if i % 2 else 1) for i, d in enumerate(digits[:12])) % 10) % 10
    return c if check == digits[12] else None


def parse_price(value: str | None) -> Decimal | None:
    if not value:
        return None
    try:
        p = Decimal(value.strip())
    except InvalidOperation:
        return None
    if not p.is_finite() or p <= 0 or p >= 100_000:
        return None
    return p.quantize(Decimal("0.01"))


def parse_date(value: str | None) -> datetime | None:
    """Price files use several formats (ISO with T or space, slashes, date-only)."""
    if not value:
        return None
    v = value.strip().replace("/", "-")
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        for fmt in ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y"):
            try:
                dt = datetime.strptime(v, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IL_TZ)
    if dt.year < 2000 or dt > datetime.now(timezone.utc) + timedelta(days=2):
        return None
    return dt


def clean_text(value: str | None, limit: int = 300) -> str | None:
    if value is None:
        return None
    v = " ".join(value.split())
    return v[:limit] or None


# ---------------------------------------------------------------------------
# CSV streaming with forward-fill
# ---------------------------------------------------------------------------
def _allow_large_fields() -> None:
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return
        except OverflowError:
            limit //= 2


def open_csv_text(path: Path) -> io.TextIOBase:
    """Open a CSV that may be wrapped in a zip (Kaggle compresses large files)."""
    with open(path, "rb") as f:
        is_zip = f.read(4) == b"PK\x03\x04"
    if not is_zip:
        return open(path, encoding="utf-8-sig", newline="")
    zf = zipfile.ZipFile(path)
    members = [n for n in zf.namelist() if n.lower().endswith(".csv")]
    if len(members) != 1:
        raise SchemaError(f"{path}: expected one CSV in zip, found {members}")
    return io.TextIOWrapper(zf.open(members[0]), encoding="utf-8-sig", newline="")


def iter_filled_rows(fh: io.TextIOBase) -> tuple[list[str], Iterator[list[str | None]]]:
    """Return (header, rows) with every column forward-filled.

    Empty cell  → value from the row above (dedup-masked by the writer).
    ''          → None (genuinely empty in the source XML).
    """
    _allow_large_fields()
    reader = csv.reader(fh)
    try:
        header = [h.strip().lower() for h in next(reader)]
    except StopIteration:
        raise SchemaError("empty CSV") from None
    width = len(header)

    def gen() -> Iterator[list[str | None]]:
        prev: list[str] = [""] * width
        for raw in reader:
            if len(raw) < width:
                raw = raw + [""] * (width - len(raw))
            row = [v if v != "" else p for v, p in zip(raw, prev)]
            prev = row
            yield [None if (v == "" or v == EMPTY_SENTINEL) else v for v in row]

    return header, gen()


# ---------------------------------------------------------------------------
# Stores
# ---------------------------------------------------------------------------
@dataclass
class Store:
    store_id: int
    name: str | None
    address: str | None
    city: str | None


def load_stores(path: Path) -> dict[int, Store]:
    """All stores of a chain; later rows win (file may hold several snapshots)."""
    stores: dict[int, Store] = {}
    with open_csv_text(path) as fh:
        header, rows = iter_filled_rows(fh)
        idx = {h: i for i, h in enumerate(header)}
        if "storeid" not in idx or "city" not in idx:
            raise SchemaError(f"{path.name}: store file missing storeid/city, has {header}")
        get = lambda row, col: row[idx[col]] if col in idx else None  # noqa: E731
        for row in rows:
            sid = parse_store_id(get(row, "storeid"))
            if sid is None:
                continue
            stores[sid] = Store(sid, clean_text(get(row, "storename")),
                                clean_text(get(row, "address")), clean_text(get(row, "city")))
    return stores


# ---------------------------------------------------------------------------
# Prices
# ---------------------------------------------------------------------------
class PriceRecord(NamedTuple):
    updated: datetime
    price: Decimal
    name: str
    manufacturer: str | None
    unit_qty: str | None
    quantity: Decimal | None
    unit_of_measure: str | None
    is_weighted: bool | None
    last_sale: datetime | None   # LastSaleDateTime — recent even when the price itself is old


def resolve_columns(header: list[str]) -> dict[str, tuple[int, ...]]:
    """Canonical name → indices of every spelling present in the header."""
    idx: dict[str, tuple[int, ...]] = {h: (i,) for i, h in enumerate(header)}
    for canonical, variants in COLUMN_ALIASES.items():
        found = tuple(idx[v][0] for v in variants if v in idx)
        if found:
            idx[canonical] = found
    return idx


def pick(row: list[str | None], cols: tuple[int, ...] | None) -> str | None:
    """First non-empty value among a column's spellings."""
    if cols:
        for i in cols:
            if row[i] is not None:
                return row[i]
    return None


@dataclass
class ChainStats:
    total_rows: int = 0
    orphan_rows: int = 0
    beer_sheva_rows: int = 0
    itemtype_counts: Counter = field(default_factory=Counter)
    manufacturer_rows: int = 0
    invalid_barcode: int = 0
    invalid_price: int = 0
    invalid_date: int = 0
    missing_name: int = 0
    superseded: int = 0          # older duplicate of the same (itemcode, store)
    filename_fallback: int = 0   # store id recovered from file_name (D2)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["itemtype_counts"] = dict(self.itemtype_counts)
        return d


def _to_decimal(v: str | None) -> Decimal | None:
    if not v:
        return None
    try:
        d = Decimal(v.strip())
        return d if d.is_finite() else None
    except InvalidOperation:
        return None


def scan_prices(path: Path, store_ids: set[int]) -> tuple[dict[int, dict[str, PriceRecord]], ChainStats]:
    """Stream one chain's price file; keep the newest valid record per (itemcode, store)."""
    stats = ChainStats()
    by_store: dict[int, dict[str, PriceRecord]] = {sid: {} for sid in store_ids}

    with open_csv_text(path) as fh:
        header, rows = iter_filled_rows(fh)
        idx = resolve_columns(header)
        missing = [c for c in REQUIRED_PRICE_COLUMNS if c not in idx]
        if missing:
            raise SchemaError(f"{path.name}: missing columns {missing}; header is {header}")

        i_store, i_code, i_type, i_price = (idx[c][0] for c in ("storeid", "itemcode", "itemtype", "itemprice"))
        c_name, c_date = idx["itemname"], idx["priceupdatedate"]
        i_file = idx["file_name"][0] if "file_name" in idx else None
        opt = {c: idx.get(c) for c in ("manufacturername", "unitqty", "quantity", "unitofmeasure", "bisweighted",
                                     "lastsaledatetime")}
        g = lambda row, c: pick(row, opt[c])  # noqa: E731

        for row in rows:
            stats.total_rows += 1
            sid = parse_store_id(row[i_store])
            if sid is None and i_file is not None:
                sid = store_from_filename(row[i_file])
                if sid is not None:
                    stats.filename_fallback += 1
            if sid is None:
                stats.orphan_rows += 1
                continue
            if sid not in store_ids:
                continue

            stats.beer_sheva_rows += 1
            itemtype = (row[i_type] or "").strip()
            stats.itemtype_counts[itemtype or "<empty>"] += 1
            if itemtype not in config.MANUFACTURER_ITEMTYPES:
                continue
            stats.manufacturer_rows += 1

            code = normalize_barcode(row[i_code])
            if code is None:
                stats.invalid_barcode += 1
                continue
            price = parse_price(row[i_price])
            if price is None:
                stats.invalid_price += 1
                continue
            updated = parse_date(pick(row, c_date))
            if updated is None:
                stats.invalid_date += 1
                continue
            name = clean_text(pick(row, c_name))
            if name is None:
                stats.missing_name += 1
                continue

            rec = PriceRecord(
                updated, price, name,
                clean_text(g(row, "manufacturername")),
                clean_text(g(row, "unitqty"), 50),
                _to_decimal(g(row, "quantity")),
                clean_text(g(row, "unitofmeasure"), 50),
                {"1": True, "0": False}.get((g(row, "bisweighted") or "").strip()),
                parse_date(g(row, "lastsaledatetime")),
            )
            bucket = by_store[sid]
            old = bucket.get(code)
            if old is not None:
                stats.superseded += 1
                if old.updated > rec.updated:   # tie → later row wins (newer file)
                    continue
            bucket[code] = rec

    return by_store, stats


def select_branches(chain_key: str, by_store: dict[int, dict]) -> list[int]:
    """Pinned ids if configured, else the N Beer Sheva stores with the most products."""
    pinned = config.PINNED_STORE_IDS.get(chain_key) or []
    if pinned:
        return [sid for sid in pinned if by_store.get(sid)]
    ranked = sorted((sid for sid, items in by_store.items() if items),
                    key=lambda sid: len(by_store[sid]), reverse=True)
    return sorted(ranked[: config.BRANCHES_PER_CHAIN])


# ---------------------------------------------------------------------------
# Kaggle
# ---------------------------------------------------------------------------
def _kaggle_auth():
    token = os.environ.get("KAGGLE_API_TOKEN")
    if token:
        return {"headers": {"Authorization": f"Bearer {token}"}}
    user, key = os.environ.get("KAGGLE_USERNAME"), os.environ.get("KAGGLE_KEY")
    if user and key:
        return {"auth": (user, key)}
    raise RuntimeError("Kaggle credentials missing: set KAGGLE_USERNAME + KAGGLE_KEY "
                       "(or KAGGLE_API_TOKEN), or use --local-dir with manually downloaded CSVs")


def download_kaggle_file(file_path: str, data_dir: Path, reuse: bool = False) -> Path:
    """Single-file download (verifies the Day-1 assumption). Kaggle may serve a zip."""
    import requests

    dest = data_dir / file_path
    if reuse and dest.exists() and dest.stat().st_size > 0:
        log.info("reusing %s", dest)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    # The "/" inside a nested dataset path must be sent as %2F; a raw "/" returns 404.
    quoted = urllib.parse.quote(file_path, safe="")
    url = f"{config.KAGGLE_API}/datasets/download/{config.KAGGLE_OWNER}/{config.KAGGLE_DATASET}/{quoted}"
    tmp = dest.with_suffix(dest.suffix + ".part")

    for attempt in range(1, 4):
        try:
            t0 = time.monotonic()
            # requests drops Authorization on the cross-host redirect to the signed storage URL.
            with requests.get(url, stream=True, timeout=(30, 300), **_kaggle_auth()) as resp:
                if resp.status_code in (401, 403):
                    raise RuntimeError(f"Kaggle auth rejected ({resp.status_code}) for {file_path}")
                if resp.status_code == 404:
                    raise MissingSourceFile(f"Kaggle has no file {file_path!r} (404) — dataset layout changed? (R1)")
                resp.raise_for_status()
                if "text/html" in resp.headers.get("content-type", ""):
                    raise RuntimeError(f"Kaggle returned HTML instead of data for {file_path}")
                with open(tmp, "wb") as out:
                    for chunk in resp.iter_content(chunk_size=1 << 20):
                        out.write(chunk)
            tmp.replace(dest)
            log.info("downloaded %s (%.0f MB, %.0fs)", file_path,
                     dest.stat().st_size / 1e6, time.monotonic() - t0)
            return dest
        except RuntimeError:
            raise
        except Exception as exc:  # network errors → retry
            log.warning("download %s failed (attempt %d/3): %s", file_path, attempt, exc)
            if attempt == 3:
                raise
            time.sleep(10 * attempt)
    raise AssertionError("unreachable")


def find_local_file(local_dir: Path, file_path: str) -> Path:
    """W3 fallback: accept <dir>/<dataset path>, <dir>/<basename>, or either + .zip."""
    name = Path(file_path).name
    for cand in (local_dir / file_path, local_dir / name,
                 local_dir / (file_path + ".zip"), local_dir / (name + ".zip")):
        if cand.exists():
            return cand
    raise FileNotFoundError(f"{file_path} not found under {local_dir}")


def fetch_source_updated_at() -> datetime | None:
    """Dataset 'lastUpdated' from Kaggle's public listing (no auth). Non-fatal."""
    import requests
    try:
        resp = requests.get(f"{config.KAGGLE_API}/datasets/list",
                            params={"search": config.KAGGLE_DATASET, "user": config.KAGGLE_OWNER},
                            timeout=30)
        resp.raise_for_status()
        ref = f"{config.KAGGLE_OWNER}/{config.KAGGLE_DATASET}"
        for d in resp.json():
            if d.get("ref") == ref and d.get("lastUpdated"):
                return datetime.fromisoformat(d["lastUpdated"].replace("Z", "+00:00"))
    except Exception as exc:
        log.warning("could not fetch dataset lastUpdated: %s", exc)
    return None


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id                bigserial PRIMARY KEY,
    started_at        timestamptz NOT NULL DEFAULT now(),
    finished_at       timestamptz,
    status            text NOT NULL CHECK (status IN ('running', 'success', 'failed_sanity', 'error')),
    source_updated_at timestamptz,
    rows_loaded       integer,
    branch_count      integer,
    stats             jsonb,
    error             text
);
CREATE INDEX IF NOT EXISTS pipeline_runs_status_finished ON pipeline_runs (status, finished_at DESC);
"""

STAGING_SQL = """
DROP TABLE IF EXISTS prices_staging;
DROP TABLE IF EXISTS branches_staging;

CREATE TABLE branches_staging (
    branch_id   text PRIMARY KEY,
    chain       text NOT NULL,
    chain_name  text NOT NULL,
    store_id    integer NOT NULL,
    name        text,
    address     text,
    city        text,
    item_count  integer NOT NULL
);

CREATE TABLE prices_staging (
    itemcode          char(13) NOT NULL CHECK (itemcode ~ '^[0-9]{13}$'),       -- D3
    branch_id         text NOT NULL REFERENCES branches_staging (branch_id),   -- D2
    chain             text NOT NULL,
    item_name         text NOT NULL,
    manufacturer      text,
    price             numeric(10, 2) NOT NULL CHECK (price > 0),
    unit_qty          text,
    quantity          numeric,
    unit_of_measure   text,
    is_weighted       boolean,
    price_update_date timestamptz NOT NULL,                                    -- B4
    last_sale_date    timestamptz,
    UNIQUE (itemcode, branch_id)                                               -- D1
);
"""

# Unnamed indexes: Postgres picks non-clashing names, so a fresh staging table never
# collides with index names that moved to `prices` in the previous swap.
INDEX_SQL = """
CREATE INDEX ON prices_staging (branch_id);
ANALYZE branches_staging;
ANALYZE prices_staging;
"""

# D4 — one transaction; Postgres DDL is transactional so readers see old or new, never both.
SWAP_SQL = """
DROP TABLE IF EXISTS prices_previous;
DROP TABLE IF EXISTS branches_previous;
ALTER TABLE IF EXISTS prices   RENAME TO prices_previous;
ALTER TABLE IF EXISTS branches RENAME TO branches_previous;
ALTER TABLE branches_staging RENAME TO branches;
ALTER TABLE prices_staging   RENAME TO prices;
"""


class Db:
    def __init__(self, url: str):
        import psycopg
        self.conn = psycopg.connect(url, autocommit=True, connect_timeout=30,
                                    application_name="sal-hacham-pipeline")

    def acquire_lock(self) -> bool:
        return self.conn.execute("SELECT pg_try_advisory_lock(%s)", (config.ADVISORY_LOCK_ID,)).fetchone()[0]

    def ensure_schema(self) -> None:
        self.conn.execute(SCHEMA_SQL)

    def start_run(self) -> int:
        return self.conn.execute(
            "INSERT INTO pipeline_runs (status) VALUES ('running') RETURNING id").fetchone()[0]

    def finish_run(self, run_id: int, status: str, *, source_updated_at=None, rows_loaded=None,
                   branch_count=None, stats=None, error=None, conn=None) -> None:
        from psycopg.types.json import Jsonb
        (conn or self.conn).execute(
            """UPDATE pipeline_runs SET finished_at = now(), status = %s, source_updated_at = %s,
                   rows_loaded = %s, branch_count = %s, stats = %s, error = %s WHERE id = %s""",
            (status, source_updated_at, rows_loaded, branch_count,
             Jsonb(stats) if stats is not None else None, error, run_id))

    def previous_success(self) -> dict | None:
        row = self.conn.execute(
            """SELECT rows_loaded, branch_count FROM pipeline_runs
               WHERE status = 'success' ORDER BY finished_at DESC LIMIT 1""").fetchone()
        return {"rows_loaded": row[0], "branch_count": row[1]} if row else None

    def load_staging(self, branch_rows: list[tuple], price_rows: Iterator[tuple]) -> int:
        with self.conn.transaction():
            self.conn.execute(STAGING_SQL)
            with self.conn.cursor() as cur:
                with cur.copy("COPY branches_staging (branch_id, chain, chain_name, store_id, name, "
                              "address, city, item_count) FROM STDIN") as cp:
                    for r in branch_rows:
                        cp.write_row(r)
                n = 0
                with cur.copy("COPY prices_staging (itemcode, branch_id, chain, item_name, manufacturer, "
                              "price, unit_qty, quantity, unit_of_measure, is_weighted, "
                              "price_update_date, last_sale_date) FROM STDIN") as cp:
                    for r in price_rows:
                        cp.write_row(r)
                        n += 1
        self._create_search_index()
        self.conn.execute(INDEX_SQL)
        return n

    def _create_search_index(self) -> None:
        """Trigram index for /api/search. Optional: without pg_trgm, search falls back to ILIKE."""
        import psycopg
        try:
            with self.conn.transaction():
                self.conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
                self.conn.execute("CREATE INDEX ON prices_staging USING gin (item_name gin_trgm_ops)")
        except psycopg.Error as exc:
            log.warning("pg_trgm unavailable, skipping trigram index: %s", str(exc).splitlines()[0])

    def db_bytes(self) -> int:
        return self.conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]

    def swap_and_finish(self, run_id: int, **finish_kwargs) -> None:
        with self.conn.transaction():
            self.conn.execute(SWAP_SQL)
            self.finish_run(run_id, "success", **finish_kwargs)

    def close(self) -> None:
        self.conn.close()


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def overlap_report(codes_by_chain: dict[str, set[str]]) -> dict:
    """Day-1 validation: how much of each chain's catalogue is comparable."""
    chains = list(codes_by_chain)
    all_common = set.intersection(*codes_by_chain.values()) if codes_by_chain else set()
    report: dict = {"common_to_all": len(all_common), "per_chain": {}, "pairwise": {}}
    for c in chains:
        n = len(codes_by_chain[c])
        report["per_chain"][c] = {"items": n, "share_in_all_chains": round(len(all_common) / n, 4) if n else 0}
    for i, a in enumerate(chains):
        for b in chains[i + 1:]:
            inter = len(codes_by_chain[a] & codes_by_chain[b])
            smaller = min(len(codes_by_chain[a]), len(codes_by_chain[b])) or 1
            report["pairwise"][f"{a}~{b}"] = {"common": inter, "share_of_smaller": round(inter / smaller, 4)}
    return report


def print_report(report: dict) -> None:
    print("\n=== Beer Sheva stores found ===")
    for chain, stores in report["beer_sheva_stores"].items():
        print(f"  {chain}:")
        for s in stores:
            mark = "*" if s["selected"] else " "
            print(f"    {mark} store {s['store_id']:>4}  {s['items']:>6,} items  {s['name'] or ''} — {s['address'] or ''}")
    print("  (* = selected; pin them in pipeline/config.py PINNED_STORE_IDS)")
    print("\n=== ItemType distribution (Beer Sheva rows) ===")
    for chain, s in report["chain_stats"].items():
        print(f"  {chain}: {s['itemtype_counts']}")
    ov = report["overlap"]
    print("\n=== Barcode overlap (selected branches) ===")
    print(f"  common to all chains: {ov['common_to_all']:,}")
    for c, v in ov["per_chain"].items():
        print(f"  {c}: {v['items']:,} items, {v['share_in_all_chains']:.1%} found in all chains")
    for pair, v in ov["pairwise"].items():
        print(f"  {pair}: {v['common']:,} common ({v['share_of_smaller']:.1%} of smaller)")
    print(f"\n=== Size ===\n  rows to load: {report['rows_loaded']:,}  "
          f"(~{report['estimated_mb']:.0f} MB est. incl. indexes)")
    if report.get("db_mb") is not None:
        print(f"  database size after staging load: {report['db_mb']:.0f} MB")


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def load_dotenv(path: Path = REPO_ROOT / ".env") -> None:
    """Minimal .env reader for local runs (Actions uses real secrets)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def acquire(chain: config.Chain, args) -> tuple[Path, Path | None]:
    """(price file, store file). A missing price file is fatal; a missing store file is
    returned as None, because the pinned stores' details are known (config.KNOWN_STORES)."""
    def get(file_path: str) -> Path:
        if args.local_dir:
            return find_local_file(args.local_dir, file_path)
        return download_kaggle_file(file_path, args.data_dir, args.reuse_downloads)

    price_path = get(chain.price_file)
    try:
        return price_path, get(chain.store_file)
    except (MissingSourceFile, FileNotFoundError) as exc:
        log.warning("%s: store file missing, using saved store details: %s", chain.key, exc)
        return price_path, None


def add_known_stores(chain_key: str, stores: dict[int, Store]) -> list[int]:
    """Fill in pinned stores absent from the store file. Returns the ids that were added."""
    known = config.KNOWN_STORES.get(chain_key) or {}
    added = [sid for sid in config.PINNED_STORE_IDS.get(chain_key) or []
             if sid not in stores and sid in known]
    for sid in added:
        stores[sid] = Store(sid, *known[sid])
    return added


def extract(args) -> dict:
    """Download + parse + filter every chain. Returns everything load/sanity needs."""
    branch_rows: list[tuple] = []
    selected: dict[str, list[int]] = {}
    chain_stats: dict[str, dict] = {}
    codes_by_chain: dict[str, set[str]] = {}
    price_data: list[tuple[config.Chain, int, dict[str, PriceRecord]]] = []
    bs_report: dict[str, list] = {}

    for chain in config.CHAINS:
        t0 = time.monotonic()
        price_path, store_path = acquire(chain, args)
        stores = load_stores(store_path) if store_path else {}
        added = add_known_stores(chain.key, stores)
        if added:
            log.warning("%s: saved details used for stores %s", chain.key, added)
        bs_stores = {sid: s for sid, s in stores.items() if store_in_beer_sheva(chain.key, s)}
        log.info("%s: %d stores, %d in Beer Sheva", chain.key, len(stores), len(bs_stores))
        if not bs_stores:
            cities = Counter(s.city for s in stores.values()).most_common(15)
            raise SchemaError(f"{chain.key}: no Beer Sheva stores found. Top cities: {cities}")

        by_store, stats = scan_prices(price_path, set(bs_stores))
        chosen = select_branches(chain.key, by_store)
        log.info("%s: %s rows scanned in %.0fs, selected stores %s",
                 chain.key, f"{stats.total_rows:,}", time.monotonic() - t0, chosen)

        chain_stats[chain.key] = stats.to_dict()
        selected[chain.key] = chosen
        codes_by_chain[chain.key] = set()
        bs_report[chain.key] = [
            {"store_id": sid, "items": len(by_store[sid]), "name": bs_stores[sid].name,
             "address": bs_stores[sid].address, "selected": sid in chosen}
            for sid in sorted(by_store, key=lambda s: -len(by_store[s]))
        ]
        for sid in chosen:
            st = bs_stores[sid]
            branch_rows.append((f"{chain.key}-{sid}", chain.key, chain.name_he, sid,
                                st.name, st.address, st.city, len(by_store[sid])))
            codes_by_chain[chain.key].update(by_store[sid])
            price_data.append((chain, sid, by_store[sid]))
        del by_store  # free the non-selected stores

    rows_loaded = sum(len(items) for _, _, items in price_data)
    return {
        "branch_rows": branch_rows, "selected": selected, "chain_stats": chain_stats,
        "price_data": price_data, "rows_loaded": rows_loaded,
        "report": {
            "beer_sheva_stores": bs_report, "chain_stats": chain_stats,
            "overlap": overlap_report(codes_by_chain), "rows_loaded": rows_loaded,
            # ~150 B/row heap + unique btree + trigram gin ≈ 350 B/row (rough; real size checked in DB)
            "estimated_mb": rows_loaded * 350 / 1024**2,
        },
    }


def iter_price_rows(price_data) -> Iterator[tuple]:
    for chain, sid, items in price_data:
        branch_id = f"{chain.key}-{sid}"
        for code, r in items.items():
            yield (code, branch_id, chain.key, r.name, r.manufacturer, r.price, r.unit_qty,
                   r.quantity, r.unit_of_measure, r.is_weighted, r.updated, r.last_sale)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Sal Hacham nightly price pipeline")
    p.add_argument("--dry-run", action="store_true", help="parse + report only, no database")
    p.add_argument("--local-dir", type=Path, help="use manually downloaded CSVs from this folder")
    p.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data", help="download folder")
    p.add_argument("--reuse-downloads", action="store_true", help="skip download if file exists")
    p.add_argument("--report", type=Path, default=None, help="write JSON report here")
    args = p.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):  # Hebrew store names on Windows consoles
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    source_updated_at = fetch_source_updated_at()
    log.info("Kaggle dataset last updated: %s", source_updated_at)

    if args.dry_run:
        ex = extract(args)
        result = sanity.run_checks(ex["chain_stats"], ex["selected"], ex["rows_loaded"],
                                   source_updated_at=source_updated_at)
        _finish_report(args, ex["report"], result)
        return 0 if result.passed else 1

    url = os.environ.get("DATABASE_URL")
    if not url:
        log.error("DATABASE_URL not set (use --dry-run to run without a database)")
        return 2
    db = Db(url)
    try:
        if not db.acquire_lock():  # C1
            log.error("another pipeline run holds the lock; exiting")
            return 3
        db.ensure_schema()
        run_id = db.start_run()
        try:
            previous = db.previous_success()
            ex = extract(args)
            rows = db.load_staging(ex["branch_rows"], iter_price_rows(ex["price_data"]))
            db_bytes = db.db_bytes()
            ex["report"]["db_mb"] = db_bytes / 1024**2
            result = sanity.run_checks(ex["chain_stats"], ex["selected"], rows, previous,
                                       db_bytes, source_updated_at)
            stats = {"sanity": result.to_dict(), **ex["report"]}
            finish = dict(source_updated_at=source_updated_at, rows_loaded=rows,
                          branch_count=len(ex["branch_rows"]), stats=stats)
            _finish_report(args, ex["report"], result)
            if not result.passed:
                db.finish_run(run_id, "failed_sanity", **finish, error="sanity check failed")
                log.error("SANITY FAILED — no swap; site keeps serving previous data (W8)")
                return 1
            db.swap_and_finish(run_id, **finish)
            log.info("swap complete: %s rows live", f"{rows:,}")
            return 0
        except Exception as exc:
            db.finish_run(run_id, "error", source_updated_at=source_updated_at,
                          error=f"{type(exc).__name__}: {exc}"[:2000])
            raise
    finally:
        db.close()


def _finish_report(args, report: dict, result: sanity.SanityResult) -> None:
    print_report(report)
    print("\n=== Sanity ===\n" + result.summary())
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({**report, "sanity": result.to_dict()},
                                          ensure_ascii=False, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
