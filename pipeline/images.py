"""Weekly product images: Open Food Facts (and its sister projects) → product_images.

    products export (.csv.gz) → stream → keep barcodes we sell → https image URL → replace table

Uses the bulk exports, as Open Food Facts asks for anything beyond a few hundred products.
Only the URL is stored; browsers load the picture from the project's own image server.
Images are CC BY-SA 3.0 and credited in the site's footer. Images are optional: the API
works without this table, and a failed run keeps last week's images.

Usage (from repo root):
    python -m pipeline.images             # refresh the table
    python -m pipeline.images --dry-run   # count matches, don't write
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import logging
import os
import re
import sys
from collections.abc import Iterable, Iterator

from pipeline.etl import _allow_large_fields, load_dotenv, normalize_barcode

log = logging.getLogger("pipeline.images")

# In order of preference: the first source that has a barcode wins.
SOURCES = {
    "food": "https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz",
    "beauty": "https://static.openbeautyfacts.org/data/en.openbeautyfacts.org.products.csv.gz",
    "products": "https://static.openproductsfacts.org/data/en.openproductsfacts.org.products.csv.gz",
}
USER_AGENT = "SalHacham/1.0 (https://github.com/ehsanal999/sal-hacham)"
# The URLs end up in <img src>, so only the projects' own image servers are accepted
# (the site's Content-Security-Policy allows the same hosts).
IMAGE_URL_RE = re.compile(
    r"https://images\.open(?:food|beauty|products)facts\.org/images/products/[\w./-]+\.jpg")
MAX_COUNT_DROP = 0.50   # vs the current table: a truncated export must not wipe the images

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS product_images (
    itemcode   char(13) PRIMARY KEY CHECK (itemcode ~ '^[0-9]{13}$'),
    image_url  text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
)
"""


def iter_images(lines: Iterable[str]) -> Iterator[tuple[str, str]]:
    """(13-digit barcode, image URL) for every export row that has both."""
    _allow_large_fields()
    # The export is plain tab-separated text: quotes are ordinary characters in it.
    reader = csv.reader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)
    header = next(reader, [])
    try:
        i_code, i_img = header.index("code"), header.index("image_small_url")
    except ValueError:
        raise RuntimeError(f"export has no code/image_small_url column, header starts {header[:5]}") from None
    for row in reader:
        if len(row) <= max(i_code, i_img):
            continue
        url = row[i_img].strip()
        if not url or not IMAGE_URL_RE.fullmatch(url):
            continue
        code = normalize_barcode(row[i_code])
        if code:
            yield code, url


def fetch_images(url: str, wanted: set[str]) -> dict[str, str]:
    import requests

    found: dict[str, str] = {}
    with requests.get(url, stream=True, timeout=(30, 120), headers={"User-Agent": USER_AGENT}) as resp:
        resp.raise_for_status()
        resp.raw.decode_content = False   # the file itself is gzip; don't unpack it twice
        with gzip.GzipFile(fileobj=resp.raw) as gz:
            for code, img in iter_images(io.TextIOWrapper(gz, encoding="utf-8", errors="replace", newline="\n")):
                if code in wanted:
                    found[code] = img
    return found


def collect(wanted: set[str]) -> dict[str, str]:
    images: dict[str, str] = {}
    for name, url in SOURCES.items():
        try:
            found = fetch_images(url, wanted)
        except Exception as exc:
            if name == "food":      # nearly all the images: without it, keep last week's table
                raise
            log.warning("%s export skipped: %s: %s", name, type(exc).__name__, exc)
            continue
        log.info("%s: images for %s of our products", name, f"{len(found):,}")
        images = {**found, **images}
    return images


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Refresh product images")
    ap.add_argument("--dry-run", action="store_true", help="count matches, don't write")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        log.error("DATABASE_URL not set")
        return 2

    import psycopg
    connect = lambda: psycopg.connect(url, autocommit=True, connect_timeout=30,  # noqa: E731
                                      application_name="sal-hacham-images")
    with connect() as conn:
        wanted = {r[0] for r in conn.execute("SELECT DISTINCT itemcode FROM prices")}
    log.info("%s products in the database", f"{len(wanted):,}")

    images = collect(wanted)      # minutes of downloading: no connection is held open meanwhile
    log.info("total: %s images (%.0f%% of products)", f"{len(images):,}",
             100 * len(images) / max(1, len(wanted)))
    if args.dry_run:
        return 0

    with connect() as conn:
        conn.execute(TABLE_SQL)
        before = conn.execute("SELECT count(*) FROM product_images").fetchone()[0]
        if not images or len(images) < before * (1 - MAX_COUNT_DROP):
            log.error("only %d images, had %d: keeping the current table", len(images), before)
            return 1
        with conn.transaction():
            conn.execute("DELETE FROM product_images")
            with conn.cursor() as cur, cur.copy("COPY product_images (itemcode, image_url) FROM STDIN") as cp:
                for row in images.items():
                    cp.write_row(row)
    log.info("saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
