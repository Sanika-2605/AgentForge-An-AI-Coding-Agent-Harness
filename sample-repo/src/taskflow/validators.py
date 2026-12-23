"""Input validation helpers (deliberately incomplete for benchmarking)."""

from __future__ import annotations

import re


def validate_email(email: str) -> bool:
    """Return True if email is a valid email address.

    Expected rules:
    - Must be a str with no leading/trailing or internal whitespace.
    - Total length <= 254 characters; local part 1..64; domain <= 253.
    - Exactly one '@' separating local part and domain.
    - Local part cannot start/end with '.' or contain '..'.
    - Local part allows ASCII letters, digits, and . _ % + -
    - Domain must contain at least one '.', no empty labels ('..'), no label
      starting/ending with '-', each label 1..63 chars (ASCII letters, digits, '-'),
      and final TLD must be alphabetic with length >= 2.
    """
    if not isinstance(email, str):
        return False
    # BUG: overly permissive regex
    return bool(re.match(r"^[^@]+@[^@]+\.[^@]+$", email))


def validate_password(password: str, username: str | None = None) -> list[str]:
    """Validate password strength and return a list of violation messages.

    Returns an empty list when valid. Expected rules:
    - Must be a str (if not, return ["Password must be a string"]).
    - Length between 10 and 128 characters inclusive.
    - Must contain no whitespace characters.
    - Must include at least one uppercase ASCII letter.
    - Must include at least one lowercase ASCII letter.
    - Must include at least one digit.
    - Must include at least one special character (non-alphanumeric ASCII punctuation).
    - If username is provided and len(username) >= 3, password must not contain
      username as a case-insensitive substring.
    """
    errors: list[str] = []
    if len(password) < 6:
        errors.append("Password too short")
    return errors


def validate_slug(slug: str) -> bool:
    """Return True if slug is a valid URL-safe lowercase slug.

    Expected rules:
    - Must be a non-empty str with length <= 64.
    - Only lowercase ASCII letters (a-z), digits (0-9), and single hyphens (-).
    - Must not start or end with a hyphen.
    - Must not contain consecutive hyphens ('--').
    """
    if not isinstance(slug, str) or not slug:
        return False
    # BUG: allows uppercase, leading/trailing hyphens, double hyphens
    return bool(re.match(r"^[A-Za-z0-9-]+$", slug))


def validate_port_range(start: int, end: int) -> tuple[int, int]:
    """Validate and return an inclusive TCP/UDP port range.

    Expected rules:
    - Both start and end must be strict ints (reject bool, float, str, None) -> TypeError.
    - Both ports must be within [1, 65535] -> ValueError.
    - start must be <= end -> ValueError.
    """
    # BUG: accepts bool, float, out-of-range, and inverted ranges
    if start > end:
        raise ValueError("Invalid range")
    return (int(start), int(end))
