"""Spelling corrections made by the LLM, reported back so the user can spot a wrong one.

The LLM returns the typed words next to the corrected name. It is untrusted output, so the
typed words are only passed on when they really appear in what the user wrote.
"""
from __future__ import annotations

import re

from app.models.schemas import GroceryItem

_LEADING_QTY = re.compile(r"^[\d.,/½¼]+\s*")
_QUOTES = str.maketrans({"׳": "'", "״": '"', "’": "'", "“": '"', "”": '"'})


def _norm(s: str) -> str:
    return " ".join(s.translate(_QUOTES).split())


def typed_as(item: GroceryItem, user_text: str) -> str | None:
    """The user's own spelling, if `item.name` corrects it. None when nothing was corrected."""
    if not item.original:
        return None
    typed = _LEADING_QTY.sub("", _norm(item.original))
    name = _norm(item.name)
    if not typed or typed not in _norm(user_text):
        return None
    typed_words = typed.split()
    # Every word of the name was typed as is: at most a quantity or a leading "ו" was dropped.
    if all(w in typed_words or f"ו{w}" in typed_words for w in name.split()):
        return None
    return typed


def with_corrections(items: list[GroceryItem], user_text: str) -> list[GroceryItem]:
    return [i.model_copy(update={"original": typed_as(i, user_text)}) for i in items]
