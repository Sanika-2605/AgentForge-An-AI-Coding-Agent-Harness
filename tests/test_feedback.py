"""Unit tests for harness.feedback."""

from pathlib import Path

from harness.evaluator import EvaluationResult
from harness.feedback import (
    execute_baseline_task,
    execute_enhanced_with_feedback,
    is_fatal_quota_error,
)
from harness.runner import AgentRunResult, TokenUsage


def _make_agent_res(mode: str, session_id: str | None = "ses_1", tokens: int = 100, cost: float = 0.001) -> AgentRunResult:
    return AgentRunResult(
        mode=mode,
        model="google/gemini-3-flash-preview",
        agent="code-agent" if mode == "enhanced" else None,
        command=["opencode"],
        exit_code=0,
        duration_seconds=1.2,
        stdout="",
        stderr="",
        session_id=session_id,
        assistant_text="updated",
        tokens=TokenUsage(input=80, output=20, reasoning=0, cache_read=0, cache_write=0, total=tokens),
        cost_usd=cost,
        cost_source="opencode_reported",
    )


def test_feedback_loop_recovers_on_second_attempt(tmp_path: Path):
    prompts_seen: list[str] = []
    sessions_seen: list[str | None] = []
    eval_calls = {"n": 0}

    def fake_runner(**kwargs):
        prompts_seen.append(kwargs["prompt"])
        sessions_seen.append(kwargs["session_id"])
        return _make_agent_res("enhanced", session_id="ses_42", tokens=500, cost=0.002)

    def fake_eval(**kwargs):
        eval_calls["n"] += 1
        if eval_calls["n"] == 1:
            return EvaluationResult(passed=False, exit_code=1, passed_count=2, failed_count=1, failed_tests=["t::f"])
        return EvaluationResult(passed=True, exit_code=0, passed_count=3, failed_count=0)

    res = execute_enhanced_with_feedback(
        task_id="t1",
        category="bug_fixing",
        prompt="Fix the bug",
        workspace=tmp_path,
        eval_test_path=tmp_path / "t.py",
        max_retries=3,
        runner_fn=fake_runner,
        evaluator_fn=fake_eval,
    )
    assert res.success is True
    assert res.attempts_used == 2
    assert res.tokens.total == 1000
    assert res.cost_usd == 0.004
    assert sessions_seen == [None, "ses_42"]
    assert "Correction attempt 1/3" in prompts_seen[1]
    assert "t::f" in prompts_seen[1]


def test_feedback_loop_stops_at_max_retries(tmp_path: Path):
    calls = {"runner": 0}

    def fake_runner(**kwargs):
        calls["runner"] += 1
        return _make_agent_res("enhanced", session_id="ses_x")

    def always_fail(**kwargs):
        return EvaluationResult(passed=False, exit_code=1, passed_count=0, failed_count=2, failed_tests=["a", "b"])

    res = execute_enhanced_with_feedback(
        task_id="t2",
        category="bug_fixing",
        prompt="Fix",
        workspace=tmp_path,
        eval_test_path=tmp_path / "t.py",
        max_retries=3,
        runner_fn=fake_runner,
        evaluator_fn=always_fail,
    )
    # 1 initial + 3 correction retries = 4 total calls
    assert calls["runner"] == 4
    assert res.attempts_used == 4
    assert res.success is False


def test_baseline_runs_once_without_retries(tmp_path: Path):
    calls = {"runner": 0}

    def fake_runner(**kwargs):
        calls["runner"] += 1
        return _make_agent_res("baseline")

    def always_fail(**kwargs):
        return EvaluationResult(passed=False, exit_code=1, passed_count=1, failed_count=1)

    res = execute_baseline_task(
        task_id="t3",
        category="bug_fixing",
        prompt="Fix",
        workspace=tmp_path,
        eval_test_path=tmp_path / "t.py",
        runner_fn=fake_runner,
        evaluator_fn=always_fail,
    )
    assert calls["runner"] == 1
    assert res.attempts_used == 1
    assert res.max_retries == 0
    assert res.success is False


def test_feedback_loop_stops_on_fatal_daily_quota(tmp_path: Path):
    calls = {"runner": 0}

    def quota_fail_runner(**kwargs):
        calls["runner"] += 1
        res = _make_agent_res("enhanced", session_id="ses_q")
        res.error_message = (
            "GenerateRequestsPerDayPerProjectPerModel-FreeTier: "
            "Generate content requests per day limit exceeded. Please retry in 21h47m."
        )
        return res

    def always_fail(**kwargs):
        return EvaluationResult(passed=False, exit_code=1, passed_count=0, failed_count=1)

    assert is_fatal_quota_error("Please retry in 21h47m.") is True
    assert is_fatal_quota_error("Please retry in 19s.") is False

    res = execute_enhanced_with_feedback(
        task_id="t_quota",
        category="bug_fixing",
        prompt="Fix",
        workspace=tmp_path,
        eval_test_path=tmp_path / "t.py",
        max_retries=3,
        runner_fn=quota_fail_runner,
        evaluator_fn=always_fail,
    )
    assert calls["runner"] == 1
    assert res.success is False
    assert res.error_message is not None and "requests per day" in res.error_message
