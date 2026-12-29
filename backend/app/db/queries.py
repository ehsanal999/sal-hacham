"""All SQL lives here. Parameterized queries only — user input never touches the SQL text.

Reads go to `prices` / `branches`, which the pipeline replaces atomically (D4), so a
query sees either the old table or the new one, never a mix.
"""
from __future__ import annotations

import logging

import psycopg

log = logging.getLogger(__name__)

LATEST_SUCCESSFUL_RUN = """
SELECT source_updated_at, finished_at
FROM pipeline_runs
WHERE status = 'success'
ORDER BY finished_at DESC
LIMIT 1
"""

ALL_BRANCHES = """
SELECT branch_id, chain, chain_name, store_id, name, address, item_count
FROM branches
ORDER BY chain, item_count DESC
"""

BRANCHES_BY_ID = """
SELECT branch_id, chain, chain_name, store_id, name, address, item_count
FROM branches
WHERE branch_id = ANY(%(ids)s)
"""

# W2/W4. One row per barcode (names differ between chains, so the most common
# spelling wins). Ranking: exact barcode, then names containing every search word,
# then names that *start* with the query ("חלב" → milk, not "ריטר חלב" chocolate),
# then how many chains carry it (more chains = more comparable), then similarity.
SEARCH_PRODUCTS = """
SELECT itemcode,
       mode() WITHIN GROUP (ORDER BY item_name)    AS name,
       mode() WITHIN GROUP (ORDER BY manufacturer) AS manufacturer,
       count(DISTINCT chain)                       AS chain_count,
       count(*)                                    AS branch_count,
       min(price)                                  AS min_price,
       max(price)                                  AS max_price
FROM prices
WHERE item_name ILIKE ALL(%(patterns)s)
   OR %(q)s <%% item_name
   OR itemcode = %(code)s
GROUP BY itemcode
ORDER BY bool_or(itemcode = %(code)s) DESC,
         bool_or(item_name ILIKE ALL(%(patterns)s)) DESC,
         bool_or(item_name ILIKE %(prefix)s) DESC,
         count(DISTINCT chain) DESC,
         max(word_similarity(%(q)s, item_name)) DESC,
         count(*) DESC,
         itemcode
LIMIT %(limit)s
"""

PRODUCT_IMAGES = "SELECT itemcode, image_url FROM product_images WHERE itemcode = ANY(%(codes)s)"

# Every branch is fetched (not just the selected ones) so a product missing from all
# selected branches still gets a display name.
PRICES_FOR_ITEMS = """
SELECT itemcode, branch_id, item_name, price, price_update_date
FROM prices
WHERE itemcode = ANY(%(codes)s)
ORDER BY itemcode, branch_id
"""


def latest_successful_run(conn: psycopg.Connection) -> dict | None:
    return conn.execute(LATEST_SUCCESSFUL_RUN).fetchone()


def all_branches(conn: psycopg.Connection) -> list[dict]:
    return conn.execute(ALL_BRANCHES).fetchall()


def branches_by_id(conn: psycopg.Connection, ids: list[str]) -> list[dict]:
    return conn.execute(BRANCHES_BY_ID, {"ids": ids}).fetchall()


def like_escape(token: str) -> str:
    return token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_products(conn: psycopg.Connection, q: str, limit: int) -> list[dict]:
    tokens = q.split()[:8]
    patterns = [f"%{like_escape(t)}%" for t in tokens]
    code = q if q.isdigit() and len(q) == 13 else None
    prefix = f"{like_escape(tokens[0])}%" if tokens else "%"
    return conn.execute(SEARCH_PRODUCTS, {"q": q, "patterns": patterns, "prefix": prefix,
                                          "code": code, "limit": limit}).fetchall()


def product_images(conn: psycopg.Connection, codes: list[str]) -> dict[str, str]:
    """Barcode → image URL. Pictures are optional: any problem means none, never an error
    (e.g. the table doesn't exist until pipeline.images has run once)."""
    try:
        rows = conn.execute(PRODUCT_IMAGES, {"codes": codes}).fetchall()
    except psycopg.Error as e:
        log.warning("product images unavailable: %s", type(e).__name__)
        return {}
    return {r["itemcode"]: r["image_url"] for r in rows}


def prices_for_items(conn: psycopg.Connection, codes: list[str]) -> list[dict]:
    return conn.execute(PRICES_FOR_ITEMS, {"codes": codes}).fetchall()
