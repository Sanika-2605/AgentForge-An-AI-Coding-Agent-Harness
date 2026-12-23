"""Basic smoke test that passes on the initial sample repository."""

from taskflow import __version__
from taskflow.string_utils import normalize_whitespace


def test_package_version():
    assert __version__ == "0.1.0"


def test_normalize_whitespace_basic():
    assert normalize_whitespace("  hello   world \t ") == "hello world"
