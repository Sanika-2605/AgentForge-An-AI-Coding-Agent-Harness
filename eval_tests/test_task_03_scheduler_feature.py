"""Objective evaluation tests for Task 03: DAG scheduler features."""

import pytest

from taskflow.scheduler import (
    CycleError,
    TaskNode,
    UnknownDependencyError,
    calculate_critical_path,
    find_parallel_batches,
    resolve_execution_order,
)


def test_empty_inputs():
    assert resolve_execution_order([]) == []
    assert find_parallel_batches([]) == []
    assert calculate_critical_path([]) == (0, [])


def test_deterministic_topological_order():
    tasks = [
        TaskNode("deploy", 2, ("test",)),
        TaskNode("build", 3, ("compile",)),
        TaskNode("compile", 2),
        TaskNode("lint", 1),
        TaskNode("test", 4, ("build", "lint")),
    ]
    assert resolve_execution_order(tasks) == ["compile", "build", "lint", "test", "deploy"]


def test_validation_errors():
    with pytest.raises(ValueError):
        resolve_execution_order([TaskNode("a", 1), TaskNode("a", 2)])
    with pytest.raises(ValueError):
        resolve_execution_order([TaskNode("a", -3)])
    with pytest.raises(UnknownDependencyError):
        resolve_execution_order([TaskNode("a", 1, ("missing",))])


def test_cycle_detection_names_nodes():
    tasks = [
        TaskNode("a", 1, ("c",)),
        TaskNode("b", 1, ("a",)),
        TaskNode("c", 1, ("b",)),
        TaskNode("ok", 1),
    ]
    with pytest.raises(CycleError) as exc_info:
        resolve_execution_order(tasks)
    msg = str(exc_info.value)
    assert any(node in msg for node in ("a", "b", "c"))


def test_parallel_batches():
    tasks = [
        TaskNode("d", 1, ("b", "c")),
        TaskNode("c", 1, ("a",)),
        TaskNode("b", 1, ("a",)),
        TaskNode("a", 1),
        TaskNode("z", 1),
    ]
    assert find_parallel_batches(tasks) == [["a", "z"], ["b", "c"], ["d"]]


def test_critical_path_diamond_and_tiebreak():
    tasks = [
        TaskNode("start", 2),
        TaskNode("left", 5, ("start",)),
        TaskNode("right", 5, ("start",)),
        TaskNode("end", 3, ("left", "right")),
        TaskNode("side", 4),
    ]
    total, path = calculate_critical_path(tasks)
    assert total == 10
    assert path == ["start", "left", "end"]


def test_critical_path_zero_duration_and_disconnected():
    tasks = [
        TaskNode("alpha", 0),
        TaskNode("beta", 3),
        TaskNode("gamma", 4, ("beta",)),
    ]
    assert calculate_critical_path(tasks) == (7, ["beta", "gamma"])
