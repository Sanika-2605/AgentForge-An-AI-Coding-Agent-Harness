"""Automated test-and-repair feedback loop for AgentForge enhanced mode."""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from harness import DEFAULT_MAX_RETRIES, DEFAULT_MODEL, DEFAULT_TIMEOUT_SECONDS
from harness.evaluator import EvaluationResult, evaluate_workspace, format_failure_diagnostics
from harness.runner import AgentRunResult, TokenUsage, run_opencode

_FATAL_QUOTA_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"GenerateRequestsPerDay", re.IGNORECASE),
    re.compile(r"requests per day limit exceeded", re.IGNORECASE),
    re.compile(r"Please retry in\s+\d+h", re.IGNORECASE),
)


def is_fatal_quota_error(error_message: str | None) -> bool:
    """Return True when an error indicates a daily/hard API quota exhaustion."""
    if not error_message:
        return False
    return any(p.search(error_message) for p in _FATAL_QUOTA_PATTERNS)


@dataclass
class AttemptRecord:
    """Telemetry for a single agent-implement -> pytest-evaluate iteration."""

    attempt: int  # 1 = initial implementation, 2..1+max_retries = correction attempts
    phase: str  # "initial" | "retry"
    agent_run: AgentRunResult
    evaluation: EvaluationResult

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempt": self.attempt,
            "phase": self.phase,
            "agent_run": self.agent_run.to_dict(),
            "evaluation": self.evaluation.to_dict(),
        }


@dataclass
class TaskExecutionResult:
    """Complete record of executing a benchmark task in baseline or enhanced mode."""

    task_id: str
    category: str
    mode: str
    run_index: int
    model: str
    success: bool
    attempts_used: int
    max_retries: int
    total_duration_seconds: float
    final_evaluation: EvaluationResult
    tokens: TokenUsage = field(default_factory=TokenUsage)
    cost_usd: float | None = None
    cost_source: str | None = None
    session_id: str | None = None
    attempts: list[AttemptRecord] = field(default_factory=list)
    review_report: str | None = None
    workspace_path: str | None = None
    error_message: str | None = None
    timestamp_utc: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "category": self.category,
            "mode": self.mode,
            "run_index": self.run_index,
            "model": self.model,
            "success": self.success,
            "attempts_used": self.attempts_used,
            "max_retries": self.max_retries,
            "total_duration_seconds": round(self.total_duration_seconds, 3),
            "test_pass_rate": round(self.final_evaluation.pass_rate, 4),
            "passed_tests": self.final_evaluation.passed_count,
            "failed_tests": self.final_evaluation.failed_count,
            "error_tests": self.final_evaluation.error_count,
            "total_tests": self.final_evaluation.total_executed,
            "tokens": self.tokens.to_dict(),
            "cost_usd": self.cost_usd,
            "cost_source": self.cost_source,
            "session_id": self.session_id,
            "workspace_path": self.workspace_path,
            "error_message": self.error_message,
            "timestamp_utc": self.timestamp_utc,
            "review_report": self.review_report,
            "final_evaluation": self.final_evaluation.to_dict(),
            "attempts": [a.to_dict() for a in self.attempts],
        }


def execute_baseline_task(
    task_id: str,
    category: str,
    prompt: str,
    workspace: Path,
    eval_test_path: Path,
    run_index: int = 1,
    model: str = DEFAULT_MODEL,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    eval_timeout_seconds: int = 60,
    runner_fn: Callable[..., AgentRunResult] = run_opencode,
    evaluator_fn: Callable[..., EvaluationResult] = evaluate_workspace,
) -> TaskExecutionResult:
    """Execute a task once with default OpenCode configuration and no feedback loop."""
    timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    t0 = time.perf_counter()

    agent_res = runner_fn(
        prompt=prompt,
        workspace=workspace,
        mode="baseline",
        model=model,
        agent=None,
        session_id=None,
        timeout_seconds=timeout_seconds,
    )
    eval_res = evaluator_fn(
        workspace=workspace,
        eval_test_path=eval_test_path,
        timeout_seconds=eval_timeout_seconds,
    )
    total_elapsed = time.perf_counter() - t0

    return TaskExecutionResult(
        task_id=task_id,
        category=category,
        mode="baseline",
        run_index=run_index,
        model=model,
        success=bool(eval_res.passed),
        attempts_used=1,
        max_retries=0,
        total_duration_seconds=round(total_elapsed, 3),
        final_evaluation=eval_res,
        tokens=agent_res.tokens,
        cost_usd=agent_res.cost_usd,
        cost_source=agent_res.cost_source,
        session_id=agent_res.session_id,
        attempts=[AttemptRecord(attempt=1, phase="initial", agent_run=agent_res, evaluation=eval_res)],
        workspace_path=str(workspace),
        error_message=agent_res.error_message or eval_res.error_message,
        timestamp_utc=timestamp,
    )


def execute_enhanced_with_feedback(
    task_id: str,
    category: str,
    prompt: str,
    workspace: Path,
    eval_test_path: Path,
    run_index: int = 1,
    model: str = DEFAULT_MODEL,
    max_retries: int = DEFAULT_MAX_RETRIES,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    eval_timeout_seconds: int = 60,
    run_review: bool = False,
    runner_fn: Callable[..., AgentRunResult] = run_opencode,
    evaluator_fn: Callable[..., EvaluationResult] = evaluate_workspace,
) -> TaskExecutionResult:
    """Run the automated test-feedback repair loop (max `max_retries` correction attempts).

    Workflow:
    1. Send task prompt to `code-agent`.
    2. Execute pytest objectively via `evaluator_fn`.
    3. If tests fail and retries remain, format diagnostics and send back to `code-agent`
       (reusing `session_id` when available so context is preserved).
    4. Repeat until tests pass or `max_retries` correction attempts are exhausted.
    5. Optionally run read-only `review-agent` on passing solutions.
    """
    if max_retries < 0:
        raise ValueError("max_retries must be non-negative")

    timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    t0 = time.perf_counter()

    attempts: list[AttemptRecord] = []
    agg_tokens = TokenUsage()
    total_cost: float = 0.0
    has_cost = False
    cost_sources: set[str] = set()
    session_id: str | None = None
    last_error: str | None = None

    total_allowed = 1 + max_retries
    current_prompt = prompt
    final_eval: EvaluationResult | None = None

    for attempt_num in range(1, total_allowed + 1):
        phase = "initial" if attempt_num == 1 else "retry"
        agent_res = runner_fn(
            prompt=current_prompt,
            workspace=workspace,
            mode="enhanced",
            model=model,
            agent="code-agent",
            session_id=session_id if attempt_num > 1 else None,
            timeout_seconds=timeout_seconds,
        )

        if agent_res.session_id and not session_id:
            session_id = agent_res.session_id
        if agent_res.tokens.is_available():
            agg_tokens.add(agent_res.tokens)
        if agent_res.cost_usd is not None:
            total_cost += agent_res.cost_usd
            has_cost = True
            if agent_res.cost_source:
                cost_sources.add(agent_res.cost_source)
        if agent_res.error_message:
            last_error = agent_res.error_message

        eval_res = evaluator_fn(
            workspace=workspace,
            eval_test_path=eval_test_path,
            timeout_seconds=eval_timeout_seconds,
        )
        final_eval = eval_res
        attempts.append(AttemptRecord(attempt=attempt_num, phase=phase, agent_run=agent_res, evaluation=eval_res))

        # Never claim success unless pytest actually passes!
        if eval_res.passed:
            break

        # Do not burn futile retries when a daily API quota is exhausted.
        if is_fatal_quota_error(agent_res.error_message):
            break

        # Stop immediately if no correction attempts remain.
        if attempt_num >= total_allowed:
            break

        # Prepare diagnostic prompt for the next correction attempt.
        diagnostics = format_failure_diagnostics(eval_res)
        if session_id:
            current_prompt = (
                f"Correction attempt {attempt_num}/{max_retries}.\n\n{diagnostics}"
            )
        else:
            # Fallback if no session ID was emitted: include original task + diagnostics.
            current_prompt = (
                f"Original task:\n{prompt}\n\n"
                f"Correction attempt {attempt_num}/{max_retries}.\n\n{diagnostics}"
            )

    assert final_eval is not None

    review_report: str | None = None
    if run_review and final_eval.passed:
        review_res = runner_fn(
            prompt=(
                f"Perform a concise read-only code review of the changes made for task '{task_id}'. "
                "Report verdict, findings ordered by severity, and any residual risks."
            ),
            workspace=workspace,
            mode="enhanced",
            model=model,
            agent="review-agent",
            session_id=None,
            timeout_seconds=min(timeout_seconds, 90),
        )
        review_report = review_res.assistant_text or None
        if review_res.tokens.is_available():
            agg_tokens.add(review_res.tokens)
        if review_res.cost_usd is not None:
            total_cost += review_res.cost_usd
            has_cost = True
            if review_res.cost_source:
                cost_sources.add(review_res.cost_source)

    total_elapsed = time.perf_counter() - t0
    if len(cost_sources) == 1:
        cost_source: str | None = next(iter(cost_sources))
    elif len(cost_sources) > 1:
        cost_source = "mixed"
    else:
        cost_source = None

    return TaskExecutionResult(
        task_id=task_id,
        category=category,
        mode="enhanced",
        run_index=run_index,
        model=model,
        success=bool(final_eval.passed),
        attempts_used=len(attempts),
        max_retries=max_retries,
        total_duration_seconds=round(total_elapsed, 3),
        final_evaluation=final_eval,
        tokens=agg_tokens,
        cost_usd=round(total_cost, 8) if has_cost else None,
        cost_source=cost_source,
        session_id=session_id,
        attempts=attempts,
        review_report=review_report,
        workspace_path=str(workspace),
        error_message=None if final_eval.passed else (last_error or final_eval.error_message),
        timestamp_utc=timestamp,
    )
