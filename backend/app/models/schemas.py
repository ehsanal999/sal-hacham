"""Pydantic models — the contract for every request, response and LLM output.

LLM output is untrusted (Zone C): it is only accepted after passing `ParsedList`.
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# Parse list (W1) — Section 17
# ---------------------------------------------------------------------------
Unit = Literal["יח'", 'ק"ג', "גרם", "ליטר", 'מ"ל']

# Harmless spelling variants an LLM produces for the same unit. Anything not listed
# still fails validation — this only normalizes, it doesn't loosen the schema.
_UNIT_ALIASES: dict[str, str] = {
    "יח": "יח'", "יחידה": "יח'", "יחידות": "יח'", "units": "יח'", "unit": "יח'",
    "קג": 'ק"ג', "ק״ג": 'ק"ג', "קילו": 'ק"ג', "קילוגרם": 'ק"ג', "kg": 'ק"ג',
    "גר": "גרם", "גר'": "גרם", "g": "גרם",
    "ל": "ליטר", "ל'": "ליטר", "l": "ליטר",
    "מל": 'מ"ל', "מ״ל": 'מ"ל', "ml": 'מ"ל',
    "יח׳": "יח'",
}


class GroceryItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=100)
    qty: float = Field(default=1.0, gt=0, le=1000)
    unit: Unit = "יח'"
    # What the user typed, when `name` is a spelling correction of it; otherwise None.
    original: str | None = Field(default=None, max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def _strip_name(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("unit", mode="before")
    @classmethod
    def _normalize_unit(cls, v):
        if v is None or v == "":
            return "יח'"
        if isinstance(v, str):
            s = v.strip()
            return _UNIT_ALIASES.get(s, _UNIT_ALIASES.get(s.lower(), s))
        return v

    @field_validator("qty", mode="before")
    @classmethod
    def _default_qty(cls, v):
        return 1.0 if v is None or v == "" else v


class ParsedList(BaseModel):
    """Validated LLM output. Empty is allowed: the input may hold no groceries at all."""
    model_config = ConfigDict(extra="ignore")

    items: list[GroceryItem] = Field(default_factory=list, max_length=50)


_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁦-⁩]")


UNITS: tuple[str, ...] = get_args(Unit)

# The same contract as ParsedList, handed to the LLM APIs as a structured-output
# schema, so a unit outside the enum (e.g. 'ק"g') can't be generated in the first place.
# Pydantic still validates the result: the schema narrows output, it doesn't replace checks.
PARSED_LIST_JSON_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    # First, so the model copies the typed word before it corrects it.
                    "original": {"type": "string"},
                    "name": {"type": "string"},
                    "qty": {"type": "number"},
                    "unit": {"type": "string", "enum": list(UNITS)},
                },
                "required": ["original", "name", "qty", "unit"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["items"],
    "additionalProperties": False,
}


class ParseListRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)

    @field_validator("text")
    @classmethod
    def _clean(cls, v: str) -> str:
        # Drop control and bidi-override characters: invisible to the user, but they can
        # hide text from a reviewer of the input or split words the LLM should see whole.
        v = _CONTROL_CHARS.sub("", v).replace("\r\n", "\n").replace("\r", "\n")
        if not v.strip():
            raise ValueError("text is blank")
        return v


class ParseListResponse(BaseModel):
    items: list[GroceryItem]
    provider: str               # which LLM answered ("groq" / "gemini")
    prompt_version: str
    cached: bool = False        # served from the in-memory cache, no LLM call


# ---------------------------------------------------------------------------
# Search (W2 / W4)
# ---------------------------------------------------------------------------
class ProductSuggestion(BaseModel):
    itemcode: str
    name: str
    manufacturer: str | None
    chain_count: int            # how many chains carry it (of the selectable branches)
    branch_count: int
    min_price: Decimal
    max_price: Decimal
    image_url: str | None = None   # Open Food Facts picture, when there is one


class SearchResponse(BaseModel):
    query: str
    results: list[ProductSuggestion]


# ---------------------------------------------------------------------------
# Branches
# ---------------------------------------------------------------------------
class Branch(BaseModel):
    branch_id: str
    chain: str
    chain_name: str
    store_id: int
    name: str | None
    address: str | None
    item_count: int


class BranchesResponse(BaseModel):
    branches: list[Branch]


# ---------------------------------------------------------------------------
# Freshness (W6 / B4)
# ---------------------------------------------------------------------------
FreshnessStatus = Literal["ok", "warning", "blocked", "unknown"]


class Freshness(BaseModel):
    status: FreshnessStatus
    last_update: datetime | None        # when the Kaggle dataset was last updated
    last_pipeline_run: datetime | None  # when our pipeline last loaded it successfully
    age_days: float | None
    message: str | None                 # Hebrew, shown to the user when not "ok"


# ---------------------------------------------------------------------------
# Compare (W3)
# ---------------------------------------------------------------------------
class BasketItem(BaseModel):
    itemcode: str = Field(pattern=r"^[0-9]{13}$")
    qty: float = Field(gt=0, le=99)


class CompareRequest(BaseModel):
    items: list[BasketItem] = Field(min_length=1, max_length=50)
    branch_ids: list[str] = Field(min_length=1, max_length=10)

    @field_validator("branch_ids")
    @classmethod
    def _unique_branches(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))


class BranchPrice(BaseModel):
    branch_id: str
    unit_price: Decimal
    line_total: Decimal                 # B2 — unit_price × qty
    price_update_date: datetime         # B4 — shown as information only
    price_age_days: int


class CompareRow(BaseModel):
    itemcode: str
    name: str
    qty: float
    prices: list[BranchPrice]           # only branches that carry the product
    missing_branch_ids: list[str]       # B1 — empty for comparable rows


class BranchTotal(BaseModel):
    branch_id: str
    total: Decimal                      # sum of comparable rows only (B1)


class CompareResponse(BaseModel):
    branches: list[Branch]
    comparable: list[CompareRow]
    not_comparable: list[CompareRow]
    totals: list[BranchTotal]           # empty when nothing is comparable (W11)
    cheapest_branch_id: str | None
    freshness: Freshness


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: bool
    llm_providers: list[str]
    freshness: Freshness
