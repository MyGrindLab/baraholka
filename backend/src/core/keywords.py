"""Keyword matching, and the ids that stand in for keywords in Telegram buttons."""

import hashlib
import re

MIN_KEYWORD_LENGTH = 2
MAX_KEYWORD_LENGTH = 50

# Shorter stems only match whole words: "кот" must not match "который".
MIN_PREFIX_LENGTH = 4

# Buttons sent before ids were used carry the keyword cut to this many characters.
LEGACY_KEYWORD_LENGTH = 30


def tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def keyword_id(keyword: str) -> str:
    """Short id for callback_data, which Telegram limits to 64 bytes."""
    return hashlib.sha256(keyword.encode()).hexdigest()[:16]


def find_keyword(token: str, keywords: list[str]) -> str | None:
    """Resolve a button's id, or the raw keyword carried by an older button."""
    for keyword in keywords:
        if token in (keyword_id(keyword), keyword):
            return keyword

    if len(token) == LEGACY_KEYWORD_LENGTH:
        for keyword in keywords:
            if keyword.startswith(token):
                return keyword

    return None
