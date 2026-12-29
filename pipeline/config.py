"""Pipeline configuration — chains, Kaggle source, filters and sanity thresholds.

Everything tunable lives here so etl.py / sanity.py stay free of magic values.
"""
from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Source dataset (Kaggle — Open Israeli Supermarkets, CC BY-NC-SA 3.0 IGO)
# ---------------------------------------------------------------------------
KAGGLE_OWNER = "erlichsefi"
KAGGLE_DATASET = "israeli-supermarkets-2024"
KAGGLE_API = "https://www.kaggle.com/api/v1"


@dataclass(frozen=True)
class Chain:
    key: str            # our stable id, used in branch_id ("shufersal-123")
    name_he: str        # display name
    price_file: str     # path inside the Kaggle dataset
    store_file: str     # path inside the Kaggle dataset (holds city per store)


CHAINS: tuple[Chain, ...] = (
    Chain("shufersal", "שופרסל",
          "shufersal/price_full_file_shufersal.csv",
          "shufersal/store_file_shufersal.csv"),
    Chain("rami_levy", "רמי לוי",
          "ramilevy/price_full_file_rami_levy.csv",
          "ramilevy/store_file_rami_levy.csv"),
    Chain("yohananof", "יוחננוף",
          "yohananof/price_full_file_yohananof.csv",
          "yohananof/store_file_yohananof.csv"),
)

# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------
# Store files use either a Hebrew city name or the CBS locality code (9000).
# Names are compared after normalize_city() (lower-case, no spaces/dashes/quotes).
BEER_SHEVA_CITY_NAMES = {"בארשבע", "beersheva", "beersheba", "bersheva"}
BEER_SHEVA_CITY_CODES = {"9000"}

# Some chains leave City empty / "0" (Yohananof, verified 2026-11-11). Then the store
# name or address is searched for a Beer Sheva name. Stores that can't be identified
# that way (e.g. a mall name) can be added here by hand, per chain.
EXTRA_BEER_SHEVA_STORE_IDS: dict[str, list[int]] = {
    "shufersal": [],
    "rami_levy": [],
    "yohananof": [42],  # "קניון הבאר", Ramot — city field is "0" and name lacks the city
}

# D3 — ItemType per the price-transparency regulations: 1 = manufacturer barcode,
# 0 = chain-internal code. Day 1 report prints the observed distribution so this
# can be verified against real data.
MANUFACTURER_ITEMTYPES = {"1"}

# W4 (appendix) — "central" = branches with the most products.
BRANCHES_PER_CHAIN = 3

# Once Day 1 discovery has run, pin the chosen store ids here so the branch list
# shown to users doesn't shift from night to night. Empty list → auto-select.
# Chosen 2026-11-11 from the Day-1 dry run (largest Beer Sheva stores by product count).
PINNED_STORE_IDS: dict[str, list[int]] = {
    "shufersal": [35, 65, 222],   # יוניברס וולפסון, דיל צ'ורלי, דיל רמות ב'
    "rami_levy": [27, 63, 711],   # עמק שרה, ביג דרך חברון, רגר יעקב כהן
    "yohananof": [40, 42],        # באר שבע, קניון הבאר
}

# Fallback details for the pinned stores: store_id → (name, address, city), copied from
# the store files of 2026-11-11. Kaggle sometimes publishes a day without a chain's store
# file (Rami Levy, 2026-12-28). Only names and addresses live here — never prices.
# When PINNED_STORE_IDS changes, update this too.
KNOWN_STORES: dict[str, dict[int, tuple[str, str, str]]] = {
    "shufersal": {
        35: ("יוניברס באר שבע וולפסון", "רח' וולפסון 13", "9000"),
        65: ("דיל ב\"ש- צ'ורלי", "אורגים פינת ב.ג", "9000"),
        222: ("דיל רמות ב\"ש ב'", "הערים התאומות 28", "9000"),
    },
    "rami_levy": {
        27: ("באר שבע", "הע\"ל 7 עמק שרה", "9000"),
        63: ("ביג באר שבע החדש", "דרך חברון 21", "9000"),
        711: ("רגר באר שבע", "יעקב כהן 12", "9000"),
    },
    "yohananof": {
        40: ("באר שבע", "unknown", "9000"),
        42: ("קניון הבאר", "unknown", "9000"),
    },
}

# ---------------------------------------------------------------------------
# Sanity thresholds (see sanity.py)
# ---------------------------------------------------------------------------
MAX_ORPHAN_RATE = 0.05          # D2 — rows with no store id after forward-fill
MAX_INVALID_RATE = 0.05         # rows dropped by validation, per chain
MAX_ROW_COUNT_DROP = 0.50       # vs previous successful run
MAX_DB_BYTES = 900 * 1024**2    # Neon free tier is 1 GB; staging + live + previous coexist
STALE_SOURCE_DAYS = 7           # warn if Kaggle dataset itself hasn't updated

ADVISORY_LOCK_ID = 7_290_001    # C1 — belt-and-braces on top of the Actions concurrency group
