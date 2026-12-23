"""DAG task scheduler utilities (deliberately incomplete for benchmarking)."""

from __future__ import annotations

from dataclasses import dataclass, field


class SchedulerError(Exception):
    """Base exception for task scheduling errors."""


class CycleError(SchedulerError):
    """Raised when task dependencies contain a cycle."""


class UnknownDependencyError(SchedulerError):
    """Raised when a task depends on an unknown task name."""


@dataclass(frozen=True)
class TaskNode:
    """Represents a schedulable unit of work."""

    name: str
    duration: int = 0
    depends_on: tuple[str, ...] = field(default_factory=tuple)


def resolve_execution_order(tasks: list[TaskNode]) -> list[str]:
    """Return a deterministic topological ordering of task names.

    Requirements:
    - Reject duplicate task names with ValueError.
    - Reject negative task durations with ValueError.
    - Reject dependencies referencing missing task names with UnknownDependencyError.
    - Detect dependency cycles and raise CycleError (message should include cycle node name(s)).
    - Tie-break simultaneously ready tasks lexicographically by task name.
    - Return [] for empty input.
    """
    raise NotImplementedError("resolve_execution_order is not yet implemented")


def find_parallel_batches(tasks: list[TaskNode]) -> list[list[str]]:
    """Group tasks into earliest-execution parallel waves.

    Requirements:
    - Reuse the same validation as resolve_execution_order.
    - Each batch contains all tasks whose dependencies finished in earlier batches.
    - Sort task names alphabetically within each batch.
    - Return [] for empty input.
    """
    raise NotImplementedError("find_parallel_batches is not yet implemented")


def calculate_critical_path(tasks: list[TaskNode]) -> tuple[int, list[str]]:
    """Compute the critical path (longest total duration) through the DAG.

    Requirements:
    - Reuse the same validation as resolve_execution_order.
    - Return (total_duration, path_of_task_names).
    - For empty input return (0, []).
    - Handle disconnected graphs and zero-duration tasks.
    - If multiple paths tie for the maximum duration, prefer the lexicographically
      smallest path tuple.
    """
    raise NotImplementedError("calculate_critical_path is not yet implemented")
