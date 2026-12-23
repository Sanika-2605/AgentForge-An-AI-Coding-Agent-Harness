"""String and text processing helpers (correctly implemented; target for test coverage task)."""

from __future__ import annotations

import re


def truncate_words(text: str, max_length: int, ellipsis: str = "...") -> str:
    """Truncate text to at most max_length characters without splitting words when possible."""
    if max_length < 0:
        raise ValueError("max_length must be non-negative")
    if len(text) <= max_length:
        return text
    if max_length <= len(ellipsis):
        return ellipsis[:max_length]
    cutoff = max_length - len(ellipsis)
    if text[cutoff] == " ":
        return text[:cutoff].rstrip() + ellipsis
    last_space = text.rfind(" ", 0, cutoff)
    if last_space > 0:
        return text[:last_space].rstrip() + ellipsis
    return text[:cutoff] + ellipsis


def normalize_whitespace(text: str) -> str:
    """Collapse runs of whitespace to single spaces and strip edges."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    return re.sub(r"\s+", " ", text).strip()


def mask_sensitive(value: str, visible_tail: int = 4, mask_char: str = "*") -> str:
    """Mask all but the last visible_tail characters of a sensitive string."""
    if visible_tail < 0:
        raise ValueError("visible_tail must be non-negative")
    if len(mask_char) != 1:
        raise ValueError("mask_char must be a single character")
    if not value:
        return ""
    if visible_tail == 0:
        return mask_char * len(value)
    if len(value) <= visible_tail:
        return value
    return (mask_char * (len(value) - visible_tail)) + value[-visible_tail:]


def parse_key_value_pairs(raw: str, separator: str = "=") -> dict[str, str]:
    """Parse semicolon- or newline-delimited key=value pairs into a dictionary.

    - Blank entries and lines starting with '#' are ignored.
    - Keys and values are stripped of surrounding whitespace.
    - Raises ValueError if an entry lacks the separator or has an empty key.
    """
    result: dict[str, str] = {}
    for entry in re.split(r"[;\n]+", raw):
        cleaned = entry.strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        if separator not in cleaned:
            raise ValueError(f"Missing separator '{separator}' in entry: {cleaned!r}")
        key, val = cleaned.split(separator, 1)
        key = key.strip()
        val = val.strip()
        if not key:
            raise ValueError(f"Empty key in entry: {cleaned!r}")
        result[key] = val
    return result
