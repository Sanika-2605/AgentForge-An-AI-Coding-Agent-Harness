"""Objective evaluation tests for Task 02: input validation."""

import pytest

from taskflow.validators import (
    validate_email,
    validate_password,
    validate_port_range,
    validate_slug,
)


@pytest.mark.parametrize(
    "email",
    [
        "alice@example.com",
        "first.last+tag@sub.example.co.uk",
        "user_123-abc@my-domain.org",
    ],
)
def test_valid_emails(email):
    assert validate_email(email) is True


@pytest.mark.parametrize(
    "email",
    [
        "",
        "not-an-email",
        "alice@example",
        "alice@example.c",
        ".alice@example.com",
        "alice.@example.com",
        "ali..ce@example.com",
        "alice@@example.com",
        "alice @example.com",
        " alice@example.com",
        "alice@-example.com",
        "alice@example-.com",
        "alice@ex..ample.com",
        ("a" * 65) + "@example.com",
        "a@" + ("b" * 64) + ".com",
        "a@" + ".".join(["b" * 60] * 4) + ".com",
        None,
        123,
    ],
)
def test_invalid_emails(email):
    assert validate_email(email) is False


def test_valid_password():
    assert validate_password("Str0ng!Pass#9", username="alice") == []


def test_password_non_string():
    errors = validate_password(None)  # type: ignore[arg-type]
    assert errors == ["Password must be a string"]


def test_password_multiple_violations():
    errors = validate_password("alice 1")
    assert len(errors) >= 3  # too short, whitespace, missing upper, missing special


def test_password_rejects_username_substring_case_insensitive():
    errors = validate_password("MyAlIcE123!@#", username="alice")
    assert len(errors) >= 1


def test_password_allows_short_username_lt_3():
    assert validate_password("Abcd1234!@", username="ab") == []


def test_password_length_upper_bound():
    too_long = "Aa1!" + ("x" * 125)
    assert len(validate_password(too_long)) >= 1
    exact_128 = "Aa1!" + ("x" * 124)
    assert validate_password(exact_128) == []


@pytest.mark.parametrize("slug", ["hello", "hello-world", "v2-release-2026", "a" * 64])
def test_valid_slugs(slug):
    assert validate_slug(slug) is True


@pytest.mark.parametrize(
    "slug",
    ["", "-leading", "trailing-", "double--hyphen", "UpperCase", "has space", "under_score", "café", "a" * 65, None],
)
def test_invalid_slugs(slug):
    assert validate_slug(slug) is False


def test_valid_port_range():
    assert validate_port_range(80, 443) == (80, 443)
    assert validate_port_range(1, 1) == (1, 1)
    assert validate_port_range(65535, 65535) == (65535, 65535)


@pytest.mark.parametrize("start,end", [(True, 80), (80, False), (80.0, 443), ("80", 443), (None, 80)])
def test_port_range_rejects_non_int(start, end):
    with pytest.raises(TypeError):
        validate_port_range(start, end)  # type: ignore[arg-type]


@pytest.mark.parametrize("start,end", [(0, 80), (80, 65536), (-1, 10), (443, 80)])
def test_port_range_rejects_invalid_bounds(start, end):
    with pytest.raises(ValueError):
        validate_port_range(start, end)
