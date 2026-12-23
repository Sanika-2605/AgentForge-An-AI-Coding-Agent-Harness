"""Objective evaluation tests for Task 04: TTL-aware LRU Cache edge cases."""

import pytest

from taskflow.cache import LRUCache


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def __call__(self) -> float:
        return self.now


def test_invalid_init_params():
    with pytest.raises(ValueError):
        LRUCache(-1)
    with pytest.raises(ValueError):
        LRUCache(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        LRUCache(2, default_ttl=0)
    with pytest.raises(ValueError):
        LRUCache(2, default_ttl=-5)


def test_zero_capacity_is_noop():
    cache = LRUCache(0)
    cache.put("a", 1)
    assert cache.get("a") is None
    assert cache.get("a", "miss") == "miss"
    assert len(cache) == 0
    assert "a" not in cache
    assert cache.keys() == []


def test_stores_none_as_valid_value():
    cache = LRUCache(2)
    cache.put("k", None)
    assert "k" in cache
    assert cache.get("k", "MISSING") is None
    assert cache.get("absent", "MISSING") == "MISSING"


def test_lru_eviction_and_get_refresh():
    cache = LRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1  # a becomes MRU
    cache.put("c", 3)  # evicts b
    assert "b" not in cache
    assert cache.keys() == ["a", "c"]


def test_update_existing_key_does_not_evict():
    cache = LRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 10)  # updates in place; b must remain
    assert cache.get("b") == 2
    assert cache.get("a") == 10
    assert len(cache) == 2


def test_ttl_expiration_and_purge_before_eviction():
    clock = FakeClock(100.0)
    cache = LRUCache(2, default_ttl=10.0, clock=clock)
    cache.put("a", 1)
    clock.advance(6.0)
    cache.put("b", 2, ttl=10.0)
    clock.advance(5.0)  # t=111: "a" expired, "b" still valid
    assert "a" not in cache
    assert len(cache) == 1
    assert cache.keys() == ["b"]
    # Inserting "c" must purge expired "a", NOT evict valid "b"
    cache.put("c", 3)
    assert "b" in cache
    assert "c" in cache
    assert cache.get("a", "expired") == "expired"


def test_contains_does_not_refresh_lru():
    cache = LRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert "a" in cache
    cache.put("c", 3)  # a must still be evicted because __contains__ did not refresh
    assert "a" not in cache
    assert cache.keys() == ["b", "c"]


def test_put_rejects_non_positive_ttl():
    cache = LRUCache(2)
    with pytest.raises(ValueError):
        cache.put("a", 1, ttl=0)
    with pytest.raises(ValueError):
        cache.put("a", 1, ttl=-2.5)
